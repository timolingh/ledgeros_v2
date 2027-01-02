from __future__ import annotations

from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounting.models import Account, AccountingPeriod, Entity, JournalEntry
from apps.accounting.services.entities import get_default_entity
from apps.accounting.services.audit import audit_success, snapshot

UNDEPOSITED_FUNDS_ACCOUNT_CODE = "1010"
UNDEPOSITED_FUNDS_ACCOUNT_NAME = "Undeposited Funds"
CASH_ACCOUNT_CODE = "1000"
CASH_ACCOUNT_NAME = "Cash"


def validate_account_history(account, *, type, normal_balance):
    if account is None or not account.pk:
        return
    current = Account.objects.get(pk=account.pk)
    if (current.type, current.normal_balance) != (type, normal_balance) and current.lines.filter(
        journal_entry__status__in=JournalEntry.ledger_affecting_statuses()
    ).exists():
        raise ValidationError("Account type and normal balance cannot change after posting history exists.")


def validate_period_history(period, *, start_date, end_date, name):
    if period is None or not period.pk:
        return
    current = AccountingPeriod.objects.get(pk=period.pk)
    if current.status == AccountingPeriod.Status.LOCKED and (
        current.start_date, current.end_date, current.name
    ) != (start_date, end_date, name):
        raise ValidationError("Locked accounting periods cannot be edited.")
    if (current.start_date, current.end_date) != (start_date, end_date) and current.journal_entries.filter(
        status__in=JournalEntry.ledger_affecting_statuses()
    ).exclude(date__range=(start_date, end_date)).exists():
        raise ValidationError("Period dates must retain all assigned posted and reversed journals.")


@transaction.atomic
def save_account(*, account: Account | None = None, entity: Entity | None = None, account_code: str, name: str, type: str, normal_balance: str, is_active: bool = True, cash_role: str | None = None, user=None, source: str = "manual") -> Account:
    entity = entity or get_default_entity()
    fields = ("account_code", "name", "type", "normal_balance", "is_active", "cash_role")
    if account is not None and account.pk:
        current = Account.objects.select_for_update().get(pk=account.pk)
        validate_account_history(current, type=type, normal_balance=normal_balance)
        cash_role = current.cash_role if cash_role is None else cash_role
        validate_cash_role_history(current, cash_role=cash_role)
        account.entity_id = current.entity_id
    elif cash_role is None:
        cash_role = reserved_cash_role(account_code, name, type, normal_balance)
    before = snapshot(account, fields)
    if account is None:
        account = Account(entity=entity, account_code=account_code, name=name, type=type, normal_balance=normal_balance, is_active=is_active)
    else:
        account.account_code = account_code
        account.name = name
        account.type = type
        account.normal_balance = normal_balance
        account.is_active = is_active
        if not account.entity_id:
            account.entity = entity
    account.cash_role = cash_role
    account.full_clean()
    account.save()
    audit_success(action="account_created" if before is None else "account_updated", record=account, user=user, source=source,
                  metadata={"before": before, "after": snapshot(account, fields)})
    return account


def reserved_cash_role(code, name, account_type, normal_balance):
    if account_type == 'asset' and normal_balance == 'debit':
        if (code, name) == (CASH_ACCOUNT_CODE, CASH_ACCOUNT_NAME):
            return 'cash'
        if (code, name) == (UNDEPOSITED_FUNDS_ACCOUNT_CODE, UNDEPOSITED_FUNDS_ACCOUNT_NAME):
            return 'undeposited'
    return 'none' if account_type in {'revenue', 'expense', 'equity'} else 'unclassified'


def validate_cash_role_history(account, *, cash_role):
    if account is None or not account.pk:
        return
    current = Account.objects.get(pk=account.pk)
    if (current.cash_role != 'unclassified' and current.cash_role != cash_role
            and current.lines.filter(journal_entry__status__in=JournalEntry.ledger_affecting_statuses()).exists()):
        raise ValidationError({'cash_role': 'A classified account with posted history cannot change cash-recognition role.'})


