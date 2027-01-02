from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounting.models import (
    Account,
    BankAccount,
    BankReconciliation,
    BankReconciliationMatch,
    BankStatementLine,
    BankTransaction,
    JournalEntry,
    JournalLine,
)
from apps.accounting.selectors.banking import bank_ledger_lines, bank_mapping_errors, reconciliation_review
from apps.accounting.services.audit import audit_success
from apps.accounting.services.entities import get_default_entity
from apps.accounting.services.posting import JournalLineInput, create_and_post_journal_entry

MONEY_QUANT = Decimal("0.01")


def money(value: Decimal | str) -> Decimal:
    try:
        value = Decimal(str(value))
        if not value.is_finite() or abs(value) > Decimal("999999999999.99") or value != value.quantize(MONEY_QUANT):
            raise InvalidOperation
        return value.quantize(MONEY_QUANT)
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError("Bank amounts must be finite whole-cent values within the supported range.") from None


def _locked_bank(bank_account, *, require_active=False):
    bank = BankAccount.objects.select_for_update().get(pk=bank_account.pk)
    errors = bank_mapping_errors(bank)
    if errors:
        raise ValidationError(errors)
    if require_active and bank.status != BankAccount.Status.ACTIVE:
        raise ValidationError("Bank account must be active for new postings.")
    return bank


def _locked_reconciliation(reconciliation):
    bank_id = BankReconciliation.objects.values_list("bank_account_id", flat=True).get(pk=reconciliation.pk)
    bank = _locked_bank(BankAccount(pk=bank_id))
    recon = BankReconciliation.objects.select_for_update().get(pk=reconciliation.pk)
    if recon.status != BankReconciliation.Status.OPEN:
        raise ValidationError("Only open bank reconciliations can be changed.")
    # Journal posting takes this account lock before making lines ledger-affecting.
    Account.objects.select_for_update().get(pk=bank.ledger_account_id)
    return recon


def _line_ids(values):
    ids = list(values or [])
    if any(type(pk) is not int or pk <= 0 for pk in ids) or len(ids) != len(set(ids)):
        raise ValidationError("Journal line IDs must be distinct positive integers.")
    return sorted(ids)


def _ancestor_ids(reconciliation):
    ids = []
    parent = reconciliation.replaces_id
    while parent:
        ids.append(parent)
        parent = BankReconciliation.objects.values_list("replaces_id", flat=True).get(pk=parent)
    return ids


def _validate_bank_transaction(bank_transaction):
    if bank_transaction.journal_line_id is None:
        raise ValidationError("Unlinked historical bank transaction requires operator review.")
    line = bank_transaction.journal_line
    if (line.journal_entry.status not in JournalEntry.ledger_affecting_statuses()
            or line.journal_entry_id != bank_transaction.journal_entry_id
            or line.account_id != bank_transaction.bank_account.ledger_account_id
            or line.journal_entry.entity_id != bank_transaction.entity_id
            or bank_transaction.bank_account.entity_id != bank_transaction.entity_id
            or line.journal_entry.date != bank_transaction.transaction_date
            or (line.amount if line.side == "debit" else -line.amount) != bank_transaction.signed_amount):
        raise ValidationError("Bank transaction must exactly represent its posted bank GL line.")


