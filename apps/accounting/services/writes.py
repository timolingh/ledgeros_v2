from __future__ import annotations

from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounting.models import Account, AccountingPeriod, Entity
from apps.accounting.services.entities import get_default_entity
from apps.accounting.services.audit import audit_success, snapshot

UNDEPOSITED_FUNDS_ACCOUNT_CODE = "1010"
UNDEPOSITED_FUNDS_ACCOUNT_NAME = "Undeposited Funds"
CASH_ACCOUNT_CODE = "1000"
CASH_ACCOUNT_NAME = "Cash"


@transaction.atomic
def save_account(*, account: Account | None = None, entity: Entity | None = None, account_code: str, name: str, type: str, normal_balance: str, is_active: bool = True, user=None, source: str = "manual") -> Account:
    entity = entity or get_default_entity()
    fields = ("account_code", "name", "type", "normal_balance", "is_active")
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
    account.full_clean()
    account.save()
    audit_success(action="account_created" if before is None else "account_updated", record=account, user=user, source=source,
                  metadata={"before": before, "after": snapshot(account, fields)})
    return account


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
