"""#38: shared document posting uses locked, persisted accounting facts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, connections
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountingPeriod, AuditLog, Bill, BillLine, Entity, Invoice, InvoiceLine, JournalEntry
from apps.accounting.selectors.balances import account_balance
from apps.accounting.services.ar_ap import post_bill, post_invoice
from apps.accounting.services.periods import change_period_status
from .test_api_ingestion import api_ingestion_ready, _signed_headers

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(params=['invoice', 'bill'])
def document(request, api_ingestion_ready):
    kind = request.param
    entity = api_ingestion_ready['entity']
    if kind == 'invoice':
        doc = Invoice.objects.create(entity=entity, customer=api_ingestion_ready['customer'], invoice_number='DOC-1',
                                     date=date(2026, 5, 1), due_date=date(2026, 5, 31), total_amount=Decimal('100'))
        line_model, parent, code, post = InvoiceLine, 'invoice', '4000', post_invoice
    else:
        doc = Bill.objects.create(entity=entity, vendor=api_ingestion_ready['vendor'], bill_number='DOC-1',
                                  date=date(2026, 5, 1), due_date=date(2026, 5, 31), total_amount=Decimal('100'))
        line_model, parent, code, post = BillLine, 'bill', '5000', post_bill
    line_model.objects.create(**{parent: doc}, account=Account.objects.get(entity=entity, account_code=code), amount=Decimal('100'))
    return kind, doc, post


def submit(document):
    kind, doc, post = document
    return post(**{kind: doc})


@pytest.mark.parametrize('problem', ['total', 'zero', 'negative', 'nonfinite', 'line_nonfinite', 'due_date', 'empty', 'line_entity', 'party_entity', 'document_entity', 'control_entity', 'inactive_line', 'inactive_control', 'missing_control', 'closed', 'locked', 'missing_period', 'voided'])
def test_invalid_persisted_document_has_no_accounting_effect(document, problem):
    kind, doc, _ = document
    party = doc.customer if kind == 'invoice' else doc.vendor
    control_field = 'default_ar_account' if kind == 'invoice' else 'default_ap_account'
    control = getattr(party, control_field)
    line = doc.lines.get()
    if problem == 'total':
        type(line).objects.filter(pk=line.pk).update(amount=Decimal('80'))
    elif problem in ['zero', 'negative']:
        amount = {'zero': '0', 'negative': '-1'}[problem]
        type(doc).objects.filter(pk=doc.pk).update(total_amount=Decimal(amount))
    elif problem in ['nonfinite', 'line_nonfinite']:
        # Simulate pre-existing invalid numeric data without DecimalField's input validation.
        record, field = (doc, 'total_amount') if problem == 'nonfinite' else (line, 'amount')
        table = connection.ops.quote_name(record._meta.db_table)
        with connection.cursor() as cursor:
            cursor.execute(f'UPDATE {table} SET {field} = %s WHERE id = %s', ['NaN', record.pk])
    elif problem == 'due_date':
        type(doc).objects.filter(pk=doc.pk).update(due_date=date(2026, 4, 30))
    elif problem == 'empty':
        doc.lines.all().delete()
    elif problem.endswith('_entity'):
        other = Entity.objects.create(name='Other', slug='other')
        if problem == 'party_entity':
            type(party).objects.filter(pk=party.pk).update(entity=other)
        elif problem == 'document_entity':
            type(doc).objects.filter(pk=doc.pk).update(entity=other)
        else:
            original = line.account if problem == 'line_entity' else control
            foreign = Account.objects.create(entity=other, account_code=original.account_code,
                                             name='Foreign', type=original.type, normal_balance=original.normal_balance)
            if problem == 'line_entity':
                type(line).objects.filter(pk=line.pk).update(account=foreign)
            else:
                type(party).objects.filter(pk=party.pk).update(**{control_field: foreign})
    elif problem.startswith('inactive_'):
        Account.objects.filter(pk=line.account_id if problem == 'inactive_line' else control.pk).update(is_active=False)
    elif problem == 'missing_control':
        type(party).objects.filter(pk=party.pk).update(**{control_field: None})
    elif problem in ['closed', 'locked']:
        change_period_status(period=AccountingPeriod.objects.get(), status=problem)
    elif problem == 'missing_period':
        type(doc).objects.filter(pk=doc.pk).update(date=date(2025, 1, 1))
    elif problem == 'voided':
        type(doc).objects.filter(pk=doc.pk).update(status='voided')
    before = list(type(doc).objects.filter(pk=doc.pk).values('status', 'updated_at'))
    audits = AuditLog.objects.count()
    with pytest.raises(ValidationError):
        submit(document)
    assert list(type(doc).objects.filter(pk=doc.pk).values('status', 'updated_at')) == before
    assert not JournalEntry.objects.exists()
    assert AuditLog.objects.count() == audits


def test_valid_post_and_stale_retry_preserve_one_result(document):
    kind, doc, post = document
    stale = type(doc).objects.get(pk=doc.pk)
    entry = submit(document)
    assert doc.status == 'posted'
    assert entry.total_debits == entry.total_credits == doc.outstanding_balance() == Decimal('100')
    party = doc.customer if kind == 'invoice' else doc.vendor
    control = party.default_ar_account if kind == 'invoice' else party.default_ap_account
    assert account_balance(control) == Decimal('100')
    assert account_balance(doc.lines.get().account) == Decimal('100')
    audits = AuditLog.objects.count()
    with pytest.raises(ValidationError):
        post(**{kind: stale})
    assert JournalEntry.objects.count() == 1 and AuditLog.objects.count() == audits


def test_posting_uses_saved_totals_instead_of_stale_caller_values(document):
    doc = document[1]
    type(doc).objects.filter(pk=doc.pk).update(total_amount=Decimal('80'))
    doc.lines.update(amount=Decimal('80'))
    assert doc.total_amount == Decimal('100')
    entry = submit(document)
    assert entry.total_debits == entry.total_credits == doc.outstanding_balance() == Decimal('80')


def test_concurrent_posting_has_one_winner(document):
    kind, doc, post = document
    barrier = Barrier(2)
    def attempt():
        try:
            stale = type(doc).objects.get(pk=doc.pk)
            barrier.wait(timeout=5)
            try:
                post(**{kind: stale})
                return 'posted'
            except ValidationError:
                return 'rejected'
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt) for _ in range(2)]
        assert sorted(f.result(timeout=20) for f in futures) == ['posted', 'rejected']
    assert JournalEntry.objects.count() == 1
    assert AuditLog.objects.filter(action=f'{kind}_posted').count() == 1


def test_audit_failure_rolls_back_document_and_journal(document):
    audits = AuditLog.objects.count()
    with patch('apps.accounting.services.ar_ap.audit_success', side_effect=RuntimeError('failure')):
        with pytest.raises(RuntimeError):
            submit(document)
    document[1].refresh_from_db()
    assert document[1].status == 'draft'
    assert not JournalEntry.objects.exists()
    assert AuditLog.objects.count() == audits


@pytest.mark.parametrize('kind', ['invoice', 'bill'])
@pytest.mark.parametrize('problem', ['total', 'due_date', 'negative', 'inactive_control'])
def test_api_rejects_invalid_document_atomically(api_ingestion_ready, kind, problem):
    party = 'customer' if kind == 'invoice' else 'vendor'
    payload = {f'{party}_code': getattr(api_ingestion_ready[party], f'{party}_code'),
               f'external_{kind}_number': 'BAD', f'{kind}_date': '2026-05-01', 'due_date': '2026-05-31',
               'total_amount': '100.00', 'lines': [{'account_code': '4000' if kind == 'invoice' else '5000', 'amount': '100.00'}]}
    if problem == 'total':
        payload['total_amount'] = '80.00'
    elif problem == 'due_date':
        payload['due_date'] = '2026-04-30'
    elif problem == 'negative':
        payload['total_amount'] = payload['lines'][0]['amount'] = '-100.00'
    else:
        control = getattr(api_ingestion_ready[party], 'default_ar_account' if kind == 'invoice' else 'default_ap_account')
        Account.objects.filter(pk=control.pk).update(is_active=False)
    path = f'/api/v1/{kind}s/'
    signed = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload=payload, idempotency_key='bad')
    response = APIClient().post(path, payload, format='json', **signed)
    assert response.status_code == 400
    assert not (Invoice if kind == 'invoice' else Bill).objects.exists()
    assert not JournalEntry.objects.exists()
    assert not AuditLog.objects.filter(action=f'{kind}_posted').exists()