@transaction.atomic
def save_bank_account(
    *,
    bank_account: BankAccount | None = None,
    entity=None,
    name: str,
    account_number: str,
    bank_name: str,
    ledger_account: Account,
    status: str = BankAccount.Status.ACTIVE,
    user=None,
    source: str = "manual",
) -> BankAccount:
    entity = entity or get_default_entity()
    if bank_account is not None:
        bank_account = BankAccount.objects.select_for_update().get(pk=bank_account.pk)
    account_ids = {ledger_account.pk}
    if bank_account is not None:
        account_ids.add(bank_account.ledger_account_id)
    list(Account.objects.select_for_update().filter(pk__in=account_ids).order_by("pk"))
    ledger_account = Account.objects.get(pk=ledger_account.pk)
    if bank_account is not None and (bank_account.ledger_account_id != ledger_account.pk or bank_account.mapping_review_required):
        if (bank_account.transactions.exists() or bank_account.reconciliations.exists() or bank_account.statement_lines.exists()
                or JournalLine.objects.filter(account_id=bank_account.ledger_account_id,
                    journal_entry__status__in=JournalEntry.ledger_affecting_statuses()).exists()):
            raise ValidationError("Existing bank/GL history cannot be reassigned or automatically divided; operator review is required.")
        bank_account.mapping_review_required = False
    if bank_account is None:
        bank_account = BankAccount(
            entity=entity,
            name=name,
            account_number=account_number,
            bank_name=bank_name,
            ledger_account=ledger_account,
            status=status,
        )
        audit_action = "bank_account_created"
        before = None
    else:
        before = {
            "name": bank_account.name,
            "account_number": bank_account.account_number,
            "bank_name": bank_account.bank_name,
            "ledger_account": bank_account.ledger_account_id,
            "status": bank_account.status,
        }
        bank_account.name = name
        bank_account.account_number = account_number
        bank_account.bank_name = bank_name
        bank_account.ledger_account = ledger_account
        bank_account.status = status
        if not bank_account.entity_id:
            bank_account.entity = entity
        audit_action = "bank_account_updated"

    bank_account.full_clean()
    if ledger_account.cash_role == 'unclassified':
        from apps.accounting.services.writes import save_account
        save_account(account=ledger_account, entity=entity, account_code=ledger_account.account_code,
                     name=ledger_account.name, type=ledger_account.type, normal_balance=ledger_account.normal_balance,
                     is_active=ledger_account.is_active, cash_role='bank', user=user, source=source)
    bank_account.save()
    audit_success(
        action=audit_action,
        record=bank_account,
        user=user,
        source=source,
        metadata={
            "before": before,
            "after": {
                "name": bank_account.name,
                "account_number": bank_account.account_number,
                "bank_name": bank_account.bank_name,
                "ledger_account": bank_account.ledger_account_id,
                "status": bank_account.status,
            },
        },
    )
    return bank_account


@transaction.atomic
def record_bank_transaction(
    *,
    bank_account: BankAccount,
    transaction_date: date,
    amount: Decimal,
    transaction_type: str,
    offset_account: Account,
    memo: str = "",
    source_type: str = "manual",
    source_id: int | None = None,
    user=None,
    source: str = "manual",
) -> BankTransaction:
    bank_account = _locked_bank(bank_account, require_active=True)
    offset_account = Account.objects.get(pk=offset_account.pk)
    if offset_account.entity_id != bank_account.entity_id or offset_account.pk == bank_account.ledger_account_id:
        raise ValidationError("Offset must be a different account in the bank entity.")
    if transaction_type not in BankTransaction.Type.values:
        raise ValidationError(f"Unsupported bank transaction type: {transaction_type}")
    amount = money(amount)
    if amount <= Decimal("0.00"):
        raise ValidationError({"amount": "Bank transaction amount must be positive."})

    line_amount = str(amount)
    if transaction_type == BankTransaction.Type.DEPOSIT:
        lines = [
            JournalLineInput(account_code=bank_account.ledger_account.account_code, side="debit", amount=line_amount, description=memo),
            JournalLineInput(account_code=offset_account.account_code, side="credit", amount=line_amount, description=memo),
        ]
    else:
        lines = [
            JournalLineInput(account_code=offset_account.account_code, side="debit", amount=line_amount, description=memo),
            JournalLineInput(account_code=bank_account.ledger_account.account_code, side="credit", amount=line_amount, description=memo),
        ]

    entry = create_and_post_journal_entry(
        entry_date=transaction_date,
        description=memo or f"{transaction_type.title()} for {bank_account.name}",
        lines=lines,
        created_by=user,
        source=source,
    )
    bank_transaction = BankTransaction(
        entity=bank_account.entity,
        bank_account=bank_account,
        journal_entry=entry,
        journal_line=entry.lines.get(account_id=bank_account.ledger_account_id),
        transaction_date=transaction_date,
        amount=amount,
        transaction_type=transaction_type,
        source_type=source_type,
        source_id=source_id,
        memo=memo,
    )
    bank_transaction.full_clean()
    bank_transaction.save()
    audit_success(
        action="bank_transaction_recorded",
        record=bank_transaction,
        user=user,
        source=source,
        metadata={
            "journal_entry_id": entry.id,
            "transaction_type": transaction_type,
            "amount": str(amount),
        },
    )
    return bank_transaction


@transaction.atomic
def create_bank_statement_line(
    *,
    bank_account: BankAccount,
    statement_date: date,
    amount: Decimal,
    description: str = "",
    statement_reference: str = "",
    user=None,
    source: str = "manual",
) -> BankStatementLine:
    bank_account = _locked_bank(bank_account)
    statement_line = BankStatementLine(
        entity=bank_account.entity,
        bank_account=bank_account,
        statement_date=statement_date,
        amount=money(amount),
        description=description,
        statement_reference=statement_reference,
    )
    statement_line.full_clean()
    statement_line.save()
    audit_success(
        action="bank_statement_line_created",
        record=statement_line,
        user=user,
        source=source,
        metadata={"amount": str(statement_line.amount), "statement_reference": statement_reference},
    )
    return statement_line


