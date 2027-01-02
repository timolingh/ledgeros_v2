"""#42: one dated, signed cash recognition stream for totals and detail."""
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.accounting.models import Account, AuditLog, JournalEntry, Payment, PaymentApplication
from apps.accounting.services.ar_ap import apply_payment_to_bill, apply_payment_to_invoice
from apps.accounting.services.posting import JournalLineInput, create_and_post_journal_entry
from apps.accounting.services.refunds import refund_payment_application
from apps.accounting.services.reversal import reverse_journal_entry
from apps.accounting.services.reporting import generate_profit_and_loss, generate_report_drilldown
from apps.accounting.services.writes import save_account
from .test_api_ingestion import api_ingestion_ready
from .test_document_posting import document, submit

pytestmark = pytest.mark.django_db
MAY = date(2026, 5, 15)
JUNE = date(2026, 6, 15)
JULY = date(2026, 7, 15)


def report(doc, start=date(2026, 5, 1), end=date(2026, 5, 31)):
    return generate_profit_and_loss(entity=doc.entity, start_date=start, end_date=end, basis='cash')


def pay(document, amount='100', when=MAY, account=None):
    kind, doc, _ = document
    payment = Payment.objects.create(entity=doc.entity, source_type=kind, source_id=doc.pk,
        amount=Decimal(amount), payment_date=when, account=account or Account.objects.get(account_code='1000'))
    service = apply_payment_to_invoice if kind == 'invoice' else apply_payment_to_bill
    return service(payment=payment, **{kind:doc}, applied_amount=Decimal(amount))


def detail(doc, account, start=date(2026, 5, 1), end=date(2026, 5, 31)):
    return generate_report_drilldown(entity=doc.entity, report_type='profit_and_loss', basis='cash',
        account_code=account.account_code, start_date=start, end_date=end)


def test_mixed_lines_allocate_over_whole_document(document):
    kind, doc, _ = document
    line = doc.lines.get()
    line.amount = Decimal('20')
    line.save()
    other = save_account(account_code='OTHER', name='Non P&L', type='asset', normal_balance='debit', cash_role='none')
    type(line).objects.create(**{kind:doc}, account=other, amount=80)
    submit(document)
    pay(document, '50')
    result = report(doc)
    key = 'revenue' if kind == 'invoice' else 'expense'
    assert result['complete'] and result['totals'][key] == '10.00'
    rows = detail(doc, line.account)
    assert rows['complete'] and rows['total_amount'] == '10.00'
    assert sum(Decimal(row['amount']) for row in rows['rows']) == Decimal('10')
    pay(document, '50', JUNE)
    assert report(doc, date(2026, 5, 1), date(2026, 6, 30))['totals'][key] == '20.00'


def test_refund_and_reversals_keep_their_own_dates(document):
    kind, doc, _ = document
    submit(document)
    app, entry = pay(document)
    returned = refund_payment_application(application=app, amount=Decimal('30'), refund_date=JUNE, refund_reference='R')
    key = 'revenue' if kind == 'invoice' else 'expense'
    assert report(doc)['totals'][key] == '100.00'
    june = report(doc, date(2026, 6, 1), date(2026, 6, 30))
    assert june['complete'] and june['totals'][key] == '-30.00'
    reverse_journal_entry(entry=returned.journal_entry, reversal_date=JULY)
    assert report(doc, date(2026, 7, 1), date(2026, 7, 31))['totals'][key] == '30.00'
    assert report(doc)['totals'][key] == '100.00'


def test_settlement_reversal_offsets_only_on_reversal_date(document):
    kind, doc, _ = document
    submit(document)
    app, entry = pay(document)
    reverse_journal_entry(entry=entry, reversal_date=JUNE)
    key = 'revenue' if kind == 'invoice' else 'expense'
    assert report(doc)['totals'][key] == '100.00'
    assert report(doc, date(2026, 6, 1), date(2026, 6, 30))['totals'][key] == '-100.00'
    assert report(doc, date(2026, 5, 1), date(2026, 6, 30))['totals'][key] == '0.00'


