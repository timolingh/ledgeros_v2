"""#37: payment applications conserve payment funds and document balances."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.db import connections

from apps.accounting.models import Account, AuditLog, Entity, JournalEntry, Payment, PaymentApplication
from apps.accounting.selectors.balances import account_balance
from apps.accounting.services.ar_ap import apply_payment_to_bill, apply_payment_to_invoice
from .test_api_ingestion import api_ingestion_ready
from .test_document_posting import document, submit

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def settlement(document):
    kind, doc, _ = document
    submit(document)
    payment = Payment.objects.create(entity=doc.entity, source_type=kind, source_id=doc.pk,
                                     amount=Decimal('60'), payment_date=doc.date,
                                     account=Account.objects.get(entity=doc.entity, account_code='1000'))
    return kind, doc, payment


def apply(settlement, amount='60'):
    kind, doc, payment = settlement
    service = apply_payment_to_invoice if kind == 'invoice' else apply_payment_to_bill
    return service(payment=payment, **{kind: doc}, applied_amount=Decimal(amount))


def snapshot(doc):
    return (JournalEntry.objects.count(), PaymentApplication.objects.count(), AuditLog.objects.count(),
            list(type(doc).objects.filter(pk=doc.pk).values('status', 'updated_at')))


def test_partial_applications_exhaust_payment_then_new_payment_settles_target(settlement):
    kind, doc, payment = settlement
    for amount in ['20', '40']:
        app, entry = apply(settlement, amount)
        assert app.journal_entry_id == entry.pk
        assert entry.total_debits == entry.total_credits == Decimal(amount)
    assert doc.outstanding_balance() == Decimal('40')
    doc.refresh_from_db()
    assert doc.status == 'partially_paid'
    before = snapshot(doc)
    with pytest.raises(ValidationError):
        apply(settlement, '1')
    assert snapshot(doc) == before
    payment.pk = None
    payment.amount = Decimal('40')
    payment.save()
    apply(settlement, '40')
    doc.refresh_from_db()
    assert doc.status == 'paid' and doc.outstanding_balance() == 0
    control = doc.customer.default_ar_account if kind == 'invoice' else doc.vendor.default_ap_account
    assert account_balance(control) == 0
    assert account_balance(payment.account) == (Decimal('100') if kind == 'invoice' else Decimal('-100'))


@pytest.mark.parametrize('problem', ['draft', 'voided', 'paid', 'source_type', 'source_id', 'entity',
                                    'funding_entity', 'inactive_funding', 'inactive_control', 'control_entity',
                                    'zero', 'negative', 'nan', 'infinity', 'precision', 'payment_limit', 'target_limit',
                                    'credit_adjustment', 'same_control', 'missing_control', 'party_entity'])
def test_invalid_application_is_atomic_using_persisted_facts(settlement, problem):
    kind, doc, payment = settlement
    amount = '60'
    if problem in ['draft', 'voided', 'paid']:
        type(doc).objects.filter(pk=doc.pk).update(status=problem)
    elif problem == 'source_type':
        Payment.objects.filter(pk=payment.pk).update(source_type='bill' if kind == 'invoice' else 'invoice')
    elif problem == 'source_id':
        Payment.objects.filter(pk=payment.pk).update(source_id=doc.pk + 100)
    elif problem in ['entity', 'funding_entity', 'control_entity']:
        other = Entity.objects.create(name='Other', slug='other')
        if problem == 'entity':
            Payment.objects.filter(pk=payment.pk).update(entity=other)
        else:
            original = payment.account if problem == 'funding_entity' else (doc.customer.default_ar_account if kind == 'invoice' else doc.vendor.default_ap_account)
            foreign = Account.objects.create(entity=other, account_code=original.account_code,
                                             name='Foreign', type=original.type, normal_balance=original.normal_balance)
            if problem == 'funding_entity':
                Payment.objects.filter(pk=payment.pk).update(account=foreign)
            else:
                party = doc.customer if kind == 'invoice' else doc.vendor
                type(party).objects.filter(pk=party.pk).update(**{'default_ar_account' if kind == 'invoice' else 'default_ap_account': foreign})
    elif problem.startswith('inactive_'):
        account = payment.account if problem == 'inactive_funding' else (doc.customer.default_ar_account if kind == 'invoice' else doc.vendor.default_ap_account)
        Account.objects.filter(pk=account.pk).update(is_active=False)
    elif problem == 'same_control':
        control = doc.customer.default_ar_account if kind == 'invoice' else doc.vendor.default_ap_account
        Payment.objects.filter(pk=payment.pk).update(account=control)
    elif problem in ['missing_control', 'party_entity']:
        party = doc.customer if kind == 'invoice' else doc.vendor
        values = ({'default_ar_account' if kind == 'invoice' else 'default_ap_account': None}
                  if problem == 'missing_control' else {'entity': Entity.objects.create(name='Other', slug='other')})
        type(party).objects.filter(pk=party.pk).update(**values)
    elif problem == 'credit_adjustment':
        Payment.objects.filter(pk=payment.pk).update(is_credit_adjustment=True)
    else:
        amount = {'zero': '0', 'negative': '-1', 'nan': 'NaN', 'infinity': 'Infinity',
                  'precision': '0.001', 'payment_limit': '61', 'target_limit': '101'}[problem]
        if problem == 'target_limit':
            Payment.objects.filter(pk=payment.pk).update(amount=Decimal('200'))
    before = snapshot(doc)
    with pytest.raises(ValidationError):
        apply(settlement, amount)
    assert snapshot(doc) == before


@pytest.mark.parametrize('same_payment', [True, False])
def test_concurrent_applications_cannot_overspend_payment_or_target(settlement, same_payment):
    kind, doc, payment = settlement
    other = Payment.objects.get(pk=payment.pk)
    if not same_payment:
        other.pk = None
        other.save()
    barrier = Barrier(2)
    def attempt(payment_id):
        try:
            stale_doc = type(doc).objects.get(pk=doc.pk)
            stale_payment = Payment.objects.get(pk=payment_id)
            barrier.wait(timeout=5)
            try:
                apply((kind, stale_doc, stale_payment))
                return 'applied'
            except ValidationError:
                return 'rejected'
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt, pk) for pk in [payment.pk, other.pk]]
        assert sorted(f.result(timeout=20) for f in futures) == ['applied', 'rejected']
    assert doc.outstanding_balance() == Decimal('40')
    assert PaymentApplication.objects.count() == 1
    assert JournalEntry.objects.count() == 2
    assert AuditLog.objects.filter(action=f'payment_applied_to_{kind}').count() == 1


def test_application_audit_failure_rolls_back_everything(settlement):
    before = snapshot(settlement[1])
    with patch('apps.accounting.services.ar_ap.audit_success', side_effect=RuntimeError('failure')):
        with pytest.raises(RuntimeError):
            apply(settlement)
    assert snapshot(settlement[1]) == before


def test_same_sixty_payment_cannot_be_applied_twice(settlement):
    apply(settlement)
    before = snapshot(settlement[1])
    with pytest.raises(ValidationError, match='unused payment'):
        apply(settlement)
    assert snapshot(settlement[1]) == before
    assert settlement[1].outstanding_balance() == Decimal('40')


def test_closed_payment_period_rejects_atomically(settlement):
    from apps.accounting.models import AccountingPeriod
    from apps.accounting.services.periods import change_period_status
    change_period_status(period=AccountingPeriod.objects.get(), status='closed')
    before = snapshot(settlement[1])
    with pytest.raises(ValidationError):
        apply(settlement)
    assert snapshot(settlement[1]) == before


@pytest.mark.parametrize('problem', ['draft', 'voided', 'overpayment', 'scope'])
def test_api_payment_rejection_leaves_no_payment_or_posting(settlement, problem):
    from rest_framework.test import APIClient
    from .test_api_ingestion import _signed_headers
    kind, doc, _ = settlement
    type(doc).objects.filter(pk=doc.pk).update(**{
        f'external_{kind}_number': 'PAY-TARGET', 'external_source_client_id': 'api_full',
        **({'status': problem} if problem in ['draft', 'voided'] else {}),
    })
    payload = {'source_type': kind, 'source_reference': 'PAY-TARGET',
               'amount': '101.00' if problem == 'overpayment' else '60.00', 'payment_date': '2026-05-01'}
    client_id, secret = ('api_invoice_only', 'invoice-secret') if problem == 'scope' else ('api_full', 'full-secret')
    path = '/api/v1/payments/'
    headers = _signed_headers(client_id=client_id, secret=secret, path=path, payload=payload, idempotency_key='invalid-payment')
    before = snapshot(doc)
    payments = Payment.objects.count()
    response = APIClient().post(path, payload, format='json', **headers)
    assert response.status_code == (403 if problem == 'scope' else 400)
    assert Payment.objects.count() == payments
    # Boundary rejection auditing is allowed; no success audit or accounting mutation is.
    after = snapshot(doc)
    assert after[:2] == before[:2] and after[3] == before[3]
    assert not AuditLog.objects.filter(action=f'payment_applied_to_{kind}').exists()
