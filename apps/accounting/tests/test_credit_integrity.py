"""#39/#40: bounded credits preserve dates, settlement state, and atomicity."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.db import connections
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountingPeriod, AuditLog, CreditMemo, Entity, JournalEntry, Payment, PaymentApplication
from apps.accounting.selectors.balances import account_balance
from apps.accounting.services.ar_ap import issue_customer_credit, issue_vendor_credit
from apps.accounting.services.periods import change_period_status, create_accounting_period
from .test_api_ingestion import api_ingestion_ready, _signed_headers
from .test_document_posting import document, submit
from .test_payment_applications import apply

pytestmark = pytest.mark.django_db(transaction=True)
CREDIT_DATE = date(2026, 5, 15)


@pytest.fixture
def credited_document(document):
    submit(document)
    return document


def issue(document, amount='40', credit_date=CREDIT_DATE):
    kind, doc, _ = document
    service = issue_customer_credit if kind == 'invoice' else issue_vendor_credit
    return service(**{kind: doc}, amount=Decimal(amount), credit_date=credit_date)


def snapshot(doc):
    return (CreditMemo.objects.count(), Payment.objects.count(), PaymentApplication.objects.count(),
            JournalEntry.objects.count(), AuditLog.objects.count(),
            list(type(doc).objects.filter(pk=doc.pk).values('status', 'updated_at')))


def test_partial_and_full_credits_preserve_date_and_control_balance(credited_document):
    kind, doc, _ = credited_document
    for amount, status, remaining in [('40', 'partially_paid', '60'), ('60', 'paid', '0')]:
        memo, entry = issue(credited_document, amount)
        application = doc.payment_applications.get(journal_entry=entry)
        assert memo.memo_date == entry.date == application.payment.payment_date == CREDIT_DATE
        assert application.payment.is_credit_adjustment
        assert application.applied_amount == entry.total_debits == entry.total_credits == Decimal(amount)
        assert doc.status == status and doc.outstanding_balance() == Decimal(remaining)
        control = doc.customer.default_ar_account if kind == 'invoice' else doc.vendor.default_ap_account
        assert account_balance(control) == Decimal(remaining)
        assert account_balance(doc.lines.get().account) == Decimal(remaining)
        assert account_balance(Account.objects.get(account_code='1000')) == 0
    before = snapshot(doc)
    with pytest.raises(ValidationError):
        issue(credited_document, '1')
    assert snapshot(doc) == before


@pytest.mark.parametrize('problem', ['draft', 'voided', 'paid', 'zero', 'negative', 'over', 'nan', 'precision',
                                    'missing_date', 'invalid_date', 'closed', 'locked', 'missing_period',
                                    'inactive_line', 'inactive_control', 'missing_control', 'empty',
                                    'line_entity', 'control_entity', 'party_entity', 'document_entity'])
def test_invalid_credit_rejects_without_partial_changes(credited_document, problem):
    kind, doc, _ = credited_document
    amount, credit_date = '40', CREDIT_DATE
    party = doc.customer if kind == 'invoice' else doc.vendor
    field = 'default_ar_account' if kind == 'invoice' else 'default_ap_account'
    control = getattr(party, field)
    line = doc.lines.get()
    if problem in ['draft', 'voided', 'paid']:
        type(doc).objects.filter(pk=doc.pk).update(status=problem)
    elif problem in ['zero', 'negative', 'over', 'nan', 'precision']:
        amount = {'zero': '0', 'negative': '-1', 'over': '150', 'nan': 'NaN', 'precision': '0.001'}[problem]
    elif problem in ['missing_date', 'invalid_date', 'missing_period']:
        credit_date = {'missing_date': None, 'invalid_date': '2026-05-15', 'missing_period': date(2025, 5, 1)}[problem]
    elif problem in ['closed', 'locked']:
        change_period_status(period=AccountingPeriod.objects.get(), status=problem)
        create_accounting_period(start_date=date(2027, 1, 1), end_date=date(2027, 12, 31), name='Other open period')
    elif problem.startswith('inactive_'):
        Account.objects.filter(pk=line.account_id if problem == 'inactive_line' else control.pk).update(is_active=False)
    elif problem == 'missing_control':
        type(party).objects.filter(pk=party.pk).update(**{field: None})
    elif problem == 'empty':
        doc.lines.all().delete()
    else:
        other = Entity.objects.create(name='Other', slug='other')
        if problem == 'document_entity':
            type(doc).objects.filter(pk=doc.pk).update(entity=other)
        elif problem == 'party_entity':
            type(party).objects.filter(pk=party.pk).update(entity=other)
        else:
            original = line.account if problem == 'line_entity' else control
            foreign = Account.objects.create(entity=other, account_code=original.account_code, name='Other',
                                             type=original.type, normal_balance=original.normal_balance)
            if problem == 'line_entity':
                type(line).objects.filter(pk=line.pk).update(account=foreign)
            else:
                type(party).objects.filter(pk=party.pk).update(**{field: foreign})
    before = snapshot(doc)
    with pytest.raises(ValidationError):
        issue(credited_document, amount, credit_date)
    assert snapshot(doc) == before


def test_credit_after_payment_is_capped_at_remaining_balance(credited_document):
    kind, doc, _ = credited_document
    payment = Payment.objects.create(entity=doc.entity, source_type=kind, source_id=doc.pk, amount=Decimal('60'),
                                     payment_date=doc.date, account=Account.objects.get(account_code='1000'))
    apply((kind, doc, payment))
    before = snapshot(doc)
    with pytest.raises(ValidationError):
        issue(credited_document, '50')
    assert snapshot(doc) == before
    issue(credited_document, '40')
    assert doc.status == 'paid' and doc.outstanding_balance() == 0


@pytest.mark.parametrize('with_payment', [False, True])
def test_concurrent_credits_and_payments_cannot_exceed_outstanding(credited_document, with_payment):
    kind, doc, _ = credited_document
    payment = Payment.objects.create(entity=doc.entity, source_type=kind, source_id=doc.pk, amount=Decimal('60'),
                                     payment_date=doc.date, account=Account.objects.get(account_code='1000'))
    barrier = Barrier(2)
    def attempt(use_payment):
        try:
            stale = type(doc).objects.get(pk=doc.pk)
            barrier.wait(timeout=5)
            try:
                if use_payment:
                    apply((kind, stale, payment))
                else:
                    issue((kind, stale, None), '60')
                return 'settled'
            except ValidationError:
                return 'rejected'
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt, flag) for flag in [False, with_payment]]
        assert sorted(f.result(timeout=20) for f in futures) == ['rejected', 'settled']
    assert doc.outstanding_balance() == Decimal('40')
    assert PaymentApplication.objects.count() == 1 and JournalEntry.objects.count() == 2


def test_credit_audit_failure_rolls_back_every_record(credited_document):
    before = snapshot(credited_document[1])
    with patch('apps.accounting.services.ar_ap.audit_success', side_effect=RuntimeError('failure')):
        with pytest.raises(RuntimeError):
            issue(credited_document)
    assert snapshot(credited_document[1]) == before


@pytest.mark.parametrize('route', ['credits', 'refunds'])
def test_api_credit_date_and_idempotent_retry(credited_document, route):
    kind, doc, _ = credited_document
    type(doc).objects.filter(pk=doc.pk).update(**{f'external_{kind}_number': 'CREDIT-TARGET', 'external_source_client_id': 'api_full'})
    path = f'/api/v1/{route}/'
    payload = {'source_type': kind, 'source_reference': 'CREDIT-TARGET', 'amount': '40.00', 'credit_date': '2026-05-15'}
    def send():
        headers = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload=payload, idempotency_key='credit-once')
        return APIClient().post(path, payload, format='json', **headers)
    response = send()
    assert response.status_code == 201, response.data
    before = snapshot(doc)
    assert send().status_code in [200, 201]
    assert snapshot(doc) == before
    memo = CreditMemo.objects.get()
    app = PaymentApplication.objects.get()
    assert memo.memo_date == app.payment.payment_date == app.journal_entry.date == CREDIT_DATE
    assert doc.outstanding_balance() == Decimal('60')


def test_credit_keeps_first_line_allocation(document):
    kind, doc, _ = document
    first = doc.lines.get()
    first.amount = Decimal('60')
    first.save(update_fields=['amount'])
    second_account = Account.objects.create(entity=doc.entity, account_code='SECOND', name='Second line',
                                            type=first.account.type, normal_balance=first.account.normal_balance)
    type(first).objects.create(**{kind: doc}, account=second_account, amount=Decimal('40'))
    submit(document)
    _, entry = issue(document, '80')
    assert entry.lines.filter(account=first.account, amount=Decimal('80')).exists()
    assert not entry.lines.filter(account=second_account).exists()
    assert account_balance(first.account) == Decimal('-20')
    assert account_balance(second_account) == Decimal('40')
    assert doc.outstanding_balance() == Decimal('20')


@pytest.mark.parametrize('route', ['credits', 'refunds'])
@pytest.mark.parametrize('problem', ['over', 'closed_date', 'scope'])
def test_api_credit_rejection_is_atomic(credited_document, route, problem):
    kind, doc, _ = credited_document
    type(doc).objects.filter(pk=doc.pk).update(**{f'external_{kind}_number': 'CREDIT-TARGET', 'external_source_client_id': 'api_full'})
    path = f'/api/v1/{route}/'
    credit_date = '2026-05-15'
    if problem == 'closed_date':
        old = create_accounting_period(start_date=date(2025, 1, 1), end_date=date(2025, 12, 31), name='Closed historical')
        change_period_status(period=old, status='closed')
        credit_date = '2025-05-15'
    payload = {'source_type': kind, 'source_reference': 'CREDIT-TARGET',
               'amount': '150.00' if problem == 'over' else '40.00', 'credit_date': credit_date}
    client, secret = ('api_invoice_only', 'invoice-secret') if problem == 'scope' else ('api_full', 'full-secret')
    headers = _signed_headers(client_id=client, secret=secret, path=path, payload=payload, idempotency_key='bad-credit')
    before = snapshot(doc)
    response = APIClient().post(path, payload, format='json', **headers)
    assert response.status_code == (403 if problem == 'scope' else 400), response.data
    after = snapshot(doc)
    assert after[:4] == before[:4] and after[5] == before[5]
    assert not AuditLog.objects.filter(action__in=['customer_credit_issued', 'vendor_credit_issued']).exists()