def test_cent_allocations_and_full_refunds_reconcile(document):
    kind, doc, _ = document
    line = doc.lines.get()
    doc.total_amount = Decimal('0.03')
    doc.save()
    line.amount = Decimal('0.01')
    line.save()
    for index in range(2):
        account = save_account(account_code=f'SPLIT{index}', name='Split', type=line.account.type,
            normal_balance=line.account.normal_balance)
        type(line).objects.create(**{kind:doc}, account=account, amount=Decimal('0.01'))
    submit(document)
    for index in range(3):
        app, _ = pay(document, '0.01')
        refund_payment_application(application=app, amount=Decimal('0.01'), refund_date=JUNE, refund_reference=f'R{index}')
    # Refunds are future dated; receipt allocation must use the May state.
    for source_line in doc.lines.all():
        assert detail(doc, source_line.account)['total_amount'] == '0.01'
        assert detail(doc, source_line.account, date(2026, 6, 1), date(2026, 6, 30))['total_amount'] == '-0.01'
        assert detail(doc, source_line.account, date(2026, 5, 1), date(2026, 6, 30))['total_amount'] == '0.00'


@pytest.mark.parametrize('problem', ['unlinked', 'draft_settlement', 'missing_document_evidence', 'unknown_funding'])
def test_unverifiable_records_are_explicitly_incomplete(document, problem):
    _, doc, _ = document
    submit(document)
    app, entry = pay(document)
    if problem == 'unlinked':
        PaymentApplication.objects.filter(pk=app.pk).update(journal_entry=None)
    elif problem == 'draft_settlement':
        JournalEntry.objects.filter(pk=entry.pk).update(status='draft')
    elif problem == 'missing_document_evidence':
        AuditLog.objects.filter(action__in=['invoice_posted', 'bill_posted']).delete()
    else:
        Account.objects.filter(pk=app.payment.account_id).update(cash_role='unclassified')
    before = (JournalEntry.objects.count(), AuditLog.objects.count())
    result = report(doc)
    assert not result['complete'] and result['review_items']
    rows = detail(doc, doc.lines.get().account)
    assert not rows['complete'] and rows['review_items'] == result['review_items']
    assert before == (JournalEntry.objects.count(), AuditLog.objects.count())


def test_card_purchase_and_card_payment_are_counted_once(document):
    kind, doc, _ = document
    if kind != 'bill':
        return
    card = save_account(account_code='CARD', name='Card', type='liability', normal_balance='credit', cash_role='card')
    submit(document)
    pay(document, account=card)
    create_and_post_journal_entry(entry_date=JUNE, description='Pay card', lines=[
        JournalLineInput('CARD', 'debit', '100'), JournalLineInput('1000', 'credit', '100')])
    assert report(doc)['totals']['expense'] == '100.00'
    assert report(doc, date(2026, 6, 1), date(2026, 6, 30))['totals']['expense'] == '0.00'


def test_direct_cash_activity_and_ambiguous_journals(document):
    kind, doc, _ = document
    account = doc.lines.get().account
    side = 'credit' if kind == 'invoice' else 'debit'
    entry = create_and_post_journal_entry(entry_date=MAY, description='Direct cash', lines=[
        JournalLineInput(account.account_code, side, '12'),
        JournalLineInput('1000', 'debit' if side == 'credit' else 'credit', '12')])
    key = 'revenue' if kind == 'invoice' else 'expense'
    assert report(doc)['totals'][key] == '12.00'
    assert detail(doc, account)['total_amount'] == '12.00'
    reverse_journal_entry(entry=entry, reversal_date=JUNE)
    assert report(doc, date(2026, 6, 1), date(2026, 6, 30))['totals'][key] == '-12.00'
    other = save_account(account_code='OTHER', name='Noncash', type='asset', normal_balance='debit', cash_role='none')
    create_and_post_journal_entry(entry_date=MAY, description='Mixed source', lines=[
        JournalLineInput('1000', 'debit', '5'), JournalLineInput('OTHER', 'debit', '5'),
        JournalLineInput('4000', 'credit', '10')])
    result = report(doc)
    assert not result['complete']
    assert any(row['code'] == 'ambiguous_cash_journal' for row in result['review_items'])


def test_classification_adoption_is_audited_and_then_protected(document):
    _, doc, _ = document
    account = Account.objects.get(account_code='1000')
    Account.objects.filter(pk=account.pk).update(cash_role='unclassified')
    submit(document)
    pay(document)
    values = dict(account=account, account_code=account.account_code, name=account.name, type=account.type, normal_balance=account.normal_balance)
    save_account(**values, cash_role='cash')
    assert AuditLog.objects.filter(action='account_updated', record_id=str(account.pk), metadata__after__cash_role='cash').exists()
    with pytest.raises(ValidationError):
        save_account(**values, cash_role='none')


