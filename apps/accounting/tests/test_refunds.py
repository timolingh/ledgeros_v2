"""#41: returning a payment preserves history and reopens its document."""
from datetime import date
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.db import connections
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountingPeriod, AuditLog, CreditMemo, JournalEntry, Payment, PaymentApplication, PaymentRefund
from apps.accounting.selectors.balances import account_balance
from apps.accounting.services.refunds import refund_payment_application
from apps.accounting.services.periods import change_period_status
from apps.accounting.services.reversal import reverse_journal_entry
from .test_api_ingestion import api_ingestion_ready, _signed_headers
from .test_document_posting import document, submit
from .test_payment_applications import settlement, apply

pytestmark = pytest.mark.django_db(transaction=True)
REFUND_DATE = date(2026, 5, 15)


@pytest.fixture
def paid(settlement):
    kind, doc, payment = settlement
    Payment.objects.filter(pk=payment.pk).update(amount=Decimal('100'))
    app, entry = apply(settlement, '100')
    return kind, doc, payment, app, entry


def refund(paid, amount='30', reference='RETURN-1', **kwargs):
    return refund_payment_application(application=paid[3], amount=Decimal(amount),
        refund_date=kwargs.pop('refund_date', REFUND_DATE), refund_reference=reference, **kwargs)


def snapshot(doc):
    return (JournalEntry.objects.count(), PaymentRefund.objects.count(), CreditMemo.objects.count(),
            PaymentApplication.objects.count(), AuditLog.objects.count(),
            list(type(doc).objects.filter(pk=doc.pk).values('status', 'updated_at')))


def test_partial_full_refunds_reopen_document_and_preserve_original(paid):
    kind, doc, payment, app, original = paid
    control = doc.customer.default_ar_account if kind == 'invoice' else doc.vendor.default_ap_account
    for amount, reference, balance, status in [('30', 'A', '30', 'partially_paid'), ('70', 'B', '100', 'posted')]:
        returned = refund(paid, amount, reference)
        doc.refresh_from_db()
        assert doc.status == status and doc.outstanding_balance() == Decimal(balance)
        assert account_balance(control) == Decimal(balance)
        assert returned.journal_entry.total_debits == returned.journal_entry.total_credits == Decimal(amount)
        assert returned.refund_date == returned.journal_entry.date == REFUND_DATE
        assert account_balance(payment.account) == (100 - Decimal(balance)) * (1 if kind == 'invoice' else -1)
    original.refresh_from_db()
    app.refresh_from_db()
    assert original.status == 'posted' and app.applied_amount == 100
    assert CreditMemo.objects.count() == 0 and PaymentApplication.objects.count() == 1
    before = snapshot(doc)
    assert refund(paid, '30', 'A').pk == PaymentRefund.objects.get(refund_reference='A').pk
    assert snapshot(doc) == before
    with pytest.raises(ValidationError):
        refund(paid, '31', 'A')
    with pytest.raises(ValidationError):
        refund(paid, '1', 'C')
    with pytest.raises(ValidationError):
        apply((kind, doc, payment), '1')
    assert snapshot(doc) == before


@pytest.mark.parametrize('problem', ['zero', 'negative', 'nan', 'infinite', 'precision', 'over',
    'missing_date', 'before_payment', 'closed', 'locked', 'missing_period', 'unlinked', 'reversed',
    'credit', 'inactive_funding', 'inactive_control', 'draft', 'voided', 'wrong_source', 'wrong_amount'])
