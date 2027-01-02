from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounting.models import (
    ApiRequestRecord,
    Account,
    Bill,
    BillLine,
    BankAccount,
    BankTransaction,
    CreditMemo,
    Customer,
    Entity,
    Invoice,
    InvoiceLine,
    JournalEntry,
    JournalLine,
    Payment,
    SyncEventRecord,
    Vendor,
)
from apps.accounting.services.ar_ap import apply_payment_to_bill, apply_payment_to_invoice, issue_customer_credit, issue_vendor_credit, post_bill, post_invoice
from apps.accounting.services.audit import audit_success, audit_client, snapshot
from apps.accounting.services.banking import record_bank_transaction
from apps.accounting.services.entities import get_default_entity
from apps.accounting.services.posting import JournalLineInput, create_and_post_journal_entry
from apps.accounting.services.writes import get_or_create_cash_account


@dataclass(frozen=True)
class ApiClientConfig:
    client_id: str
    enabled: bool
    secret_env: str
    scopes: tuple[str, ...]
    allowed_event_types: tuple[str, ...]
    api_key_env: str | None = None


def _ensure_mapping(data: Any, *, error_message: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValidationError(error_message)
    return data


SCOPES = frozenset({'customers', 'vendors', 'invoices', 'bills', 'payments', 'banking', 'sync_events', 'credits'})
EVENT_TYPES = frozenset({'customer.upsert_requested', 'vendor.upsert_requested', 'invoice.post_requested',
                         'bill.post_requested', 'payment.post_requested', 'bank.deposit_requested',
                         'bank.withdrawal_requested', 'sync.event_received', 'credit.post_requested', 'refund.post_requested'})


class ClientRegistryLoader(yaml.SafeLoader):
    """Reject duplicate mapping keys instead of silently taking the last value."""


def _unique_mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str) or key in result:
            raise ValidationError('API client YAML has an invalid or duplicate mapping key.')
        result[key] = loader.construct_object(value_node)
    return result


ClientRegistryLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def load_api_client_configs(path: str | Path | None = None) -> dict[str, ApiClientConfig]:
    raw_path = path or os.getenv('LEDGEROS_API_CLIENTS_CONFIG', '')
    if not raw_path:
        return {}
    try:
        with Path(raw_path).expanduser().open(encoding='utf-8') as handle:
            data = yaml.load(handle, Loader=ClientRegistryLoader)
    except (OSError, UnicodeError, yaml.YAMLError, RecursionError) as exc:
        # Parser exceptions can contain credential-bearing YAML source lines.
        raise ValidationError('Cannot read API client registry: unreadable file or invalid YAML.') from None
    if not isinstance(data, dict) or set(data) != {'api_clients'}:
        raise ValidationError('API client YAML must contain only api_clients.')
    clients = data['api_clients']
    if not isinstance(clients, list) or not clients:
        raise ValidationError('API client YAML must contain a non-empty api_clients list.')
    configs = {}
    required = {'client_id', 'enabled', 'secret_env', 'scopes', 'allowed_event_types'}
    for index, item in enumerate(clients, 1):
        prefix = f'API client entry {index}'
        if not isinstance(item, dict) or not required <= item.keys() or item.keys() - required - {'api_key_env'}:
            raise ValidationError(f'{prefix}: missing required or unsupported keys; plaintext secrets are prohibited.')
        if type(item['enabled']) is not bool:
            raise ValidationError(f'{prefix}: enabled must be a boolean.')
        client_id = item['client_id']
        if not isinstance(client_id, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', client_id):
            raise ValidationError(f'{prefix}: client_id must be a nonempty identifier (maximum 64 characters).')
        if client_id in configs:
            raise ValidationError(f'{prefix}: duplicate client_id.')
        for key in ('secret_env', 'api_key_env'):
            if key in item and (not isinstance(item[key], str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', item[key])):
                raise ValidationError(f'{prefix}: {key} must name an environment variable.')
        for key, vocabulary in (('scopes', SCOPES), ('allowed_event_types', EVENT_TYPES)):
            values = item[key]
            if not isinstance(values, list) or not values or any(not isinstance(v, str) or v not in vocabulary for v in values):
                raise ValidationError(f'{prefix}: {key} must be a nonempty list of supported strings.')
            if len(set(values)) != len(values):
                raise ValidationError(f'{prefix}: duplicate {key}.')
        if not os.getenv(item['secret_env']):
            raise ValidationError(f'{prefix}: HMAC secret environment variable is missing.')
        # Legacy api_key_env is accepted for migration only; never enables authentication.
        configs[client_id] = ApiClientConfig(client_id=client_id, enabled=item['enabled'],
            secret_env=item['secret_env'], scopes=tuple(item['scopes']),
            allowed_event_types=tuple(item['allowed_event_types']), api_key_env=item.get('api_key_env'))
    return configs


def get_api_client_config(client_id: str) -> ApiClientConfig:
    try:
        return load_api_client_configs()[client_id]
    except KeyError as exc:
        raise ValidationError(f"Unknown API client: {client_id}") from exc


def canonicalize_payload(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def hash_payload(payload: Any) -> str:
    return hashlib.sha256(canonicalize_payload(payload).encode("utf-8")).hexdigest()


def json_safe_payload(payload: Any) -> Any:
    return json.loads(canonicalize_payload(payload))


def _next_document_number(*, entity: Entity, prefix: str, queryset, field_name: str) -> str:
    highest = 0
    for current in queryset.values_list(field_name, flat=True):
        if not current.startswith(prefix):
            continue
        suffix = current[len(prefix) :]
        if suffix.isdigit():
            highest = max(highest, int(suffix))
    return f"{prefix}{highest + 1:04d}"


def generate_invoice_number(*, entity: Entity) -> str:
    return _next_document_number(entity=entity, prefix="API-INV-", queryset=Invoice.objects.filter(entity=entity), field_name="invoice_number")


def generate_bill_number(*, entity: Entity) -> str:
    return _next_document_number(entity=entity, prefix="API-BILL-", queryset=Bill.objects.filter(entity=entity), field_name="bill_number")


def _find_customer(*, entity: Entity, customer_code: str) -> Customer:
    try:
        return Customer.objects.get(entity=entity, customer_code=customer_code)
    except Customer.DoesNotExist as exc:
        raise ValidationError({"customer_code": "Unknown customer."}) from exc


def _build_customer_payload(customer: Customer, *, client_id: str) -> dict[str, Any]:
    return {
        "client_id": client_id,
        "customer": {
            "id": customer.id,
            "customer_code": customer.customer_code,
            "name": customer.name,
            "status": customer.status,
            "default_ar_account_code": (
                customer.default_ar_account.account_code if customer.default_ar_account_id else ""
            ),
            "default_ar_account_name": (
                customer.default_ar_account.name if customer.default_ar_account_id else ""
            ),
        },
    }


def _find_vendor(*, entity: Entity, vendor_code: str) -> Vendor:
    try:
        return Vendor.objects.get(entity=entity, vendor_code=vendor_code)
    except Vendor.DoesNotExist as exc:
        raise ValidationError({"vendor_code": "Unknown vendor."}) from exc


def _build_vendor_payload(vendor: Vendor, *, client_id: str) -> dict[str, Any]:
    return {
        "client_id": client_id,
        "vendor": {
            "id": vendor.id,
            "vendor_code": vendor.vendor_code,
            "name": vendor.name,
            "status": vendor.status,
            "default_ap_account_code": (
                vendor.default_ap_account.account_code if vendor.default_ap_account_id else ""
            ),
            "default_ap_account_name": (
                vendor.default_ap_account.name if vendor.default_ap_account_id else ""
            ),
        },
    }


def _find_bank_account(*, entity: Entity, bank_account_id: int) -> BankAccount:
    try:
        bank_account = BankAccount.objects.select_related("ledger_account").get(entity=entity, pk=bank_account_id)
    except BankAccount.DoesNotExist as exc:
        raise ValidationError({"bank_account_id": "Unknown bank account."}) from exc
    if bank_account.status != BankAccount.Status.ACTIVE:
        raise ValidationError({"bank_account_id": "Bank account must be active."})
    return bank_account


def _find_active_account_by_code(*, entity: Entity, account_code: str, field_name: str) -> Account:
    try:
        account = Account.objects.get(entity=entity, account_code=account_code, is_active=True)
    except Account.DoesNotExist as exc:
        raise ValidationError({field_name: "Active account not found for code."}) from exc
    return account


def _build_bank_transaction_payload(bank_transaction: BankTransaction, *, client_id: str) -> dict[str, Any]:
    journal_entry = bank_transaction.journal_entry
    return {
        "client_id": client_id,
        "bank_transaction": {
            "id": bank_transaction.id,
            "bank_account": bank_transaction.bank_account_id,
            "bank_account_name": bank_transaction.bank_account.name,
            "transaction_date": str(bank_transaction.transaction_date),
            "amount": str(bank_transaction.amount),
            "transaction_type": bank_transaction.transaction_type,
            "source_type": bank_transaction.source_type,
            "source_id": bank_transaction.source_id,
            "memo": bank_transaction.memo,
            "journal_entry_id": journal_entry.id if journal_entry else None,
            "journal_entry_status": journal_entry.status if journal_entry else "",
            "created_at": bank_transaction.created_at.isoformat(),
        },
        "journal_entry": {
            "id": journal_entry.id if journal_entry else None,
            "status": journal_entry.status if journal_entry else "",
        },
    }


def _find_invoice_by_reference(*, entity: Entity, client_id: str, external_invoice_number: str) -> Invoice:
    try:
        return Invoice.objects.get(entity=entity, external_source_client_id=client_id, external_invoice_number=external_invoice_number)
    except Invoice.DoesNotExist as exc:
        raise ValidationError({"source_reference": "Unknown invoice reference."}) from exc


def _find_bill_by_reference(*, entity: Entity, client_id: str, external_bill_number: str) -> Bill:
    try:
        return Bill.objects.get(entity=entity, external_source_client_id=client_id, external_bill_number=external_bill_number)
    except Bill.DoesNotExist as exc:
        raise ValidationError({"source_reference": "Unknown bill reference."}) from exc


def _build_invoice_payload(invoice: Invoice, *, journal_entry: JournalEntry, client_id: str) -> dict[str, Any]:
    return {
        "client_id": client_id,
        "invoice": {
            "id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "external_invoice_number": invoice.external_invoice_number,
            "external_source_client_id": invoice.external_source_client_id,
            "status": invoice.status,
            "customer_code": invoice.customer.customer_code,
            "date": str(invoice.date),
            "due_date": str(invoice.due_date),
            "total_amount": str(invoice.total_amount),
        },
        "journal_entry": {
            "id": journal_entry.id,
            "status": journal_entry.status,
        },
    }


def _build_bill_payload(bill: Bill, *, journal_entry: JournalEntry, client_id: str) -> dict[str, Any]:
    return {
        "client_id": client_id,
        "bill": {
            "id": bill.id,
            "bill_number": bill.bill_number,
            "external_bill_number": bill.external_bill_number,
            "supplier_invoice_number": bill.supplier_invoice_number,
            "external_source_client_id": bill.external_source_client_id,
            "status": bill.status,
            "vendor_code": bill.vendor.vendor_code,
            "date": str(bill.date),
            "due_date": str(bill.due_date),
            "total_amount": str(bill.total_amount),
        },
        "journal_entry": {
            "id": journal_entry.id,
            "status": journal_entry.status,
        },
    }


def _build_payment_payload(*, payment: Payment, application, journal_entry: JournalEntry, client_id: str) -> dict[str, Any]:
    target = application.invoice or application.bill
    target_key = "invoice" if application.invoice else "bill"
    return {
        "client_id": client_id,
        "payment": {
            "id": payment.id,
            "source_type": payment.source_type,
            "source_id": payment.source_id,
            "amount": str(payment.amount),
            "payment_date": str(payment.payment_date),
            "is_credit_adjustment": payment.is_credit_adjustment,
        },
        "application": {
            "id": application.id,
            "applied_amount": str(application.applied_amount),
            target_key: {
                "id": target.id,
                "number": target.invoice_number if target_key == "invoice" else target.bill_number,
            },
        },
        "journal_entry": {
            "id": journal_entry.id,
            "status": journal_entry.status,
        },
    }


def _build_credit_payload(*, credit: CreditMemo, journal_entry: JournalEntry, client_id: str, event_label: str) -> dict[str, Any]:
    target = credit.customer or credit.vendor
    target_key = "customer" if credit.customer else "vendor"
    return {
        "client_id": client_id,
        "event_type": event_label,
        "credit_memo": {
            "id": credit.id,
            "type": credit.type,
            "amount": str(credit.amount),
            "memo_date": str(credit.memo_date),
            "reason": credit.reason,
            target_key: {
                "code": target.customer_code if credit.customer else target.vendor_code,
                "name": target.name,
            },
        },
        "journal_entry": {
            "id": journal_entry.id,
            "status": journal_entry.status,
        },
    }


def _build_sync_event_payload(sync_event: SyncEventRecord, *, client_id: str) -> dict[str, Any]:
    return {
        "client_id": client_id,
        "sync_event": {
            "id": sync_event.id,
            "source_system": sync_event.source_system,
            "domain_event_type": sync_event.domain_event_type,
            "external_id": sync_event.external_id,
            "source_object_type": sync_event.source_object_type,
            "source_object_id": sync_event.source_object_id,
            "occurred_at": sync_event.occurred_at.isoformat(),
            "status": sync_event.status,
        },
    }


def _resolve_sync_event_journal_lines(*, entity: Entity, accounting_entries: list[dict[str, Any]]) -> list[JournalLineInput]:
    resolved: list[JournalLineInput] = []
    for index, entry in enumerate(accounting_entries, start=1):
        if not isinstance(entry, dict):
            raise ValidationError({f"accounting_entries[{index}]": "Each accounting entry must be an object."})
        account_code = str(entry.get("account_code", "")).strip()
        if not account_code:
            raise ValidationError({f"accounting_entries[{index}].account_code": "This field is required."})
        side = str(entry.get("direction", "")).strip().lower()
        if side not in JournalLine.Side.values:
            raise ValidationError({f"accounting_entries[{index}].direction": "Enter debit or credit."})
        try:
            account = Account.objects.get(entity=entity, account_code=account_code, is_active=True)
        except Account.DoesNotExist as exc:
            raise ValidationError({f"accounting_entries[{index}].account_code": "Active account not found for code."}) from exc
        resolved.append(
            JournalLineInput(
                account_code=account.account_code,
                side=side,
                amount=Decimal(str(entry.get("amount"))),
                description=str(entry.get("line_description", "")),
            )
        )
    return resolved


@transaction.atomic
def submit_customer_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    entity = get_default_entity()
    customer_code = payload["customer_code"]
    customer_defaults: dict[str, Any] = {
        "name": payload["name"],
        "status": payload.get("status", Customer.Status.ACTIVE),
    }
    if payload.get("default_ar_account"):
        customer_defaults["default_ar_account"] = payload["default_ar_account"]

    def create_response():
        customer, created = Customer.objects.get_or_create(
            entity=entity,
            customer_code=customer_code,
            defaults=customer_defaults,
        )
        fields = ("customer_code", "name", "status", "default_ar_account_id")
        before = None if created else snapshot(customer, fields)
        if not created:
            customer.name = payload["name"]
            customer.status = payload.get("status", customer.status)
            if payload.get("default_ar_account"):
                customer.default_ar_account = payload["default_ar_account"]
            elif customer.default_ar_account_id is None:
                raise ValidationError(
                    {
                        "default_ar_account_code": (
                            "A default AR account code is required when creating a customer."
                        )
                    }
                )
            customer.full_clean()
            customer.save()
        elif customer.default_ar_account_id is None:
            raise ValidationError(
                {
                    "default_ar_account_code": (
                        "A default AR account code is required when creating a customer."
                    )
                }
            )

        audit_success(action="customer_created" if created else "customer_updated", record=customer, source="api",
                      metadata={"before": before, "after": snapshot(customer, fields)})
        response_payload = _build_customer_payload(customer, client_id=client_id)
        return 201 if created else 200, response_payload, "Customer", customer.id, None

    return _submit_api_request(
        entity=entity,
        client_id=client_id,
        event_type="customer.upsert_requested",
        idempotency_key=idempotency_key,
        nonce=nonce,
        request_payload=payload,
        create_response=create_response,
    )


@transaction.atomic
def provision_customer_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Create a missing customer or verify a match; never update an existing one."""
    entity = get_default_entity()
    account = payload.get("default_ar_account")
    if account is None:
        raise ValidationError({"default_ar_account_code": "A default AR account is required for provisioning."})
    code = payload["customer_code"]
    expected = {"name": payload["name"], "status": payload.get("status", Customer.Status.ACTIVE),
                "default_ar_account_id": account.pk}

    def verify(customer):
        conflicts = [field for field, value in expected.items() if getattr(customer, field) != value]
        if conflicts:
            raise ValidationError({"customer_code": (
                f"Existing LedgerOS customer {code} conflicts in: {', '.join(conflicts)}. "
                "No customer changes were made. Review the mapping with an administrator."
            )})

    # Recheck even on replay: a cached response must not hide changed customer data.
    existing = Customer.objects.select_for_update().filter(entity=entity, customer_code=code).first()
    if existing is not None:
        verify(existing)

    def create_response():
        customer, created = Customer.objects.select_for_update().get_or_create(
            entity=entity, customer_code=code, defaults=expected,
        )
        verify(customer)
        customer.full_clean()
        if created:
            audit_success(action="customer_created", record=customer, source="api",
                          metadata={"before": None, "after": snapshot(customer, (
                              "customer_code", "name", "status", "default_ar_account_id"))})
        return (201 if created else 200, _build_customer_payload(customer, client_id=client_id),
                "Customer", customer.id, None)

    result = _submit_api_request(
        entity=entity, client_id=client_id, event_type="customer.provision_requested",
        idempotency_key=idempotency_key, nonce=nonce, request_payload=payload,
        create_response=create_response,
    )
    if not Customer.objects.filter(entity=entity, customer_code=code).exists():
        raise ValidationError({"customer_code": "Previously provisioned customer is missing. Administrator review is required."})
    return result


@transaction.atomic
def submit_vendor_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    entity = get_default_entity()
    vendor_code = payload["vendor_code"]
    vendor_defaults: dict[str, Any] = {
        "name": payload["name"],
        "status": payload.get("status", Vendor.Status.ACTIVE),
    }
    if payload.get("default_ap_account"):
        vendor_defaults["default_ap_account"] = payload["default_ap_account"]

    def create_response():
        vendor, created = Vendor.objects.get_or_create(
            entity=entity,
            vendor_code=vendor_code,
            defaults=vendor_defaults,
        )
        fields = ("vendor_code", "name", "status", "default_ap_account_id")
        before = None if created else snapshot(vendor, fields)
        if not created:
            vendor.name = payload["name"]
            vendor.status = payload.get("status", vendor.status)
            if payload.get("default_ap_account"):
                vendor.default_ap_account = payload["default_ap_account"]
            elif vendor.default_ap_account_id is None:
                raise ValidationError(
                    {
                        "default_ap_account_code": (
                            "A default AP account code is required when creating a vendor."
                        )
                    }
                )
            vendor.full_clean()
            vendor.save()
        elif vendor.default_ap_account_id is None:
            raise ValidationError(
                {
                    "default_ap_account_code": (
                        "A default AP account code is required when creating a vendor."
                    )
                }
            )

        audit_success(action="vendor_created" if created else "vendor_updated", record=vendor, source="api",
                      metadata={"before": before, "after": snapshot(vendor, fields)})
        response_payload = _build_vendor_payload(vendor, client_id=client_id)
        return 201 if created else 200, response_payload, "Vendor", vendor.id, None

    return _submit_api_request(
        entity=entity,
        client_id=client_id,
        event_type="vendor.upsert_requested",
        idempotency_key=idempotency_key,
        nonce=nonce,
        request_payload=payload,
        create_response=create_response,
    )


def _submit_api_request(
    *,
    entity: Entity,
    client_id: str,
    event_type: str,
    idempotency_key: str,
    nonce: str,
    request_payload: dict[str, Any],
    create_response,
) -> tuple[int, dict[str, Any]]:
    request_hash = hash_payload(request_payload)

    existing = ApiRequestRecord.objects.filter(
        entity=entity,
        client_id=client_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
    ).first()
    if existing is not None:
        if existing.request_hash != request_hash:
            raise ValidationError({"idempotency_key": "This idempotency key was already used with a different payload."})
        if existing.response_status_code is None:
            raise ValidationError({"idempotency_key": "This request is still processing."})
        return existing.response_status_code, existing.response_payload

    try:
        record = ApiRequestRecord.objects.create(
            entity=entity,
            client_id=client_id,
            event_type=event_type,
            idempotency_key=idempotency_key,
            nonce=nonce,
            request_hash=request_hash,
            request_payload=json_safe_payload(request_payload),
        )
    except IntegrityError as exc:
        raise ValidationError({"idempotency_key": "This operation is already being processed; retry with the same key and a fresh nonce."}) from exc

    with audit_client(client_id):
        status_code, response_payload, domain_object_type, domain_object_id, journal_entry_id = create_response()
    record.response_status_code = status_code
    record.response_payload = response_payload
    record.domain_object_type = domain_object_type
    record.domain_object_id = str(domain_object_id)
    record.journal_entry_id = str(journal_entry_id or "")
    record.save(update_fields=["response_status_code", "response_payload", "domain_object_type", "domain_object_id", "journal_entry_id", "updated_at"])
    audit_success(
        action=f"api_{event_type}_submitted",
        record=record,
        user=None,
        source="api",
        metadata={
            "client_id": client_id,
            "event_type": event_type,
            "idempotency_key": idempotency_key,
            "domain_object_type": domain_object_type,
            "domain_object_id": str(domain_object_id),
            "journal_entry_id": str(journal_entry_id or ""),
        },
    )
    return status_code, response_payload


@transaction.atomic
def submit_invoice_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    entity = get_default_entity()
    customer = _find_customer(entity=entity, customer_code=payload["customer_code"])
    lines_payload = payload["lines"]
    total_amount = sum((Decimal(str(line["amount"])) for line in lines_payload), Decimal("0.00"))
    if Decimal(str(payload["total_amount"])) != total_amount:
        raise ValidationError({"total_amount": "Invoice total does not match the sum of its lines."})

    def create_response():
        invoice = Invoice.objects.create(
            entity=entity,
            customer=customer,
            invoice_number=generate_invoice_number(entity=entity),
            external_invoice_number=payload["external_invoice_number"],
            external_source_client_id=client_id,
            date=payload["invoice_date"],
            due_date=payload["due_date"],
            total_amount=Decimal(str(payload["total_amount"])),
        )
        for line in lines_payload:
            InvoiceLine.objects.create(
                invoice=invoice,
                account_id=line["account_id"],
                line_description=line.get("line_description", ""),
                amount=Decimal(str(line["amount"])),
            )
        journal_entry = post_invoice(invoice=invoice, source="api")
        response_payload = _build_invoice_payload(invoice, journal_entry=journal_entry, client_id=client_id)
        return 201, response_payload, "Invoice", invoice.id, journal_entry.id

    return _submit_api_request(
        entity=entity,
        client_id=client_id,
        event_type="invoice.post_requested",
        idempotency_key=idempotency_key,
        nonce=nonce,
        request_payload=payload,
        create_response=create_response,
    )


@transaction.atomic
def submit_bill_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    entity = get_default_entity()
    vendor = _find_vendor(entity=entity, vendor_code=payload["vendor_code"])
    lines_payload = payload["lines"]
    total_amount = sum((Decimal(str(line["amount"])) for line in lines_payload), Decimal("0.00"))
    if Decimal(str(payload["total_amount"])) != total_amount:
        raise ValidationError({"total_amount": "Bill total does not match the sum of its lines."})

    def create_response():
        bill = Bill.objects.create(
            entity=entity,
            vendor=vendor,
            bill_number=generate_bill_number(entity=entity),
            external_bill_number=payload["external_bill_number"],
            supplier_invoice_number=payload.get("supplier_invoice_number", ""),
            external_source_client_id=client_id,
            date=payload["bill_date"],
            due_date=payload["due_date"],
            total_amount=Decimal(str(payload["total_amount"])),
        )
        for line in lines_payload:
            BillLine.objects.create(
                bill=bill,
                account_id=line["account_id"],
                line_description=line.get("line_description", ""),
                amount=Decimal(str(line["amount"])),
            )
        journal_entry = post_bill(bill=bill, source="api")
        response_payload = _build_bill_payload(bill, journal_entry=journal_entry, client_id=client_id)
        return 201, response_payload, "Bill", bill.id, journal_entry.id

    return _submit_api_request(
        entity=entity,
        client_id=client_id,
        event_type="bill.post_requested",
        idempotency_key=idempotency_key,
        nonce=nonce,
        request_payload=payload,
        create_response=create_response,
    )


@transaction.atomic
def submit_payment_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    entity = get_default_entity()
    source_type = payload["source_type"]
    source_reference = payload["source_reference"]
    amount = Decimal(str(payload["amount"]))

    def create_response():
        if source_type == Payment.SourceType.INVOICE:
            invoice = _find_invoice_by_reference(entity=entity, client_id=client_id, external_invoice_number=source_reference)
            if amount > invoice.outstanding_balance():
                raise ValidationError({"amount": "Payment amount cannot exceed the invoice outstanding balance."})
            payment = Payment.objects.create(
                entity=entity,
                source_type=Payment.SourceType.INVOICE,
                source_id=invoice.id,
                amount=amount,
                payment_date=payload["payment_date"],
                account=get_or_create_cash_account(entity=entity),
            )
            application, journal_entry = apply_payment_to_invoice(payment=payment, invoice=invoice, applied_amount=amount, source="api")
        else:
            bill = _find_bill_by_reference(entity=entity, client_id=client_id, external_bill_number=source_reference)
            bill = Bill.objects.select_for_update().get(pk=bill.pk)
            if amount <= 0 or amount > bill.outstanding_balance():
                raise ValidationError({"amount": "Payment must be positive and cannot exceed the bill outstanding balance."})
            account_code = payload.get("funding_account_code")
            if account_code:
                try:
                    funding = Account.objects.get(entity=entity, account_code=account_code, is_active=True, type__in=["asset", "liability"])
                except Account.DoesNotExist as exc:
                    raise ValidationError({"funding_account_code": "Choose an active asset or liability funding account."}) from exc
                if funding.pk == bill.vendor.default_ap_account_id:
                    raise ValidationError({"funding_account_code": "Funding account cannot be the bill AP account."})
            else:
                funding = get_or_create_cash_account(entity=entity)
            existing_entry = None
            if payload.get("existing_sync_event_id"):
                event_id = payload["existing_sync_event_id"]
                try:
                    event = SyncEventRecord.objects.select_for_update().get(pk=event_id, entity=entity)
                    if event.requires_review or event.owner_client_id != client_id:
                        raise ValidationError({"existing_sync_event_id": "This source event requires ownership/result review before linking."})
                    # Only journals from this authenticated client's generic events
                    # can be linked. Arbitrary journal IDs are never accepted.
                    journal_ids = list(ApiRequestRecord.objects.filter(
                        entity=entity, client_id=client_id, domain_object_type="SyncEventRecord",
                        domain_object_id=str(event.pk), response_status_code__in=[200, 201],
                    ).exclude(journal_entry_id="").values_list("journal_entry_id", flat=True).distinct())
                    if len(journal_ids) != 1 or journal_ids[0] != str(event.journal_entry_id):
                        raise ValidationError({"existing_sync_event_id": "Expected exactly one posted journal owned by this client; reconcile the event manually."})
                    existing_entry = JournalEntry.objects.get(pk=journal_ids[0], entity=entity)
                except (SyncEventRecord.DoesNotExist, ApiRequestRecord.DoesNotExist, JournalEntry.DoesNotExist, ValueError) as exc:
                    raise ValidationError({"existing_sync_event_id": "No posted journal event owned by this client was found."}) from exc
            payment = Payment.objects.create(
                entity=entity, source_type=Payment.SourceType.BILL, source_id=bill.id,
                amount=amount, payment_date=existing_entry.date if existing_entry else payload["payment_date"], account=funding,
            )
            application, journal_entry = apply_payment_to_bill(
                payment=payment, bill=bill, applied_amount=amount, source="api", existing_entry=existing_entry,
            )
        response_payload = _build_payment_payload(payment=payment, application=application, journal_entry=journal_entry, client_id=client_id)
        return 201, response_payload, "Payment", payment.id, journal_entry.id

    return _submit_api_request(
        entity=entity,
        client_id=client_id,
        event_type="payment.post_requested",
        idempotency_key=idempotency_key,
        nonce=nonce,
        request_payload=payload,
        create_response=create_response,
    )


@transaction.atomic
def submit_sync_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    entity = get_default_entity()
    payload_body = payload.get("payload")
    accounting_entries = payload_body.get("accounting_entries") if isinstance(payload_body, dict) else None
    incoming_hash = hash_payload(payload)
    # The unique source identity serializes first claims; the row lock serializes
    # subsequent attempts. Both the claim and accounting result commit together.
    sync_event, created = SyncEventRecord.objects.get_or_create(
        entity=entity,
        source_system=payload["source_system"],
        domain_event_type=payload["domain_event_type"],
        external_id=payload["external_id"],
        defaults={
            "owner_client_id": client_id,
            "requires_review": False,
            "source_object_type": payload["source_object_type"],
            "source_object_id": payload["source_object_id"],
            "idempotency_key": idempotency_key,
            "request_hash": incoming_hash,
            "occurred_at": payload["occurred_at"],
            "payload": json_safe_payload(payload["payload"]),
        },
    )
    if not created:
        sync_event = SyncEventRecord.objects.select_for_update().get(pk=sync_event.pk)
        if sync_event.requires_review or not sync_event.owner_client_id or not sync_event.response_status_code:
            raise ValidationError({"external_id": "This source event requires operator review before replay."})
        if sync_event.owner_client_id != client_id:
            raise ValidationError({"external_id": "This source event belongs to another client."})
        if sync_event.request_hash != incoming_hash:
            raise ValidationError({"external_id": "This external id already exists with different data."})
        # Record the new operation key as an alias, so it cannot later be used
        # for different content. A replay is not another successful mutation.
        record, _ = ApiRequestRecord.objects.get_or_create(
            entity=entity, client_id=client_id, event_type="sync.event_received",
            idempotency_key=idempotency_key,
            defaults={
                "nonce": nonce, "request_hash": incoming_hash,
                "request_payload": json_safe_payload(payload),
                "response_status_code": sync_event.response_status_code,
                "response_payload": sync_event.response_payload,
                "domain_object_type": "SyncEventRecord", "domain_object_id": str(sync_event.pk),
                "journal_entry_id": str(sync_event.journal_entry_id or ""),
            },
        )
        if record.request_hash != incoming_hash or record.domain_object_type != "SyncEventRecord" or record.domain_object_id != str(sync_event.pk):
            raise ValidationError({"idempotency_key": "This idempotency key was already used with a different payload."})
        return sync_event.response_status_code, sync_event.response_payload

    def create_response():
        journal_entry = None
        if isinstance(accounting_entries, list) and accounting_entries:
            journal_lines = _resolve_sync_event_journal_lines(entity=entity, accounting_entries=accounting_entries)
            if len(journal_lines) < 2:
                raise ValidationError({"accounting_entries": "At least two accounting entries are required."})
            journal_entry = create_and_post_journal_entry(
                entry_date=payload["occurred_at"].date(),
                description=payload["domain_event_type"],
                lines=journal_lines,
                source="api",
            )
            sync_event.status = SyncEventRecord.Status.PROCESSED
            sync_event.journal_entry = journal_entry
        response_payload = _build_sync_event_payload(sync_event, client_id=client_id)
        if journal_entry is not None:
            response_payload["journal_entry"] = {
                "id": journal_entry.id,
                "status": journal_entry.status,
            }
        sync_event.response_status_code = 201
        sync_event.response_payload = response_payload
        sync_event.save(update_fields=["status", "journal_entry", "response_status_code", "response_payload", "updated_at"])
        return 201, response_payload, "SyncEventRecord", sync_event.id, sync_event.journal_entry_id

    return _submit_api_request(
        entity=entity,
        client_id=client_id,
        event_type="sync.event_received",
        idempotency_key=idempotency_key,
        nonce=nonce,
        request_payload=payload,
        create_response=create_response,
    )


@transaction.atomic
def submit_bank_transaction_event(
    *,
    client_id: str,
    idempotency_key: str,
    nonce: str,
    payload: dict[str, Any],
    event_type: str,
    transaction_type: str,
) -> tuple[int, dict[str, Any]]:
    entity = get_default_entity()
    bank_account = _find_bank_account(entity=entity, bank_account_id=payload["bank_account_id"])
    offset_account = _find_active_account_by_code(
        entity=entity,
        account_code=str(payload["offset_account_code"]).strip(),
        field_name="offset_account_code",
    )

    def create_response():
        bank_transaction = record_bank_transaction(
            bank_account=bank_account,
            transaction_date=payload["transaction_date"],
            amount=Decimal(str(payload["amount"])),
            transaction_type=transaction_type,
            offset_account=offset_account,
            memo=payload.get("memo", ""),
            source_type=event_type,
            source_id=None,
            source="api",
        )
        response_payload = _build_bank_transaction_payload(bank_transaction, client_id=client_id)
        journal_entry = bank_transaction.journal_entry
        return 201, response_payload, "BankTransaction", bank_transaction.id, journal_entry.id if journal_entry else None

    return _submit_api_request(
        entity=entity,
        client_id=client_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
        nonce=nonce,
        request_payload=payload,
        create_response=create_response,
    )


@transaction.atomic
def submit_bank_deposit_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    return submit_bank_transaction_event(
        client_id=client_id,
        idempotency_key=idempotency_key,
        nonce=nonce,
        payload=payload,
        event_type="bank.deposit_requested",
        transaction_type=BankTransaction.Type.DEPOSIT,
    )


@transaction.atomic
def submit_bank_withdrawal_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    return submit_bank_transaction_event(
        client_id=client_id,
        idempotency_key=idempotency_key,
        nonce=nonce,
        payload=payload,
        event_type="bank.withdrawal_requested",
        transaction_type=BankTransaction.Type.WITHDRAWAL,
    )


@transaction.atomic
def submit_credit_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any], event_type: str = "credit.post_requested") -> tuple[int, dict[str, Any]]:
    if event_type == "refund.post_requested":
        return submit_refund_event(client_id=client_id, idempotency_key=idempotency_key, nonce=nonce, payload=payload)
    entity = get_default_entity()
    source_type = payload["source_type"]
    source_reference = payload["source_reference"]
    amount = Decimal(str(payload["amount"]))
    reason = payload.get("reason", "")
    if source_type not in {Payment.SourceType.INVOICE, Payment.SourceType.BILL}:
        raise ValidationError({"source_type": "Invalid source type."})

    def create_response():
        if source_type == Payment.SourceType.INVOICE:
            invoice = _find_invoice_by_reference(entity=entity, client_id=client_id, external_invoice_number=source_reference)
            credit, journal_entry = issue_customer_credit(invoice=invoice, amount=amount, credit_date=payload["credit_date"], reason=reason, source="api")
        else:
            bill = _find_bill_by_reference(entity=entity, client_id=client_id, external_bill_number=source_reference)
            credit, journal_entry = issue_vendor_credit(bill=bill, amount=amount, credit_date=payload["credit_date"], reason=reason, source="api")
        response_payload = _build_credit_payload(credit=credit, journal_entry=journal_entry, client_id=client_id, event_label=event_type)
        return 201, response_payload, "CreditMemo", credit.id, journal_entry.id

    return _submit_api_request(
        entity=entity,
        client_id=client_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
        nonce=nonce,
        request_payload=payload,
        create_response=create_response,
    )


@transaction.atomic
def submit_refund_event(*, client_id: str, idempotency_key: str, nonce: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    from apps.accounting.models import PaymentApplication
    from apps.accounting.services.refunds import refund_payment_application

    def create_response():
        if 'payment_application_id' not in payload:
            raise ValidationError('Refunds now return original payments. Supply payment_application_id, refund_reference, refund_date and amount; use /credits/ for a credit memo.')
        returned = refund_payment_application(
            application=PaymentApplication(pk=payload['payment_application_id']),
            amount=Decimal(str(payload['amount'])), refund_date=payload['refund_date'],
            refund_reference=payload['refund_reference'], reason=payload.get('reason', ''),
            client_id=client_id, source='api')
        response = {'client_id': client_id, 'event_type': 'refund.post_requested',
            'refund': {'id': returned.pk, 'payment_application_id': returned.application_id,
                       'payment_id': returned.application.payment_id, 'refund_reference': returned.refund_reference,
                       'amount': str(returned.amount), 'refund_date': str(returned.refund_date), 'reason': returned.reason},
            'journal_entry': {'id': returned.journal_entry_id, 'status': returned.journal_entry.status}}
        return 201, response, 'PaymentRefund', returned.pk, returned.journal_entry_id

    return _submit_api_request(entity=get_default_entity(), client_id=client_id,
        event_type='refund.post_requested', idempotency_key=idempotency_key, nonce=nonce,
        request_payload=payload, create_response=create_response)