def test_credit_does_not_recognize_cash_or_reallocate_prior_payment(document):
    from apps.accounting.services.ar_ap import issue_customer_credit, issue_vendor_credit
    kind, doc, _ = document
    first = doc.lines.get()
    first.amount = Decimal('60')
    first.save()
    second_account = save_account(account_code='SECOND', name='Second', type=first.account.type,
        normal_balance=first.account.normal_balance)
    type(first).objects.create(**{kind:doc}, account=second_account, amount=40)
    submit(document)
    pay(document, '50')
    before = report(doc)
    issue = issue_customer_credit if kind == 'invoice' else issue_vendor_credit
    issue(**{kind:doc}, amount=Decimal('50'), credit_date=JUNE)
    assert report(doc) == before
    assert detail(doc, first.account)['total_amount'] == '30.00'
    assert detail(doc, second_account)['total_amount'] == '20.00'
    assert report(doc, date(2026, 6, 1), date(2026, 6, 30))['totals']['net_income'] == '0.00'


def test_bank_clearing_does_not_recognize_again_and_fee_is_included(document):
    from apps.accounting.services.banking import save_bank_account, record_bank_transaction, link_bank_journal_line
    kind, doc, _ = document
    bank_gl = save_account(account_code='BANK', name='Dedicated bank', type='asset', normal_balance='debit')
    bank = save_bank_account(name='Operating', account_number='CASH-QA', bank_name='QA', ledger_account=bank_gl)
    bank_gl.refresh_from_db()
    assert bank_gl.cash_role == 'bank'
    submit(document)
    app, _ = pay(document, account=Account.objects.get(account_code='1010'))
    # A transfer in either direction has no income/expense effect.
    transfer = create_and_post_journal_entry(entry_date=JUNE, description='Clear funds', lines=[
        JournalLineInput('BANK', 'debit', '100'), JournalLineInput('1010', 'credit', '100')])
    link_bank_journal_line(bank_account=bank, journal_line=transfer.lines.get(account=bank_gl))
    record_bank_transaction(bank_account=bank, transaction_date=JUNE, amount=Decimal('3'),
        transaction_type='withdrawal', offset_account=Account.objects.get(account_code='5000'))
    result = report(doc, date(2026, 6, 1), date(2026, 6, 30))
    assert result['complete'] and result['totals'] == {'revenue':'0.00', 'expense':'3.00', 'net_income':'-3.00'}


def test_source_posting_reversal_is_reviewed_without_erasing_prior_cash(document):
    kind, doc, _ = document
    original = submit(document)
    pay(document)
    before = report(doc)
    reverse_journal_entry(entry=original, reversal_date=JUNE)
    assert report(doc) == before
    combined = report(doc, date(2026, 5, 1), date(2026, 6, 30))
    assert not combined['complete']
    assert any(item['code'] == 'reversed_document_requires_review' for item in combined['review_items'])


def test_direct_control_settlement_needs_application_link(document):
    _, doc, _ = document
    create_and_post_journal_entry(entry_date=MAY, description='Unattributed receipt', lines=[
        JournalLineInput('1000', 'debit', '10'), JournalLineInput('1100', 'credit', '10')])
    result = report(doc)
    assert not result['complete']
    assert any(item['code'] == 'unattributed_control_settlement' for item in result['review_items'])


def test_posted_journal_date_controls_recognition(document):
    kind, doc, _ = document
    submit(document)
    app, _ = pay(document, when=JUNE)
    # A legacy payment metadata discrepancy must not move the GL recognition date.
    Payment.objects.filter(pk=app.payment_id).update(payment_date=MAY)
    key = 'revenue' if kind == 'invoice' else 'expense'
    assert report(doc)['totals'][key] == '0.00'
    assert report(doc, date(2026, 6, 1), date(2026, 6, 30))['totals'][key] == '100.00'


def test_inactive_history_and_contra_source_lines_preserve_sign(document):
    kind, doc, _ = document
    line = doc.lines.get()
    contra = Account.objects.get(account_code='5000' if kind == 'invoice' else '4000')
    line.account = contra
    line.save()
    submit(document)
    pay(document)
    Account.objects.filter(pk=contra.pk).update(is_active=False)
    key = 'expense' if kind == 'invoice' else 'revenue'
    assert report(doc)['totals'][key] == '-100.00'
    assert detail(doc, contra)['total_amount'] == '-100.00'