@transaction.atomic
def create_bank_reconciliation(
    *,
    bank_account: BankAccount,
    start_date: date,
    end_date: date,
    statement_ending_balance: Decimal,
    statement_opening_balance: Decimal = Decimal("0.00"),
    opening_cleared_line_ids=None,
    user=None,
    source: str = "manual",
) -> BankReconciliation:
    bank_account = _locked_bank(bank_account)
    if BankReconciliation.objects.filter(bank_account=bank_account, start_date__lte=end_date, end_date__gte=start_date).exists():
        raise ValidationError("Overlapping bank reconciliations require the audited replacement workflow.")
    reconciliation = BankReconciliation(
        entity=bank_account.entity,
        bank_account=bank_account,
        start_date=start_date,
        end_date=end_date,
        status=BankReconciliation.Status.OPEN,
        statement_ending_balance=money(statement_ending_balance),
        statement_opening_balance=money(statement_opening_balance),
        opening_cleared_line_ids=_line_ids(opening_cleared_line_ids),
        cleared_balance=Decimal("0.00"),
    )
    reconciliation.full_clean()
    reconciliation.save()
    audit_success(
        action="bank_reconciliation_created",
        record=reconciliation,
        user=user,
        source=source,
        metadata={"statement_ending_balance": str(reconciliation.statement_ending_balance)},
    )
    return reconciliation


def reconciliation_cleared_balance(reconciliation: BankReconciliation) -> Decimal:
    """Calculate cleared balance from matched bank transactions within a reconciliation."""
    matched_transactions = reconciliation.matches.select_related("bank_transaction")
    cleared = Decimal("0.00")
    for match in matched_transactions:
        cleared += match.bank_transaction.signed_amount
    return money(cleared)


@transaction.atomic
def match_bank_statement_line(
    *,
    reconciliation: BankReconciliation,
    statement_line: BankStatementLine,
    bank_transaction: BankTransaction,
    matched_amount: Decimal | None = None,
    user=None,
    source: str = "manual",
) -> BankReconciliationMatch:
    reconciliation = _locked_reconciliation(reconciliation)
    statement_line = BankStatementLine.objects.get(pk=statement_line.pk)
    bank_transaction = BankTransaction.objects.select_related("journal_line__journal_entry", "bank_account").get(pk=bank_transaction.pk)
    _validate_bank_transaction(bank_transaction)
    ancestors = _ancestor_ids(reconciliation)
    if (BankReconciliationMatch.objects.filter(statement_line=statement_line, is_current=True).exclude(reconciliation_id__in=ancestors).exists()
            or BankReconciliationMatch.objects.filter(bank_transaction=bank_transaction, is_current=True).exclude(reconciliation_id__in=ancestors).exists()):
        raise ValidationError("Statement line or bank transaction is already matched.")

    match = BankReconciliationMatch(
        reconciliation=reconciliation,
        statement_line=statement_line,
        bank_transaction=bank_transaction,
        matched_amount=money(abs(statement_line.amount) if matched_amount is None else matched_amount),
        is_current=not bool(reconciliation.replaces_id),
    )
    match.full_clean()
    match.save()
    audit_success(
        action="bank_reconciliation_match_created",
        record=match,
        user=user,
        source=source,
        metadata={
            "reconciliation_id": reconciliation.id,
            "statement_line_id": statement_line.id,
            "bank_transaction_id": bank_transaction.id,
            "matched_amount": str(match.matched_amount),
        },
    )
    return match


@transaction.atomic
def link_bank_journal_line(*, bank_account: BankAccount, journal_line: JournalLine, user=None, source="manual"):
    """Make an existing GL posting matchable without creating another journal."""
    bank = _locked_bank(bank_account)
    Account.objects.select_for_update().get(pk=bank.ledger_account_id)
    line = JournalLine.objects.select_related("journal_entry").get(pk=journal_line.pk)
    if (line.account_id != bank.ledger_account_id or line.journal_entry.entity_id != bank.entity_id
            or line.journal_entry.status not in JournalEntry.ledger_affecting_statuses()):
        raise ValidationError("Select a posted line from this bank's dedicated GL account.")
    existing = BankTransaction.objects.filter(journal_line=line).first()
    if existing:
        _validate_bank_transaction(existing)
        if existing.bank_account_id != bank.pk:
            raise ValidationError("GL line is already attributed to a different bank.")
        return existing
    if BankTransaction.objects.filter(bank_account=bank, journal_entry=line.journal_entry, journal_line__isnull=True).exists():
        raise ValidationError("Ambiguous historical bank transaction requires review before linking.")
    record = BankTransaction.objects.create(
        entity_id=bank.entity_id, bank_account=bank, journal_entry=line.journal_entry, journal_line=line,
        transaction_date=line.journal_entry.date, amount=line.amount,
        transaction_type="deposit" if line.side == "debit" else "withdrawal",
        source_type="existing_gl_line", source_id=line.pk, memo=line.description,
    )
    audit_success(action="bank_journal_line_linked", record=record, user=user, source=source,
                  metadata={"journal_line_id": line.pk, "journal_entry_id": line.journal_entry_id})
    return record