def test_invalid_refund_is_atomic(paid, problem):
    kind, doc, payment, app, original = paid
    amount, day = '30', REFUND_DATE
    if problem in ['zero', 'negative', 'nan', 'infinite', 'precision', 'over']:
        amount = {'zero':'0', 'negative':'-1', 'nan':'NaN', 'infinite':'Infinity', 'precision':'0.001', 'over':'101'}[problem]
    elif problem in ['missing_date', 'before_payment', 'missing_period']:
        day = {'missing_date':None, 'before_payment':date(2026, 4, 30), 'missing_period':date(2028, 1, 1)}[problem]
    elif problem in ['closed', 'locked']:
        change_period_status(period=AccountingPeriod.objects.get(), status=problem)
    elif problem == 'unlinked':
        PaymentApplication.objects.filter(pk=app.pk).update(journal_entry=None)
    elif problem == 'reversed':
        reverse_journal_entry(entry=original, reversal_date=REFUND_DATE)
    elif problem == 'credit':
        Payment.objects.filter(pk=payment.pk).update(is_credit_adjustment=True)
    elif problem.startswith('inactive_'):
        control = doc.customer.default_ar_account if kind == 'invoice' else doc.vendor.default_ap_account
        Account.objects.filter(pk=payment.account_id if problem == 'inactive_funding' else control.pk).update(is_active=False)
    elif problem in ['draft', 'voided']:
        type(doc).objects.filter(pk=doc.pk).update(status=problem)
    elif problem == 'wrong_source':
        Payment.objects.filter(pk=payment.pk).update(source_id=doc.pk + 100)
    elif problem == 'wrong_amount':
        PaymentApplication.objects.filter(pk=app.pk).update(applied_amount=Decimal('90'))
    before = snapshot(doc)
    with pytest.raises(ValidationError):
        refund(paid, amount, refund_date=day)
    assert snapshot(doc) == before


def test_audit_failure_rolls_back_refund(paid):
    before = snapshot(paid[1])
    with patch('apps.accounting.services.refunds.audit_success', side_effect=RuntimeError('failure')):
        with pytest.raises(RuntimeError):
            refund(paid)
    assert snapshot(paid[1]) == before


def test_concurrent_refunds_cannot_exceed_original(paid):
    barrier = Barrier(2)
    def attempt(reference):
        try:
            barrier.wait(timeout=5)
            try:
                refund(paid, '60', reference)
                return 'ok'
            except ValidationError:
                return 'rejected'
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, ['A', 'B'])) == ['ok', 'rejected']
    assert paid[1].outstanding_balance() == 60


def send(payload, key='refund-1', client='api_full', secret='full-secret'):
    path = '/api/v1/refunds/'
    headers = _signed_headers(client_id=client, secret=secret, path=path, payload=payload, idempotency_key=key)
    return APIClient().post(path, payload, format='json', **headers)


def test_api_refund_retries_and_client_scope(paid):
    kind, doc, _, app, _ = paid
    type(doc).objects.filter(pk=doc.pk).update(external_source_client_id='api_full')
    payload = {'payment_application_id': app.pk, 'refund_reference':'EXT-RETURN', 'amount':'30.00', 'refund_date':'2026-05-15'}
    response = send(payload)
    assert response.status_code == 201, response.data
    before = snapshot(doc)
    assert send(payload).data == response.data
    assert send(payload, 'different-key').data == response.data
    assert PaymentRefund.objects.count() == 1
    assert snapshot(doc)[:4] == before[:4]
    assert send({**payload, 'amount':'31.00'}, 'conflict').status_code == 400
    assert send(payload, client='api_invoice_only', secret='invoice-secret').status_code == 403
    type(doc).objects.filter(pk=doc.pk).update(external_source_client_id='other')
    assert send({**payload, 'refund_reference':'another'}, 'other-owner').status_code == 400


def test_legacy_success_replays_without_creating_refund(document):
    from apps.accounting.api.ingestion_serializers import ApiCreditCreateSerializer
    from apps.accounting.models import ApiRequestRecord
    from apps.accounting.services.api_ingestion import hash_payload, json_safe_payload
    from apps.accounting.services.ar_ap import issue_customer_credit, issue_vendor_credit
    kind, doc, _ = document
    submit(document)
    issue = issue_customer_credit if kind == 'invoice' else issue_vendor_credit
    memo, entry = issue(**{kind:doc}, amount=Decimal('20'), credit_date=REFUND_DATE)
    payload = {'source_type':kind, 'source_reference':'OLD', 'credit_date':'2026-05-15', 'amount':'20.00'}
    serializer = ApiCreditCreateSerializer(data=payload)
    assert serializer.is_valid()
    response = {'credit_memo':{'id':memo.pk}, 'journal_entry':{'id':entry.pk}, 'event_type':'refund.post_requested'}
    ApiRequestRecord.objects.create(entity=doc.entity, client_id='api_full', event_type='refund.post_requested',
        idempotency_key='old-success', nonce='old-nonce', request_hash=hash_payload(serializer.validated_data),
        request_payload=json_safe_payload(serializer.validated_data), response_status_code=201,
        response_payload=response, domain_object_type='CreditMemo', domain_object_id=str(memo.pk), journal_entry_id=str(entry.pk))
    before = snapshot(doc)
    result = send(payload, 'old-success')
    assert result.status_code == 201 and result.data == response
    assert snapshot(doc) == before
    assert send(payload, 'new-old-shape').status_code == 400
    assert send({**payload, 'amount':'21.00'}, 'old-success').status_code == 400
    assert PaymentRefund.objects.count() == 0 and CreditMemo.objects.count() == 1