@pytest.mark.parametrize('role', ['none', 'unclassified'])
def test_other_liability_funding_is_not_assumed_to_be_a_card(document, role):
    kind, doc, _ = document
    loan = save_account(account_code='LOAN', name='Loan', type='liability', normal_balance='credit', cash_role=role)
    submit(document)
    pay(document, account=loan)
    result = report(doc)
    assert result['totals']['net_income'] == '0.00'
    assert result['complete'] == (role == 'none')


@pytest.mark.parametrize('surface', ['api', 'admin', 'import'])
def test_cash_role_history_protection_on_all_write_paths(document, surface, tmp_path):
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient
    from apps.accounting.services.chart_import import import_chart_of_accounts
    _, doc, _ = document
    submit(document)
    pay(document)
    account = Account.objects.get(account_code='1000')
    before = AuditLog.objects.filter(action='account_updated').count()
    if surface == 'import':
        path = tmp_path / 'cash-role.yml'
        path.write_text('accounts:\n  - code: "1000"\n    name: Cash\n    type: asset\n    normal_balance: debit\n    cash_role: none\n')
        with pytest.raises(ValidationError):
            import_chart_of_accounts(path=path)
    else:
        client = APIClient()
        user = get_user_model().objects.create_superuser(username='cash-admin', email='cash@example.invalid', password='test')
        client.force_login(user)
        if surface == 'api':
            response = client.patch(f'/api/v1/accounts/{account.pk}/', {'cash_role':'none'}, format='json')
            assert response.status_code == 400
        else:
            response = client.post(f'/admin/accounting/account/{account.pk}/change/', {
                'account_code':'1000', 'name':'Cash', 'type':'asset', 'normal_balance':'debit',
                'cash_role':'none', 'is_active':'on', '_save':'Save'})
            assert response.status_code == 200 and 'cannot change cash-recognition role' in response.content.decode()
    account.refresh_from_db()
    assert account.cash_role == 'cash' and AuditLog.objects.filter(action='account_updated').count() == before


def test_incomplete_report_and_detail_are_visible_through_saved_view(document):
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient
    from apps.accounting.services.reporting import save_report_view
    _, doc, _ = document
    submit(document)
    app, _ = pay(document)
    PaymentApplication.objects.filter(pk=app.pk).update(journal_entry=None)
    view = save_report_view(entity=doc.entity, name='Cash check', report_type='profit_and_loss', basis='cash',
                           start_date=date(2026, 5, 1), end_date=date(2026, 5, 31))
    client = APIClient()
    assert client.post(f'/api/v1/reports/{view.pk}/run/').status_code in {401, 403}
    user = get_user_model().objects.create_superuser(username='reader', email='reader@example.invalid', password='test')
    client.force_authenticate(user)
    result = client.post(f'/api/v1/reports/{view.pk}/run/')
    rows = client.get(f'/api/v1/reports/{view.pk}/drilldown/?account_code={doc.lines.get().account.account_code}')
    assert result.status_code == rows.status_code == 200
    assert not result.data['complete'] and rows.data['review_items'] == result.data['review_items']


@pytest.mark.django_db(transaction=True)
def test_migration_classifies_only_explicit_existing_evidence():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    old = [('accounting', '0016_payment_refunds')]
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    MigrationExecutor(connection).migrate(old)
    try:
        apps = MigrationExecutor(connection).loader.project_state(old).apps
        Entity = apps.get_model('accounting', 'Entity')
        OldAccount = apps.get_model('accounting', 'Account')
        Bank = apps.get_model('accounting', 'BankAccount')
        entity = Entity.objects.create(name='Migration', slug='cash-migration')
        def account(code, name, kind='asset'):
            return OldAccount.objects.create(entity=entity, account_code=code, name=name, type=kind,
                normal_balance='credit' if kind == 'liability' else 'debit')
        cash = account('1000', 'Cash')
        bank = account('BANK', 'Operating')
        shared = account('SHARED', 'Shared')
        loan = account('CARD?', 'Credit card maybe', 'liability')
        for index, gl in enumerate([bank, shared, shared]):
            Bank.objects.create(entity=entity, name=f'Bank {index}', bank_name='Test', account_number=str(index),
                ledger_account=gl, mapping_review_required=gl.pk == shared.pk)
        ids = [cash.pk, bank.pk, shared.pk, loan.pk]
    finally:
        MigrationExecutor(connection).migrate(latest)
    assert list(Account.objects.filter(pk__in=ids).order_by('pk').values_list('cash_role', flat=True)) == [
        'cash', 'bank', 'unclassified', 'unclassified']


