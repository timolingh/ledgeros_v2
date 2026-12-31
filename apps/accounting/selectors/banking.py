from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError

from apps.accounting.models import Account, BankAccount, BankReconciliation, JournalEntry, JournalLine


def bank_mapping_errors(bank_account):
    bank = BankAccount.objects.select_related("ledger_account").get(pk=bank_account.pk)
    errors = []
    if bank.mapping_review_required or BankAccount.objects.filter(ledger_account_id=bank.ledger_account_id).exclude(pk=bank.pk).exists():
        errors.append("Shared or unverified bank GL mapping requires operator review.")
    account = bank.ledger_account
    if account.entity_id != bank.entity_id or account.type != Account.AccountType.ASSET or account.normal_balance != Account.NormalBalance.DEBIT:
        errors.append("Bank mapping must be a same-entity debit-normal asset account.")
    return errors


def bank_ledger_lines(bank_account, as_of=None):
    errors = bank_mapping_errors(bank_account)
    if errors:
        raise ValidationError(errors)
    bank = BankAccount.objects.get(pk=bank_account.pk)
    rows = JournalLine.objects.select_related("journal_entry").filter(
        account_id=bank.ledger_account_id, journal_entry__entity_id=bank.entity_id,
        journal_entry__status__in=JournalEntry.ledger_affecting_statuses(),
    )
    if as_of is not None:
        rows = rows.filter(journal_entry__date__lte=as_of)
    return rows.order_by("pk")


def bank_account_balance(bank_account: BankAccount, as_of: date | None = None) -> Decimal:
    """Dedicated bank GL balance, including opening entries, payments and reversals."""
    return sum((line.amount if line.side == "debit" else -line.amount
                for line in bank_ledger_lines(bank_account, as_of)), Decimal("0.00"))


def reconciliation_review(reconciliation):
    """Compare immutable completion evidence with current books, without changing history."""
    from apps.accounting.services.banking import reconciliation_state

    reconciliation = BankReconciliation.objects.get(pk=reconciliation.pk)
    try:
        state = reconciliation_state(reconciliation)
        errors = list(state["errors"])
    except ValidationError as exc:
        state, errors = {}, list(exc.messages)
    if reconciliation.status == "completed":
        if not reconciliation.completion_snapshot:
            errors.append("Legacy completion has no GL verification snapshot; create an audited replacement.")
        elif state != reconciliation.completion_snapshot:
            errors.append("Books or reconciliation evidence changed since completion; operator review is required.")
    return {"review_required": bool(errors), "review_reasons": errors, "current": state}