@transaction.atomic
def get_or_create_undeposited_funds_account(*, entity: Entity | None = None) -> Account:
    """Return the reserved clearing account used while funds are not yet deposited."""
    entity = entity or get_default_entity()
    account = Account.objects.filter(entity=entity, account_code=UNDEPOSITED_FUNDS_ACCOUNT_CODE).first()
    if account is not None:
        expected_type = Account.AccountType.ASSET
        expected_balance = Account.NormalBalance.DEBIT
        if account.name != UNDEPOSITED_FUNDS_ACCOUNT_NAME or account.type != expected_type or account.normal_balance != expected_balance:
            raise ValidationError(
                {
                    "account_code": (
                        f"Account {UNDEPOSITED_FUNDS_ACCOUNT_CODE} is reserved for {UNDEPOSITED_FUNDS_ACCOUNT_NAME} "
                        "and has conflicting settings."
                    )
                }
            )
        return account

    return save_account(
        entity=entity,
        account_code=UNDEPOSITED_FUNDS_ACCOUNT_CODE,
        name=UNDEPOSITED_FUNDS_ACCOUNT_NAME,
        type=Account.AccountType.ASSET,
        normal_balance=Account.NormalBalance.DEBIT,
    )


@transaction.atomic
def get_or_create_cash_account(*, entity: Entity | None = None) -> Account:
    """Return the default cash account used to fund payments."""
    entity = entity or get_default_entity()
    account = Account.objects.filter(entity=entity, account_code=CASH_ACCOUNT_CODE).first()
    if account is not None:
        expected_type = Account.AccountType.ASSET
        expected_balance = Account.NormalBalance.DEBIT
        if account.name != CASH_ACCOUNT_NAME or account.type != expected_type or account.normal_balance != expected_balance:
            raise ValidationError(
                {
                    "account_code": (
                        f"Account {CASH_ACCOUNT_CODE} is reserved for {CASH_ACCOUNT_NAME} and has conflicting settings."
                    )
                }
            )
        return account

    return save_account(
        entity=entity,
        account_code=CASH_ACCOUNT_CODE,
        name=CASH_ACCOUNT_NAME,
        type=Account.AccountType.ASSET,
        normal_balance=Account.NormalBalance.DEBIT,
    )


def _assert_period_dates_are_valid(*, period: AccountingPeriod | None, entity: Entity, start_date: date, end_date: date) -> None:
    query = AccountingPeriod.objects.filter(entity=entity, start_date__lte=end_date, end_date__gte=start_date)
    if period is not None and period.pk is not None:
        query = query.exclude(pk=period.pk)
    if query.exists():
        raise ValidationError("Accounting periods may not overlap for the default entity.")


@transaction.atomic
def save_accounting_period(*, period: AccountingPeriod | None = None, start_date: date, end_date: date, name: str = "", entity: Entity | None = None, user=None, source: str = "manual") -> AccountingPeriod:
    entity = entity or get_default_entity()
    fields = ("name", "start_date", "end_date", "status")
    if period is not None and period.pk:
        current = AccountingPeriod.objects.select_for_update().get(pk=period.pk)
        validate_period_history(current, start_date=start_date, end_date=end_date, name=name)
        entity = current.entity
        for field in ("entity_id", "status", "closed_at", "locked_at"):
            setattr(period, field, getattr(current, field))
    before = snapshot(period, fields)
    _assert_period_dates_are_valid(period=period, entity=entity, start_date=start_date, end_date=end_date)
    if period is None:
        period = AccountingPeriod(entity=entity, start_date=start_date, end_date=end_date, name=name)
    else:
        period.start_date = start_date
        period.end_date = end_date
        period.name = name
        if not period.entity_id:
            period.entity = entity
    period.full_clean()
    period.save()
    audit_success(action="period_created" if before is None else "period_updated", record=period, user=user, source=source,
                  metadata={"before": before, "after": snapshot(period, fields), "status": period.status})
    return period