@pytest.mark.parametrize('weights,parts', [([60, 40], [1] * 100), ([80, 20], [33, 33, 34]),
    ([3, 3, 1], [1, 2, 1, 3]), ([0, 20, 30], [17, 11, 22])])
def test_allocation_exhausts_every_line_without_negative_receipts(weights, parts):
    from apps.accounting.selectors.cash_recognition import allocate
    used = [0] * len(weights)
    for part in parts:
        values = allocate(part, weights, used)
        assert min(values) >= 0 and sum(values) == part
        used = [a + b for a, b in zip(used, values)]
        assert all(a <= b for a, b in zip(used, weights))
    assert used == weights


def test_partial_refunds_exhaust_original_mixed_allocation(document):
    kind, doc, _ = document
    first = doc.lines.get()
    first.amount = Decimal('60')
    first.save()
    second = save_account(account_code='SECOND', name='Second', type=first.account.type,
        normal_balance=first.account.normal_balance)
    type(first).objects.create(**{kind:doc}, account=second, amount=40)
    submit(document)
    app, _ = pay(document, '33.33')
    for index, amount in enumerate(['0.01', '13.13', '20.19']):
        refund_payment_application(application=app, amount=Decimal(amount), refund_date=JUNE, refund_reference=f'R{index}')
    for account in [first.account, second]:
        may = Decimal(detail(doc, account)['total_amount'])
        june = Decimal(detail(doc, account, date(2026, 6, 1), date(2026, 6, 30))['total_amount'])
        assert may + june == 0


@pytest.mark.parametrize('role,kind,balance', [('cash', 'liability', 'credit'), ('card', 'asset', 'debit'), ('invalid', 'asset', 'debit')])
def test_role_must_match_account_type(role, kind, balance):
    with pytest.raises(ValidationError):
        save_account(account_code='BADROLE', name='Bad role', type=kind, normal_balance=balance, cash_role=role)


def test_legacy_same_account_settlement_is_not_cash_recognition(document):
    kind, doc, _ = document
    cash = Account.objects.get(account_code='1000')
    party = doc.customer if kind == 'invoice' else doc.vendor
    type(party).objects.filter(pk=party.pk).update(**{
        'default_ar_account' if kind == 'invoice' else 'default_ap_account':cash})
    submit(document)
    payment = Payment.objects.create(entity=doc.entity, source_type=kind, source_id=doc.pk,
        amount=Decimal('100'), payment_date=MAY, account=cash)
    entry = create_and_post_journal_entry(entry_date=MAY, description='Invalid historical self-settlement', lines=[
        JournalLineInput('1000', 'debit', '100'), JournalLineInput('1000', 'credit', '100')])
    PaymentApplication.objects.create(payment=payment, **{kind:doc}, applied_amount=100, journal_entry=entry)
    result = report(doc)
    assert not result['complete'] and result['totals']['net_income'] == '0.00'
    assert any(item['code'] == 'unverifiable_settlement' for item in result['review_items'])


def test_reversal_before_original_is_flagged_in_its_own_period(document):
    _, doc, _ = document
    submit(document)
    _, entry = pay(document, when=JUNE)
    reverse_journal_entry(entry=entry, reversal_date=MAY)
    result = report(doc)
    assert not result['complete'] and result['totals']['net_income'] == '0.00'
    assert any(item['code'] == 'unverifiable_reversal' for item in result['review_items'])


def test_linked_bank_role_cannot_be_contradicted_before_first_posting(api_ingestion_ready):
    from apps.accounting.services.banking import save_bank_account
    cash = Account.objects.get(account_code='1000')
    save_bank_account(name='Bank', bank_name='QA', account_number='ROLE', ledger_account=cash)
    before = AuditLog.objects.count()
    with pytest.raises(ValidationError, match='linked to a bank'):
        save_account(account=cash, account_code=cash.account_code, name=cash.name,
            type=cash.type, normal_balance=cash.normal_balance, cash_role='none')
    cash.refresh_from_db()
    assert cash.cash_role == 'cash' and AuditLog.objects.count() == before
