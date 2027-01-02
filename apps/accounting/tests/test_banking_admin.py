from __future__ import annotations

import pytest
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.urls import reverse

from apps.accounting.models import Account, AuditLog, BankAccount, Entity


@pytest.fixture
def ledger_account(db):
    return Account.objects.create(
        entity=Entity.get_default(),
        account_code="1000",
        name="Cash",
        type=Account.AccountType.ASSET,
        normal_balance=Account.NormalBalance.DEBIT,
    )


def bank_data(ledger_account, **overrides):
    return {
        "name": "Operating Checking",
        "account_number": "1111",
        "bank_name": "First Bank",
        "ledger_account": str(ledger_account.pk),
        "status": BankAccount.Status.ACTIVE,
        **overrides,
    }


@pytest.mark.django_db
def test_admin_add_bank_account(admin_client, admin_user, ledger_account):
    response = admin_client.post(
        reverse("admin:accounting_bankaccount_add"),
        bank_data(ledger_account, _continue="1"),
        HTTP_HOST="localhost",
    )

    assert response.status_code == 302
    bank_account = BankAccount.objects.get()
    assert response.url == reverse("admin:accounting_bankaccount_change", args=[bank_account.pk])
    assert bank_account.entity_id == ledger_account.entity_id
    assert bank_account.ledger_account == ledger_account
    audit = AuditLog.objects.get(action="bank_account_created")
    assert AuditLog.objects.count() == 2
    classification = AuditLog.objects.get(action='account_updated')
    assert classification.record_id == str(ledger_account.pk)
    assert classification.user == admin_user and classification.source == 'admin'
    assert classification.metadata['before']['cash_role'] == 'unclassified'
    assert classification.metadata['after']['cash_role'] == 'bank'
    assert audit.record_type == "BankAccount"
    assert audit.record_id == str(bank_account.pk)
    assert audit.user == admin_user
    assert audit.source == "admin"
    assert audit.metadata["before"] is None
    assert audit.metadata["after"]["name"] == bank_account.name
    log = LogEntry.objects.get()
    assert log.action_flag == ADDITION
    assert log.object_id == str(bank_account.pk)
    assert log.content_type.model_class() is BankAccount


@pytest.mark.django_db
@pytest.mark.parametrize("other_entity", [False, True])
def test_admin_edit_preserves_entity_and_audits_original_values(
    admin_client, admin_user, ledger_account, other_entity
):
    if other_entity:
        ledger_account.entity = Entity.objects.create(name="Other", slug="other")
        ledger_account.save()
    bank_account = BankAccount.objects.create(
        entity=ledger_account.entity,
        name="Original Name",
        account_number="1111",
        bank_name="First Bank",
        ledger_account=ledger_account,
    )

    response = admin_client.post(
        reverse("admin:accounting_bankaccount_change", args=[bank_account.pk]),
        bank_data(ledger_account, entity=str(Entity.get_default().pk)),
        HTTP_HOST="localhost",
    )

    assert response.status_code == 302
    bank_account.refresh_from_db()
    assert BankAccount.objects.count() == 1
    assert bank_account.entity_id == ledger_account.entity_id
    assert bank_account.name == "Operating Checking"
    audit = AuditLog.objects.get(action="bank_account_updated")
    assert AuditLog.objects.count() == 2
    classification = AuditLog.objects.get(action='account_updated')
    assert classification.record_id == str(ledger_account.pk)
    assert classification.user == admin_user and classification.source == 'admin'
    assert classification.metadata['before']['cash_role'] == 'unclassified'
    assert classification.metadata['after']['cash_role'] == 'bank'
    assert audit.record_id == str(bank_account.pk)
    assert audit.user == admin_user
    assert audit.source == "admin"
    assert audit.metadata["before"]["name"] == "Original Name"
    assert audit.metadata["after"]["name"] == "Operating Checking"
    log = LogEntry.objects.get()
    assert log.action_flag == CHANGE
    assert log.object_id == str(bank_account.pk)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("invalid_kind", "error"),
    [
        ("other_entity", "Ledger account must belong to the same entity."),
        ("inactive", "Ledger account must be active."),
        ("non_asset", "Bank accounts must link to an asset account."),
        ("credit_normal", "Bank accounts must link to a debit-normal account."),
        ("non_funding", "Bank accounts require a cash, bank or undeposited cash-recognition role."),
    ],
)
def test_admin_add_rejects_invalid_ledger_account(admin_client, ledger_account, invalid_kind, error):
    if invalid_kind == "other_entity":
        ledger_account.entity = Entity.objects.create(name="Other", slug="other")
    elif invalid_kind == "inactive":
        ledger_account.is_active = False
    elif invalid_kind == "non_asset":
        ledger_account.type = Account.AccountType.EXPENSE
    elif invalid_kind == 'credit_normal':
        ledger_account.normal_balance = Account.NormalBalance.CREDIT
    else:
        ledger_account.cash_role = 'none'
    ledger_account.save()

    response = admin_client.post(
        reverse("admin:accounting_bankaccount_add"),
        bank_data(ledger_account),
        HTTP_HOST="localhost",
    )

    assert response.status_code == 200
    assert response.context["adminform"].form.errors["ledger_account"] == [error]
    assert not BankAccount.objects.exists()
    audit = AuditLog.objects.get()
    assert audit.action == "accounting_write_rejected"
    assert audit.metadata["reason"] == "validation_failed"
    assert not LogEntry.objects.exists()