def test_refund_uses_original_control_despite_changed_mapping(paid):
    kind, doc, _, _, _ = paid
    party = doc.customer if kind == 'invoice' else doc.vendor
    original = party.default_ar_account if kind == 'invoice' else party.default_ap_account
    replacement = Account.objects.create(entity=doc.entity, account_code='NEWCONTROL', name='New control',
        type=original.type, normal_balance=original.normal_balance)
    type(party).objects.filter(pk=party.pk).update(**{'default_ar_account' if kind == 'invoice' else 'default_ap_account':replacement})
    returned = refund(paid)
    assert returned.journal_entry.lines.filter(account=original).exists()
    assert not returned.journal_entry.lines.filter(account=replacement).exists()


def test_card_return_reduces_original_card_liability(settlement):
    kind, doc, payment = settlement
    if kind != 'bill':
        return
    card = Account.objects.create(entity=doc.entity, account_code='CARD', name='Card payable', type='liability', normal_balance='credit')
    Payment.objects.filter(pk=payment.pk).update(account=card)
    app, entry = apply(settlement)
    assert account_balance(card) == 60
    returned = refund((kind, doc, payment, app, entry), '20')
    assert returned.journal_entry.lines.filter(account=card, side='debit', amount=20).exists()
    assert account_balance(card) == 40 and doc.outstanding_balance() == 60
    assert account_balance(payment.account) == 0


def test_refund_then_credit_does_not_duplicate_revenue_adjustment(paid):
    from apps.accounting.services.ar_ap import issue_customer_credit, issue_vendor_credit
    kind, doc, _, _, _ = paid
    returned = refund(paid)
    assert account_balance(doc.lines.get().account) == 100
    issue = issue_customer_credit if kind == 'invoice' else issue_vendor_credit
    issue(**{kind:doc}, amount=Decimal('30'), credit_date=REFUND_DATE)
    assert account_balance(doc.lines.get().account) == 70
    assert doc.outstanding_balance() == 0
    assert PaymentRefund.objects.count() == CreditMemo.objects.count() == 1


def test_bank_linking_and_completed_evidence_review(paid):
    from apps.accounting.services.banking import save_bank_account, link_bank_journal_line, create_bank_reconciliation, complete_bank_reconciliation
    from apps.accounting.selectors.banking import bank_account_balance, reconciliation_review
    from .test_bank_gl_integrity import statement_match
    kind, doc, payment, _, original = paid
    bank = save_bank_account(name='Refund bank', bank_name='Test bank', account_number='REFUND', ledger_account=payment.account)
    sign = Decimal(1 if kind == 'invoice' else -1)
    recon = create_bank_reconciliation(bank_account=bank, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), statement_ending_balance=100 * sign)
    statement_match(recon, original.lines.get(account=payment.account))
    recon = complete_bank_reconciliation(reconciliation=recon)
    evidence = recon.completion_snapshot
    returned = refund(paid)
    assert bank_account_balance(bank) == 70 * sign
    assert bank_account_balance(bank, as_of=date(2026, 5, 14)) == 100 * sign
    before = JournalEntry.objects.count()
    line = returned.journal_entry.lines.get(account=payment.account)
    transaction = link_bank_journal_line(bank_account=bank, journal_line=line)
    assert transaction.transaction_type == ('withdrawal' if kind == 'invoice' else 'deposit')
    assert link_bank_journal_line(bank_account=bank, journal_line=line).pk == transaction.pk
    assert JournalEntry.objects.count() == before
    assert reconciliation_review(recon)['review_required']
    recon.refresh_from_db()
    assert recon.completion_snapshot == evidence