def reconciliation_state(reconciliation):
    """Current GL proof. Completed records store this exact, non-mutating evidence."""
    recon = BankReconciliation.objects.select_related("bank_account").get(pk=reconciliation.pk)
    lines = list(bank_ledger_lines(recon.bank_account, recon.end_date))
    line_map = {line.pk: line for line in lines}
    signed = lambda line: line.amount if line.side == "debit" else -line.amount
    errors = []
    previous = BankReconciliation.objects.filter(bank_account_id=recon.bank_account_id, status="completed", end_date__lt=recon.start_date).exclude(
        replacement__status="completed").order_by("-end_date", "-pk").first()
    cleared = set()
    if previous:
        if reconciliation_review(previous)["review_required"]:
            errors.append("Prior reconciliation requires review before carrying its cleared items forward.")
        cleared = set(previous.completion_snapshot.get("cleared_line_ids", []))
        if recon.statement_opening_balance != previous.statement_ending_balance:
            errors.append("Statement opening balance must equal the prior completed statement ending balance.")
        if recon.opening_cleared_line_ids:
            errors.append("Opening GL evidence is only supplied for the initial reconciliation.")
    else:
        cleared = set(recon.opening_cleared_line_ids)
        if any(pk not in line_map or line_map[pk].journal_entry.date >= recon.start_date for pk in cleared):
            errors.append("Opening cleared evidence must identify bank GL lines dated before this statement.")
        elif sum((signed(line_map[pk]) for pk in cleared), Decimal("0.00")) != recon.statement_opening_balance:
            errors.append("Initial statement opening balance must equal the explicitly verified opening GL lines.")
    if not cleared.issubset(line_map):
        errors.append("Previously cleared GL lines are missing from current books.")
    if recon.statement_opening_balance is None:
        errors.append("Statement opening balance requires verification.")
    statements = list(BankStatementLine.objects.filter(bank_account_id=recon.bank_account_id,
        statement_date__range=(recon.start_date, recon.end_date)).order_by("pk"))
    statement_ids = {row.pk for row in statements}
    matches = list(recon.matches.select_related("statement_line", "bank_transaction__journal_line__journal_entry", "bank_transaction__bank_account").order_by("pk"))
    if {match.statement_line_id for match in matches} != statement_ids:
        errors.append("All statement lines in the reconciliation period must be matched before completion.")
    match_rows = []
    for match in matches:
        try:
            match.clean()
            _validate_bank_transaction(match.bank_transaction)
        except ValidationError as exc:
            errors.extend(exc.messages)
        pk = match.bank_transaction.journal_line_id
        if pk in cleared:
            errors.append("A previously cleared GL line cannot be matched again.")
        if pk not in line_map:
            errors.append("Matched journal line is not in the bank books through the statement end date.")
        cleared.add(pk)
        match_rows.append({"statement_line_id": match.statement_line_id, "journal_line_id": pk,
                           "bank_transaction_id": match.bank_transaction_id, "amount": str(match.matched_amount)})
    if BankTransaction.objects.filter(bank_account_id=recon.bank_account_id, transaction_date__lte=recon.end_date, journal_line__isnull=True).exists():
        errors.append("Unlinked historical bank transactions require operator review.")
    activity = sum((row.amount for row in statements), Decimal("0.00"))
    if recon.statement_opening_balance is not None and recon.statement_opening_balance + activity != recon.statement_ending_balance:
        errors.append("Statement opening balance plus statement activity must equal the ending balance.")
    outstanding = [line for line in lines if line.pk not in cleared]
    book = sum((signed(line) for line in lines), Decimal("0.00"))
    outstanding_balance = sum((signed(line) for line in outstanding), Decimal("0.00"))
    if recon.statement_ending_balance + outstanding_balance != book:
        errors.append("Statement ending balance adjusted for outstanding items must equal the GL book balance.")
    def line_row(line):
        return {"journal_line_id": line.pk, "journal_entry_id": line.journal_entry_id,
                "date": str(line.journal_entry.date), "amount": str(signed(line)),
                "reversal_of_id": line.journal_entry.reversal_of_id}
    return {
        "bank_account_id": recon.bank_account_id, "ledger_account_id": recon.bank_account.ledger_account_id,
        "start_date": str(recon.start_date), "end_date": str(recon.end_date),
        "previous_reconciliation_id": previous.pk if previous else None,
        "statement_opening_balance": str(recon.statement_opening_balance),
        "statement_ending_balance": str(recon.statement_ending_balance), "statement_activity": str(activity),
        "book_balance": str(book), "outstanding_balance": str(outstanding_balance),
        "cleared_line_ids": sorted(pk for pk in cleared if pk is not None),
        "book_lines": [line_row(line) for line in lines], "outstanding_items": [line_row(line) for line in outstanding],
        "statement_lines": [{"id": row.pk, "date": str(row.statement_date), "amount": str(row.amount)} for row in statements],
        "matches": match_rows, "errors": errors,
    }


