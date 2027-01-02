"""Regression acceptance for #2, #36 and #44; use disposable PostgreSQL."""
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountingPeriod, AuditLog, Entity, JournalEntry, JournalLine
from apps.accounting.services.posting import JournalLineInput, create_draft_journal_entry, post_journal_entry
from apps.accounting.services.periods import change_period_status
from apps.accounting.services.writes import save_account, save_accounting_period
from apps.accounting.services.chart_import import import_chart_of_accounts
from apps.accounting.services.reporting import generate_balance_sheet, generate_profit_and_loss
from apps.accounting.selectors.balances import trial_balance
from apps.accounting.selectors.reporting import trial_balance_as_of

pytestmark = pytest.mark.django_db
DAY = date(2026, 5, 1)


@pytest.fixture
def books():
    cash = save_account(account_code='1000', name='Cash', type='asset', normal_balance='debit')
    revenue = save_account(account_code='4000', name='Revenue', type='revenue', normal_balance='credit')
    period = save_accounting_period(start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
    draft = create_draft_journal_entry(entry_date=DAY, description='Sale', lines=[
        JournalLineInput('1000', 'debit', '100'), JournalLineInput('4000', 'credit', '100')])
    return cash, revenue, period, draft


def save_existing(account, **changes):
    values = {key: getattr(account, key) for key in ('account_code', 'name', 'type', 'normal_balance', 'is_active')}
    return save_account(account=account, **(values | changes))


def test_inactive_history_remains_in_reports(books):
    cash, revenue, period, draft = books
    post_journal_entry(entry=draft)
    before = generate_balance_sheet(as_of=DAY)
    save_existing(cash, is_active=False)
    save_existing(revenue, is_active=False)
    assert generate_balance_sheet(as_of=DAY) == before
    assert generate_profit_and_loss(start_date=DAY, end_date=DAY)['totals']['revenue'] == '100.00'
    for rows in (trial_balance(), trial_balance_as_of(as_of=DAY)):
        assert {row['account_code']: row['balance'] for row in rows} == {'1000': '100.00', '4000': '100.00'}


@pytest.mark.parametrize('surface', ['service', 'api', 'import', 'admin'])
def test_posted_account_reclassification_rejected(books, surface, tmp_path):
    cash, revenue, period, draft = books
    post_journal_entry(entry=draft)
    before = AuditLog.objects.filter(action='account_updated').count()
    if surface == 'service':
        revenue.type = 'liability'  # Already mutated by a caller/form.
        with pytest.raises(ValidationError):
            save_existing(revenue)
    elif surface == 'import':
        path = tmp_path / 'coa.yml'
        path.write_text('accounts:\n  - code: "4000"\n    name: Revenue\n    type: liability\n    normal_balance: credit\n')
        with pytest.raises(ValidationError):
            import_chart_of_accounts(path=path)
    else:
        client = APIClient()
        user = get_user_model().objects.create_superuser(username='admin', email='test@example.invalid', password='test')
        client.force_login(user)
        if surface == 'api':
            assert client.patch(f'/api/v1/accounts/{revenue.pk}/', {'type': 'liability'}, format='json').status_code == 400
        else:
            response = client.post(f'/admin/accounting/account/{revenue.pk}/change/', {
                'account_code': '4000', 'name': 'Revenue', 'type': 'liability', 'normal_balance': 'credit', 'is_active': 'on', '_save': 'Save'})
            assert response.status_code == 200
            assert 'Account type and normal balance cannot change' in response.content.decode()
    revenue.refresh_from_db()
    assert revenue.type == 'revenue'
    assert AuditLog.objects.filter(action='account_updated').count() == before


@pytest.mark.parametrize('bad', ['inactive', 'foreign_account', 'side', 'one_line', 'unbalanced', 'missing_period', 'closed_period', 'invalid_period'])
def test_posting_revalidates_persisted_facts(books, bad):
    cash, revenue, period, draft = books
    if bad == 'inactive':
        save_existing(revenue, is_active=False)
    elif bad == 'foreign_account':
        foreign = Entity.objects.create(name='Other', slug='other')
        Account.objects.filter(pk=revenue.pk).update(entity=foreign)
    elif bad == 'side':
        JournalLine.objects.create(journal_entry=draft, account=cash, side='invalid', amount=1)
    elif bad == 'one_line':
        draft.lines.filter(side='credit').delete()
    elif bad == 'unbalanced':
        draft.lines.filter(side='credit').update(amount=99)
    elif bad == 'missing_period':
        JournalEntry.objects.filter(pk=draft.pk).update(date=date(2027, 1, 1))
    elif bad == 'invalid_period':
        AccountingPeriod.objects.filter(pk=period.pk).update(status='invalid')
    else:
        change_period_status(period=period, status='closed')
    before = AuditLog.objects.count()
    with pytest.raises(ValidationError):
        post_journal_entry(entry=draft)
    draft.refresh_from_db()
    assert draft.status == 'draft' and draft.posted_at is None
    assert AuditLog.objects.count() == before
    assert all(Decimal(row['balance']) == 0 for row in trial_balance())


@pytest.mark.parametrize('locked', [False, True])
@pytest.mark.parametrize('surface', ['service', 'api', 'admin'])
def test_period_history_edits_rejected(books, locked, surface):
    cash, revenue, period, draft = books
    post_journal_entry(entry=draft)
    if locked:
        change_period_status(period=period, status='locked')
    before = AuditLog.objects.filter(action='period_updated').count()
    if surface == 'service':
        period.start_date = date(2026, 6, 1)
        with pytest.raises(ValidationError):
            save_accounting_period(period=period, start_date=period.start_date, end_date=period.end_date)
    else:
        client = APIClient()
        user = get_user_model().objects.create_superuser(username='admin', email='test@example.invalid', password='test')
        client.force_login(user)
        if surface == 'api':
            assert client.patch(f'/api/v1/periods/{period.pk}/', {'start_date': '2026-06-01'}, format='json').status_code == 400
        else:
            response = client.post(f'/admin/accounting/accountingperiod/{period.pk}/change/', {
                'name': '', 'start_date': '2026-06-01', 'end_date': '2026-12-31', '_save': 'Save'})
            assert response.status_code == (302 if locked else 200)
            if not locked:
                assert 'Period dates must retain all assigned' in response.content.decode()
    period.refresh_from_db()
    assert period.start_date == date(2026, 1, 1)
    assert AuditLog.objects.filter(action='period_updated').count() == before


def test_stale_period_cannot_overwrite_lock_or_reopen(books):
    cash, revenue, period, draft = books
    stale = AccountingPeriod.objects.get(pk=period.pk)
    change_period_status(period=period, status='locked')
    with pytest.raises(ValidationError):
        save_accounting_period(period=stale, start_date=stale.start_date, end_date=stale.end_date, name='changed')
    with pytest.raises(ValidationError):
        change_period_status(period=stale, status='open')
    period.refresh_from_db()
    assert period.status == 'locked'


def test_reversed_history_remains_protected(books):
    from apps.accounting.services.reversal import reverse_journal_entry
    cash, revenue, period, draft = books
    posted = post_journal_entry(entry=draft)
    reverse_journal_entry(entry=posted, reversal_date=date(2026, 6, 1))
    with pytest.raises(ValidationError):
        save_existing(revenue, type='liability')
    with pytest.raises(ValidationError):
        save_accounting_period(period=period, start_date=date(2026, 6, 1), end_date=period.end_date)
    save_existing(cash, is_active=False)
    assert {row['account_code']: row['balance'] for row in trial_balance_as_of(as_of=DAY)}['1000'] == '100.00'
    assert {row['account_code']: row['balance'] for row in trial_balance()}['1000'] == '0.00'


def test_safe_edits_and_valid_posting_still_work(books):
    cash, revenue, period, draft = books
    save_existing(revenue, type='liability')  # No posted history yet.
    save_existing(revenue, type='revenue')
    save_accounting_period(period=period, start_date=date(2026, 2, 1), end_date=period.end_date, name='Renamed')
    posted = post_journal_entry(entry=draft)
    assert posted.status == 'posted' and posted.posted_at
    save_existing(revenue, name='Sales')
    save_accounting_period(period=period, start_date=date(2026, 3, 1), end_date=period.end_date, name='Retains sale')
    assert generate_balance_sheet(as_of=DAY)['totals']['difference'] == '0.00'
    change_period_status(period=period, status='closed')
    change_period_status(period=period, status='open')
    assert period.status == 'open'


def test_stale_draft_cannot_edit_or_delete_posted_entry(books):
    from apps.accounting.services.posting import update_draft_journal_entry
    from apps.accounting.services.audit import delete_accounting_record
    cash, revenue, period, draft = books
    post_journal_entry(entry=draft)
    before = AuditLog.objects.count()
    with pytest.raises(ValidationError):
        update_draft_journal_entry(entry=draft, description='overwrite')
    with pytest.raises(ValidationError):
        delete_accounting_record(record=draft, user=None)
    draft.refresh_from_db()
    assert draft.status == 'posted' and draft.description == 'Sale'
    assert AuditLog.objects.count() == before


def test_posting_audit_failure_rolls_back_all_posting_fields(books):
    from unittest.mock import patch
    cash, revenue, period, draft = books
    before = AuditLog.objects.count()
    with patch('apps.accounting.services.posting.audit_success', side_effect=RuntimeError('Unavailable')):
        with pytest.raises(RuntimeError):
            post_journal_entry(entry=draft)
    draft.refresh_from_db()
    assert draft.status == 'draft' and draft.posted_at is None
    assert AuditLog.objects.count() == before
    assert all(row['balance'] == '0.00' for row in trial_balance())


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('mutation', ['account', 'period'])
def test_posting_waits_for_configuration_change_then_revalidates(mutation):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from django.db import close_old_connections, transaction
    cash = save_account(account_code='1000', name='Cash', type='asset', normal_balance='debit')
    revenue = save_account(account_code='4000', name='Revenue', type='revenue', normal_balance='credit')
    period = save_accounting_period(start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
    draft = create_draft_journal_entry(entry_date=DAY, description='Concurrent sale', lines=[
        JournalLineInput('1000', 'debit', '100'), JournalLineInput('4000', 'credit', '100')])
    started = Event()
    def post():
        close_old_connections()
        try:
            started.set()
            with pytest.raises(ValidationError):
                post_journal_entry(entry=draft)
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            if mutation == 'account':
                save_existing(revenue, is_active=False)
            else:
                change_period_status(period=period, status='locked')
            future = pool.submit(post)
            assert started.wait(5)
        future.result(timeout=10)
    draft.refresh_from_db()
    assert draft.status == 'draft' and draft.posted_at is None
    assert not AuditLog.objects.filter(action='journal_entry_posted').exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('mutation', ['account', 'period'])
def test_history_edit_waits_for_posting_then_rejects(mutation):
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event
    from unittest.mock import patch
    from django.db import close_old_connections
    from apps.accounting.services.audit import audit_success
    cash = save_account(account_code='1000', name='Cash', type='asset', normal_balance='debit')
    revenue = save_account(account_code='4000', name='Revenue', type='revenue', normal_balance='credit')
    period = save_accounting_period(start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
    draft = create_draft_journal_entry(entry_date=DAY, description='Concurrent sale', lines=[
        JournalLineInput('1000', 'debit', '100'), JournalLineInput('4000', 'credit', '100')])
    posting_ready, release, edit_started = Event(), Event(), Event()
    def held_audit(**kwargs):
        result = audit_success(**kwargs)
        posting_ready.set()
        assert release.wait(10)
        return result
    def post():
        close_old_connections()
        try:
            post_journal_entry(entry=draft)
        finally:
            close_old_connections()
    def edit():
        close_old_connections()
        try:
            edit_started.set()
            with pytest.raises(ValidationError):
                if mutation == 'account':
                    save_existing(revenue, type='liability')
                else:
                    save_accounting_period(period=period, start_date=date(2026, 6, 1), end_date=period.end_date)
        finally:
            close_old_connections()
    with patch('apps.accounting.services.posting.audit_success', side_effect=held_audit):
        with ThreadPoolExecutor(max_workers=2) as pool:
            posting = pool.submit(post)
            try:
                assert posting_ready.wait(5)
                editing = pool.submit(edit)
                assert edit_started.wait(5)
                with pytest.raises(TimeoutError):
                    editing.result(timeout=0.2)
            finally:
                release.set()
            posting.result(timeout=10)
            editing.result(timeout=10)
    revenue.refresh_from_db()
    period.refresh_from_db()
    assert revenue.type == 'revenue' and period.start_date == date(2026, 1, 1)
    assert generate_balance_sheet(as_of=DAY)['totals']['difference'] == '0.00'