def test_reversed_refund_never_releases_limit_and_bill_read_requires_review(paid):
    from apps.accounting.selectors.bill_status import bill_payment_statuses
    kind, doc, _, _, _ = paid
    type(doc).objects.filter(pk=doc.pk).update(external_source_client_id='api_full', **{f'external_{kind}_number':'RETURN-DOC'})
    returned = refund(paid)
    if kind == 'bill':
        row = bill_payment_statuses(entity=doc.entity, client_id='api_full', references=['RETURN-DOC'])[0]
        assert row['amount_paid'] == '70.00' and row['amount_refunded'] == '30.00'
        assert row['outstanding_balance'] == '30.00' and row['payment_status'] == 'partially_paid'
    reverse_journal_entry(entry=returned.journal_entry, reversal_date=date(2026, 5, 16))
    with pytest.raises(ValidationError, match='review'):
        refund(paid, '1', 'another')
    assert doc.outstanding_balance() == 30
    if kind == 'bill':
        assert bill_payment_statuses(entity=doc.entity, client_id='api_full', references=['RETURN-DOC'])[0]['payment_status'] == 'needs_review'


def test_concurrent_same_reference_returns_one_record(paid):
    barrier = Barrier(2)
    def attempt(_):
        try:
            barrier.wait(timeout=5)
            return refund(paid).pk
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(attempt, range(2)))
    assert ids[0] == ids[1] and PaymentRefund.objects.count() == 1


@pytest.mark.parametrize('other_operation', ['payment', 'credit'])
def test_refund_serializes_with_other_settlements(settlement, other_operation):
    from apps.accounting.services.ar_ap import issue_customer_credit, issue_vendor_credit
    kind, doc, payment = settlement
    app, original = apply(settlement)
    extra = Payment.objects.create(entity=doc.entity, source_type=kind, source_id=doc.pk,
        account=payment.account, amount=Decimal('40'), payment_date=REFUND_DATE)
    barrier = Barrier(2)
    def attempt(do_refund):
        try:
            barrier.wait(timeout=5)
            if do_refund:
                refund((kind, doc, payment, app, original), '60')
            elif other_operation == 'payment':
                apply((kind, doc, extra), '40')
            else:
                issue = issue_customer_credit if kind == 'invoice' else issue_vendor_credit
                issue(**{kind:doc}, amount=Decimal('40'), credit_date=REFUND_DATE)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(attempt, [True, False]))
    doc.refresh_from_db()
    control = doc.customer.default_ar_account if kind == 'invoice' else doc.vendor.default_ap_account
    assert doc.outstanding_balance() == account_balance(control) == 60
    assert doc.status == 'partially_paid'


def test_cross_entity_source_rejected(paid):
    from apps.accounting.models import Entity
    _, doc, payment, _, _ = paid
    other = Entity.objects.create(name='Other', slug='other-refund')
    Payment.objects.filter(pk=payment.pk).update(entity=other)
    before = snapshot(doc)
    with pytest.raises(ValidationError):
        refund(paid)
    assert snapshot(doc) == before


def test_refund_admin_is_read_only(paid):
    from django.contrib.admin.sites import AdminSite
    from apps.accounting.admin import PaymentRefundAdmin
    returned = refund(paid)
    model_admin = PaymentRefundAdmin(PaymentRefund, AdminSite())
    assert not model_admin.has_add_permission(None)
    assert not model_admin.has_change_permission(None, returned)
    assert not model_admin.has_delete_permission(None, returned)
    assert set(model_admin.readonly_fields) == {field.name for field in PaymentRefund._meta.fields}


@pytest.mark.parametrize('payload', [[], ['payment_application_id'], {},
    {'payment_application_id':1, 'refund_reference':'R', 'refund_date':'2026-05-15', 'amount':'10.00', 'funding_account_code':'OTHER'}])
def test_refund_api_rejects_malformed_or_unsupported_fields(api_ingestion_ready, payload):
    response = send(payload)
    assert response.status_code == 400, response.data
    assert PaymentRefund.objects.count() == 0