@transaction.atomic
def complete_bank_reconciliation(*, reconciliation: BankReconciliation, outstanding_line_ids=None, user=None, source="manual"):
    recon = _locked_reconciliation(reconciliation)
    state = reconciliation_state(recon)
    if state["errors"]:
        raise ValidationError(state["errors"])
    expected = sorted(row["journal_line_id"] for row in state["outstanding_items"])
    if _line_ids(outstanding_line_ids) != expected:
        raise ValidationError("Explicitly confirm the complete list of outstanding bank GL line IDs.")
    ancestors = _ancestor_ids(recon)
    if recon.replaces_id:
        if BankReconciliation.objects.filter(pk=recon.replaces_id, status="completed").count() != 1:
            raise ValidationError("Only completed reconciliations can be replaced.")
        BankReconciliationMatch.objects.filter(reconciliation_id__in=ancestors).update(is_current=False)
        # Check conflicts before activating replacement matches; history remains untouched on failure.
        for match in recon.matches.all():
            match.is_current = True
            match.full_clean()
            match.save(update_fields=["is_current"])
    recon.cleared_balance = reconciliation_cleared_balance(recon)
    recon.completion_snapshot = state
    recon.completed_at = timezone.now()
    recon.status = BankReconciliation.Status.COMPLETED
    recon.save(update_fields=["cleared_balance", "completion_snapshot", "completed_at", "status", "updated_at"])
    audit_success(action="bank_reconciliation_completed", record=recon, user=user, source=source,
                  metadata={"book_balance": state["book_balance"], "outstanding_balance": state["outstanding_balance"],
                            "statement_ending_balance": str(recon.statement_ending_balance), "replaces_id": recon.replaces_id})
    return recon


@transaction.atomic
def replace_bank_reconciliation(*, reconciliation: BankReconciliation, reason: str,
                                statement_opening_balance=None, statement_ending_balance=None,
                                opening_cleared_line_ids=None, user=None, source="manual"):
    bank_id = BankReconciliation.objects.values_list("bank_account_id", flat=True).get(pk=reconciliation.pk)
    _locked_bank(BankAccount(pk=bank_id))
    original = BankReconciliation.objects.select_for_update().get(pk=reconciliation.pk)
    if original.status != "completed" or not reason.strip():
        raise ValidationError("Replacement requires a completed reconciliation and an operator reason.")
    if BankReconciliation.objects.filter(replaces=original).exists():
        raise ValidationError("This reconciliation already has a replacement; use that record.")
    opening = original.statement_opening_balance if statement_opening_balance is None else money(statement_opening_balance)
    if opening is None:
        raise ValidationError("Verify and supply the legacy statement opening balance.")
    replacement = BankReconciliation.objects.create(
        entity_id=original.entity_id, bank_account_id=original.bank_account_id,
        start_date=original.start_date, end_date=original.end_date,
        statement_opening_balance=opening,
        statement_ending_balance=original.statement_ending_balance if statement_ending_balance is None else money(statement_ending_balance),
        opening_cleared_line_ids=_line_ids(original.opening_cleared_line_ids if opening_cleared_line_ids is None else opening_cleared_line_ids),
        replaces=original, replacement_reason=reason.strip(),
    )
    audit_success(action="bank_reconciliation_replacement_created", record=replacement, user=user, source=source,
                  metadata={"original_reconciliation_id": original.pk, "reason": reason.strip()})
    return replacement
