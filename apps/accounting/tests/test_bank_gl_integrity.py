"""#43: dedicated GL balances, explicit outstanding items, immutable close history."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError

from apps.accounting.models import Account, AuditLog, BankAccount, BankReconciliation, JournalEntry
from apps.accounting.selectors.banking import bank_account_balance, reconciliation_review
from apps.accounting.services import JournalLineInput, create_and_post_journal_entry, reverse_journal_entry
from apps.accounting.services.banking import (
    save_bank_account, link_bank_journal_line, create_bank_reconciliation, create_bank_statement_line,
    match_bank_statement_line, complete_bank_reconciliation, replace_bank_reconciliation,
)
from .test_banking_services import entity, period, cash_account, bank_account, revenue_account, expense_account

pytestmark = pytest.mark.django_db


def posting(bank, offset, amount, when=date(2026, 5, 1)):
    amount = Decimal(amount)
    entry = create_and_post_journal_entry(entry_date=when, description='Bank GL test', lines=[
        JournalLineInput(account_code=bank.ledger_account.account_code, side='debit' if amount > 0 else 'credit', amount=abs(amount)),
        JournalLineInput(account_code=offset.account_code, side='credit' if amount > 0 else 'debit', amount=abs(amount)),
    ])
    return entry.lines.get(account=bank.ledger_account)


def statement_match(recon, line, statement_date=None):
    bank_tx = link_bank_journal_line(bank_account=recon.bank_account, journal_line=line)
    statement = create_bank_statement_line(bank_account=recon.bank_account, statement_date=statement_date or line.journal_entry.date,
        amount=line.amount if line.side == 'debit' else -line.amount)
    return match_bank_statement_line(reconciliation=recon, statement_line=statement, bank_transaction=bank_tx)


def test_direct_journal_and_reversal_drive_bank_balance(bank_account, revenue_account, period):
    line = posting(bank_account, revenue_account, '100')
    assert bank_account_balance(bank_account) == Decimal('100')
    reverse_journal_entry(entry=line.journal_entry, reversal_date=date(2026, 5, 2))
    assert bank_account_balance(bank_account) == 0
    assert bank_account_balance(bank_account, as_of=date(2026, 5, 1)) == Decimal('100')


def test_dedicated_mapping_and_history_cannot_be_reassigned(bank_account, revenue_account, period):
    with pytest.raises(ValidationError):
        save_bank_account(name='Duplicate', account_number='other', bank_name='Bank', ledger_account=bank_account.ledger_account)
    posting(bank_account, revenue_account, '100')
    other = Account.objects.create(entity=bank_account.entity, account_code='1020', name='Other cash', type='asset', normal_balance='debit')
    with pytest.raises(ValidationError):
        save_bank_account(bank_account=bank_account, name=bank_account.name, account_number=bank_account.account_number,
                          bank_name=bank_account.bank_name, ledger_account=other)
    bank_account.refresh_from_db()
    assert bank_account.ledger_account_id != other.pk


def test_outstanding_payment_carries_forward_without_reposting(bank_account, revenue_account, expense_account, period):
    deposit = posting(bank_account, revenue_account, '1000')
    payment = posting(bank_account, expense_account, '-100', date(2026, 5, 2))
    recon = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31),
                                       statement_ending_balance=Decimal('1000'))
    statement_match(recon, deposit)
    count = JournalEntry.objects.count()
    with pytest.raises(ValidationError, match='outstanding'):
        complete_bank_reconciliation(reconciliation=recon)
    completed = complete_bank_reconciliation(reconciliation=recon, outstanding_line_ids=[payment.pk])
    assert completed.completion_snapshot['book_balance'] == '900.00'
    assert completed.completion_snapshot['outstanding_balance'] == '-100.00'
    assert not reconciliation_review(completed)['review_required']
    june = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 6, 1), end_date=date(2026, 6, 30),
                                      statement_opening_balance=Decimal('1000'), statement_ending_balance=Decimal('900'))
    statement_match(june, payment, date(2026, 6, 3))
    complete_bank_reconciliation(reconciliation=june)
    assert JournalEntry.objects.count() == count
    assert not reconciliation_review(completed)['review_required']


def test_opening_balance_requires_explicit_gl_evidence(bank_account, revenue_account, period):
    opening = posting(bank_account, revenue_account, '500', date(2026, 1, 1))
    recon = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31),
        statement_opening_balance=Decimal('500'), statement_ending_balance=Decimal('500'), opening_cleared_line_ids=[opening.pk])
    complete_bank_reconciliation(reconciliation=recon)
    assert recon.matches.count() == 0
    assert not reconciliation_review(BankReconciliation.objects.get(pk=recon.pk))['review_required']


def test_backdated_change_requires_review_and_audited_replacement(bank_account, revenue_account, expense_account, period):
    deposit = posting(bank_account, revenue_account, '100')
    original = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31),
                                          statement_ending_balance=Decimal('100'))
    match = statement_match(original, deposit)
    original = complete_bank_reconciliation(reconciliation=original)
    snapshot = original.completion_snapshot
    adjustment = posting(bank_account, expense_account, '-10', date(2026, 5, 15))
    assert reconciliation_review(original)['review_required']
    replacement = replace_bank_reconciliation(reconciliation=original, reason='Review backdated payment')
    match_bank_statement_line(reconciliation=replacement, statement_line=match.statement_line, bank_transaction=match.bank_transaction)
    complete_bank_reconciliation(reconciliation=replacement, outstanding_line_ids=[adjustment.pk])
    original.refresh_from_db()
    assert original.status == 'completed' and original.completion_snapshot == snapshot
    assert original.matches.count() == 1
    assert not original.matches.get().is_current
    replacement.refresh_from_db()
    assert replacement.matches.get().is_current
    assert not reconciliation_review(replacement)['review_required']
    assert AuditLog.objects.filter(action='bank_reconciliation_replacement_created').count() == 1


def test_completion_audit_failure_rolls_back(bank_account, revenue_account, period):
    line = posting(bank_account, revenue_account, '100')
    recon = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31),
                                       statement_ending_balance=Decimal('100'))
    statement_match(recon, line)
    with patch('apps.accounting.services.banking.audit_success', side_effect=RuntimeError('failure')):
        with pytest.raises(RuntimeError):
            complete_bank_reconciliation(reconciliation=recon)
    recon.refresh_from_db()
    assert recon.status == 'open' and recon.completion_snapshot == {}


@pytest.mark.parametrize('reversal_date,needs_review', [(date(2026, 5, 2), True), (date(2026, 6, 2), False)])
def test_completed_review_respects_reversal_date(bank_account, revenue_account, period, reversal_date, needs_review):
    line = posting(bank_account, revenue_account, '100')
    recon = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), statement_ending_balance='100')
    statement_match(recon, line)
    complete_bank_reconciliation(reconciliation=recon)
    reverse_journal_entry(entry=line.journal_entry, reversal_date=reversal_date)
    assert reconciliation_review(recon)['review_required'] is needs_review


def test_reversal_lines_can_be_matched_without_reposting(bank_account, revenue_account, period):
    line = posting(bank_account, revenue_account, '100')
    reversal = reverse_journal_entry(entry=line.journal_entry, reversal_date=date(2026, 5, 2))
    recon = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), statement_ending_balance='0')
    statement_match(recon, line)
    statement_match(recon, reversal.lines.get(account=bank_account.ledger_account))
    complete_bank_reconciliation(reconciliation=recon)
    assert JournalEntry.objects.count() == 2
    assert bank_account_balance(bank_account) == 0
    assert not reconciliation_review(recon)['review_required']


def test_link_is_idempotent_and_draft_excluded(bank_account, revenue_account, period):
    from apps.accounting.services import create_draft_journal_entry
    entry = create_draft_journal_entry(entry_date=date(2026, 5, 1), description='Draft', lines=[
        JournalLineInput(account_code=bank_account.ledger_account.account_code, side='debit', amount='100'),
        JournalLineInput(account_code=revenue_account.account_code, side='credit', amount='100'),
    ])
    with pytest.raises(ValidationError):
        link_bank_journal_line(bank_account=bank_account, journal_line=entry.lines.get(side='debit'))
    assert bank_account_balance(bank_account) == 0
    line = posting(bank_account, revenue_account, '50')
    tx = link_bank_journal_line(bank_account=bank_account, journal_line=line)
    assert link_bank_journal_line(bank_account=bank_account, journal_line=line).pk == tx.pk
    assert AuditLog.objects.filter(action='bank_journal_line_linked').count() == 1
    with pytest.raises(ValidationError):
        link_bank_journal_line(bank_account=bank_account, journal_line=line.journal_entry.lines.get(account=revenue_account))


@pytest.mark.parametrize('evidence', [[], [999999], [True]])
def test_invalid_opening_evidence_cannot_complete(bank_account, revenue_account, period, evidence):
    posting(bank_account, revenue_account, '500', date(2026, 1, 1))
    with pytest.raises(ValidationError):
        recon = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31),
            statement_opening_balance='500', statement_ending_balance='500', opening_cleared_line_ids=evidence)
        complete_bank_reconciliation(reconciliation=recon)
    assert not BankReconciliation.objects.filter(status='completed').exists()


def test_replacement_audit_failure_preserves_active_original_matches(bank_account, revenue_account, period):
    line = posting(bank_account, revenue_account, '100')
    original = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), statement_ending_balance='100')
    match = statement_match(original, line)
    original = complete_bank_reconciliation(reconciliation=original)
    with pytest.raises(ValidationError):
        replace_bank_reconciliation(reconciliation=original, reason=' ')
    replacement = replace_bank_reconciliation(reconciliation=original, reason='Reverify evidence')
    match_bank_statement_line(reconciliation=replacement, statement_line=match.statement_line, bank_transaction=match.bank_transaction)
    with patch('apps.accounting.services.banking.audit_success', side_effect=RuntimeError('failure')):
        with pytest.raises(RuntimeError):
            complete_bank_reconciliation(reconciliation=replacement)
    assert original.matches.get().is_current
    assert not replacement.matches.get().is_current
    replacement.refresh_from_db()
    assert replacement.status == 'open' and replacement.completion_snapshot == {}
    with pytest.raises(ValidationError):
        complete_bank_reconciliation(reconciliation=original)


def test_review_surfaces_preserve_completed_status_and_unavailable_balance(bank_account, revenue_account, period):
    from apps.accounting.api.serializers import BankAccountSerializer, BankReconciliationSerializer
    from apps.accounting.admin import BankAccountAdmin, BankReconciliationAdmin
    from django.contrib.admin.sites import AdminSite
    line = posting(bank_account, revenue_account, '100')
    recon = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), statement_ending_balance='100')
    statement_match(recon, line)
    recon = complete_bank_reconciliation(reconciliation=recon)
    BankAccount.objects.filter(pk=bank_account.pk).update(mapping_review_required=True)
    bank_account.refresh_from_db()
    data = BankAccountSerializer(bank_account).data
    assert data['current_balance'] is None and data['mapping_review_reasons']
    data = BankReconciliationSerializer(recon).data
    assert data['status'] == 'completed' and data['book_balance'] is None
    assert data['review']['review_required'] and data['completion_snapshot']['book_balance'] == '100.00'
    assert 'review' in BankAccountAdmin(BankAccount, AdminSite()).current_balance(bank_account).lower()
    assert 'review' in BankReconciliationAdmin(BankReconciliation, AdminSite()).review(recon).lower()
    with pytest.raises(ValidationError):
        create_bank_statement_line(bank_account=bank_account, statement_date=date(2026, 5, 2), amount='100')


# Real AR/AP settlement journals use the same GL linkage, with no new bank posting.
from .test_api_ingestion import api_ingestion_ready
from .test_document_posting import document
from .test_payment_applications import settlement, apply


def test_payment_application_is_matchable_without_duplicate_settlement(settlement):
    kind, doc, payment = settlement
    application, entry = apply(settlement)
    bank = save_bank_account(name='Settlement bank', account_number='settlement', bank_name='Bank', ledger_account=payment.account)
    line = entry.lines.get(account=payment.account)
    before = JournalEntry.objects.count()
    tx = link_bank_journal_line(bank_account=bank, journal_line=line)
    assert tx.journal_entry_id == application.journal_entry_id
    assert bank_account_balance(bank) == (Decimal('60') if kind == 'invoice' else Decimal('-60'))
    assert JournalEntry.objects.count() == before


@pytest.mark.django_db(transaction=True)
def test_migration_preserves_shared_and_ambiguous_history(bank_account, revenue_account, period):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from apps.accounting.models import BankTransaction
    from apps.accounting.services.banking import record_bank_transaction
    good = record_bank_transaction(bank_account=bank_account, transaction_date=date(2026, 5, 1), amount=Decimal('100'),
                                   transaction_type='deposit', offset_account=revenue_account)
    ambiguous = record_bank_transaction(bank_account=bank_account, transaction_date=date(2026, 5, 2), amount=Decimal('50'),
                                        transaction_type='deposit', offset_account=revenue_account)
    journals = list(JournalEntry.objects.order_by('pk').values())
    audits = list(AuditLog.objects.order_by('pk').values())
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    old = [('accounting', '0014_sync_event_identity')]
    MigrationExecutor(connection).migrate(old)
    try:
        apps = MigrationExecutor(connection).loader.project_state(old).apps
        Bank = apps.get_model('accounting', 'BankAccount')
        HistoricalAccount = apps.get_model('accounting', 'Account')
        Tx = apps.get_model('accounting', 'BankTransaction')
        Recon = apps.get_model('accounting', 'BankReconciliation')
        duplicate = Tx.objects.get(pk=ambiguous.pk)
        duplicate.pk = None
        duplicate.save()
        shared_gl = HistoricalAccount.objects.create(entity_id=bank_account.entity_id, account_code='1090', name='Shared legacy', type='asset', normal_balance='debit')
        shared = [Bank.objects.create(entity_id=bank_account.entity_id, ledger_account_id=shared_gl.pk,
                  name=f'Legacy {i}', account_number=f'legacy{i}', bank_name='Bank') for i in range(2)]
        legacy = Recon.objects.create(entity_id=bank_account.entity_id, bank_account_id=bank_account.pk,
                  start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), status='completed', statement_ending_balance='150', cleared_balance='150')
        tx_snapshot = list(Tx.objects.order_by('pk').values())
    finally:
        MigrationExecutor(connection).migrate(latest)
    good.refresh_from_db()
    ambiguous.refresh_from_db()
    assert good.journal_line_id is not None and ambiguous.journal_line_id is None
    assert BankTransaction.objects.get(pk=duplicate.pk).journal_line_id is None
    assert BankAccount.objects.filter(pk__in=[bank.pk for bank in shared], mapping_review_required=True).count() == 2
    assert list(JournalEntry.objects.order_by('pk').values()) == journals
    assert list(AuditLog.objects.order_by('pk').values()) == audits
    for original in tx_snapshot:
        migrated = BankTransaction.objects.values().get(pk=original['id'])
        assert all(migrated[key] == value for key, value in original.items())
    legacy = BankReconciliation.objects.get(pk=legacy.pk)
    assert legacy.status == 'completed' and legacy.completion_snapshot == {}
    assert reconciliation_review(legacy)['review_required']
    with pytest.raises(ValidationError, match='historical'):
        link_bank_journal_line(bank_account=bank_account, journal_line=ambiguous.journal_entry.lines.get(account=bank_account.ledger_account))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('operation', ['link', 'complete'])
def test_concurrent_bank_operations_are_serialized(bank_account, revenue_account, period, operation):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import connections
    line = posting(bank_account, revenue_account, '100')
    recon = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), statement_ending_balance='100')
    if operation == 'complete':
        statement_match(recon, line)
    barrier = Barrier(2)

    def run():
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            if operation == 'link':
                return link_bank_journal_line(bank_account=bank_account, journal_line=line).pk
            return complete_bank_reconciliation(reconciliation=recon).pk
        except ValidationError:
            return None
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(), range(2)))
    if operation == 'link':
        assert results[0] == results[1] and results[0] is not None
        assert AuditLog.objects.filter(action='bank_journal_line_linked').count() == 1
    else:
        assert results.count(None) == 1
        assert AuditLog.objects.filter(action='bank_reconciliation_completed').count() == 1


def test_legacy_completion_can_be_replaced_with_verified_opening(bank_account, revenue_account, period):
    line = posting(bank_account, revenue_account, '100')
    original = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), statement_ending_balance='100')
    match = statement_match(original, line)
    # A pre-migration completion has its original matches but no GL proof.
    BankReconciliation.objects.filter(pk=original.pk).update(status='completed', statement_opening_balance=None)
    with pytest.raises(ValidationError, match='opening balance'):
        replace_bank_reconciliation(reconciliation=original, reason='Verify legacy completion')
    replacement = replace_bank_reconciliation(reconciliation=original, reason='Verify legacy completion', statement_opening_balance='0')
    match_bank_statement_line(reconciliation=replacement, statement_line=match.statement_line, bank_transaction=match.bank_transaction)
    complete_bank_reconciliation(reconciliation=replacement)
    original.refresh_from_db()
    assert original.status == 'completed' and original.completion_snapshot == {}
    assert reconciliation_review(original)['review_required']
    assert not reconciliation_review(replacement)['review_required']
    assert JournalEntry.objects.count() == 1


def test_predecessor_replacement_requires_downstream_review(bank_account, revenue_account, period):
    line = posting(bank_account, revenue_account, '100')
    may = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 5, 1), end_date=date(2026, 5, 31), statement_ending_balance='100')
    match = statement_match(may, line)
    complete_bank_reconciliation(reconciliation=may)
    june = create_bank_reconciliation(bank_account=bank_account, start_date=date(2026, 6, 1), end_date=date(2026, 6, 30),
                                      statement_opening_balance='100', statement_ending_balance='100')
    complete_bank_reconciliation(reconciliation=june)
    assert not reconciliation_review(june)['review_required']
    new_may = replace_bank_reconciliation(reconciliation=may, reason='Reverify May')
    match_bank_statement_line(reconciliation=new_may, statement_line=match.statement_line, bank_transaction=match.bank_transaction)
    complete_bank_reconciliation(reconciliation=new_may)
    assert reconciliation_review(june)['review_required']
    new_june = replace_bank_reconciliation(reconciliation=june, reason='Verify updated predecessor')
    complete_bank_reconciliation(reconciliation=new_june)
    assert not reconciliation_review(new_june)['review_required']
