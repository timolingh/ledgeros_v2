"""#35: signed account and earnings detail reconciles with displayed reports."""
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounting.models import Account, AuditLog, Entity, JournalEntry, JournalLine
from apps.accounting.services import (
    JournalLineInput, create_and_post_journal_entry, create_draft_journal_entry,
    generate_balance_sheet, generate_profit_and_loss, generate_report_drilldown,
    reverse_journal_entry, save_report_view,
)
from .test_reporting_service import reporting_ready
from .test_reporting_api import api_client

pytestmark = pytest.mark.django_db
START, END = date(2026, 5, 1), date(2026, 5, 31)


def post(code, side, amount, when=START, draft=False):
    offset = '3000' if code == '1000' else '1000'
    service = create_draft_journal_entry if draft else create_and_post_journal_entry
    return service(entry_date=when, description='Drill-down regression', lines=[
        JournalLineInput(account_code=code, side=side, amount=Decimal(amount)),
        JournalLineInput(account_code=offset, side='credit' if side == 'debit' else 'debit', amount=Decimal(amount)),
    ])


def detail(code, report_type='profit_and_loss', **kwargs):
    dates = {'as_of': END} if report_type == 'balance_sheet' else {'start_date': START, 'end_date': END}
    return generate_report_drilldown(account_code=code, report_type=report_type, **(dates | kwargs))


def assert_total(result, expected):
    assert sum((Decimal(row['amount']) for row in result['rows']), Decimal('0')) == Decimal(expected)
    assert Decimal(result['total_amount']) == Decimal(expected)


@pytest.mark.parametrize('code,side,report_type', [
    ('4000', 'credit', 'profit_and_loss'), ('5000', 'debit', 'profit_and_loss'),
    ('1000', 'debit', 'balance_sheet'), ('2000', 'credit', 'balance_sheet'), ('3000', 'credit', 'balance_sheet'),
])
def test_signed_normal_and_contra_rows_match_report(reporting_ready, code, side, report_type):
    post(code, side, '100')
    post(code, 'debit' if side == 'credit' else 'credit', '25')
    result = detail(code, report_type)
    assert [row['amount'] for row in result['rows']] == ['100.00', '-25.00']
    assert [row['unsigned_amount'] for row in result['rows']] == ['100.00', '25.00']
    assert_total(result, '75')
    report = (generate_balance_sheet(as_of=END) if report_type == 'balance_sheet'
              else generate_profit_and_loss(start_date=START, end_date=END))
    row = next(row for section in report['sections'] for row in section['accounts'] if row['account_code'] == code)
    assert result['total_amount'] == row['balance' if report_type == 'balance_sheet' else 'amount']


def test_reversal_dates_and_draft_exclusion_preserve_zero_reconciliation(reporting_ready):
    entry = post('4000', 'credit', '100')
    reverse_journal_entry(entry=entry, reversal_date=date(2026, 5, 20))
    post('4000', 'credit', '999', draft=True)
    assert_total(detail('4000'), '0')
    assert {row['journal_entry_status'] for row in detail('4000')['rows']} == {'posted', 'reversed'}
    assert_total(detail('4000', end_date=date(2026, 5, 19)), '100')
    report = generate_profit_and_loss(start_date=START, end_date=END)
    assert report['totals']['revenue'] == '0.00'


def test_earnings_detail_is_cumulative_with_signed_contributions(reporting_ready):
    post('4000', 'credit', '30', date(2026, 1, 1))
    post('4000', 'credit', '100')
    post('4000', 'debit', '10')
    post('5000', 'debit', '40')
    post('5000', 'credit', '5')
    post('4000', 'credit', '999', date(2026, 6, 1))
    post('5000', 'debit', '999', draft=True)
    Account.objects.filter(account_code='4000').update(is_active=False)
    before = (JournalEntry.objects.count(), JournalLine.objects.count(), AuditLog.objects.count())
    result = detail('current_earnings', 'balance_sheet')
    assert result['synthetic'] is True
    assert [row['amount'] for row in result['rows']] == ['30.00', '100.00', '-10.00', '-40.00', '5.00']
    assert_total(result, '85')
    assert result['total_amount'] == generate_balance_sheet(as_of=END)['totals']['net_income']
    assert_total(detail('4000'), '90')
    assert_total(detail('5000'), '35')
    assert_total(detail('1000', 'balance_sheet'), '85')
    assert before == (JournalEntry.objects.count(), JournalLine.objects.count(), AuditLog.objects.count())


@pytest.mark.parametrize('amount', ['0', '-40'])
def test_zero_and_negative_earnings_have_reconciling_detail(reporting_ready, amount):
    if amount != '0':
        post('5000', 'debit', '40')
    result = detail('current_earnings', 'balance_sheet')
    assert_total(result, amount)
    assert result['total_amount'] == generate_balance_sheet(as_of=END)['totals']['net_income']


@pytest.mark.parametrize('params', [
    {'account_code': 'missing'}, {'account_code': 'foreign'}, {'account_code': '1000'},
    {'account_code': '4000', 'basis': 'unknown'}, {'account_code': '4000', 'start_date': None},
    {'account_code': '4000', 'start_date': END, 'end_date': START},
    {'account_code': 'current_earnings'},
    {'account_code': '4000', 'report_type': 'balance_sheet', 'as_of': END},
    {'account_code': 'current_earnings', 'report_type': 'balance_sheet', 'as_of': None},
    {'account_code': 'current_earnings', 'report_type': 'balance_sheet', 'as_of': END, 'basis': 'cash'},
    {'account_code': '4000', 'report_type': 'unknown'},
])
def test_invalid_drilldown_has_validation_error(reporting_ready, params):
    other = Entity.objects.create(name='Other', slug='other')
    Account.objects.create(entity=other, account_code='foreign', name='Foreign', type='revenue', normal_balance='credit')
    with pytest.raises(ValidationError):
        generate_report_drilldown(**({'report_type': 'profit_and_loss', 'start_date': START, 'end_date': END} | params))


def test_saved_balance_sheet_earnings_api_and_validation(api_client, reporting_ready):
    post('4000', 'credit', '100')
    post('5000', 'debit', '30')
    view = save_report_view(name='Balance sheet detail', report_type='balance_sheet', as_of_date=END)
    path = f'/api/v1/reports/{view.pk}/drilldown/'
    response = api_client.get(path, {'account_code': 'current_earnings'})
    assert response.status_code == 200
    assert_total(response.data, '70')
    for code in ['missing', '4000', '']:
        assert api_client.get(path, {'account_code': code}).status_code == 400
    assert APIClient().get(path, {'account_code': 'current_earnings'}).status_code in [401, 403]
