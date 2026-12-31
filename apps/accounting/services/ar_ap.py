"""AR/AP service layer for invoice, bill, payment, and credit operations."""
from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounting.models import (
    Account,
    AccountingPeriod,
    Bill,
    BillLine,
    CreditMemo,
    Customer,
    Invoice,
    InvoiceLine,
    JournalEntry,
    Payment,
    PaymentApplication,
    Vendor,
)
from apps.accounting.services.audit import audit_success
from apps.accounting.services.entities import get_default_entity
from apps.accounting.services.posting import JournalLineInput, create_and_post_journal_entry

if TYPE_CHECKING:
    from django.contrib.auth import get_user_model

    User = get_user_model()


def _validate_document_posting(*, document, party, control_account_id, lines):
    """Validate the locked source facts before constructing a document journal."""
    if document.entity_id != get_default_entity().pk or party.entity_id != document.entity_id:
        raise ValidationError("Document and counterparty must belong to the default entity.")
    if document.due_date < document.date:
        raise ValidationError({"due_date": "Due date must be on or after the document date."})
    if not document.total_amount.is_finite() or document.total_amount <= 0:
        raise ValidationError({"total_amount": "Document total must be finite and positive."})
    if not lines:
        raise ValidationError("Document must have at least one line to post.")
    if any(not line.amount.is_finite() or line.amount <= 0 for line in lines):
        raise ValidationError("Document line amounts must be finite and positive.")
    if sum((line.amount for line in lines), Decimal('0.00')) != document.total_amount:
        raise ValidationError({"total_amount": "Document total must equal the sum of its line amounts."})
    if control_account_id is None:
        raise ValidationError("Counterparty must have a default AR/AP account configured.")
    # Match the journal posting lock order: period, then accounts by primary key.
    period = AccountingPeriod.objects.select_for_update().filter(
        entity_id=document.entity_id, start_date__lte=document.date, end_date__gte=document.date,
    ).order_by('pk').first()
    if period is None or period.status != AccountingPeriod.Status.OPEN:
        raise ValidationError("Document date must belong to an open accounting period.")
    account_ids = {control_account_id, *(line.account_id for line in lines)}
    accounts = {account.pk: account for account in Account.objects.select_for_update().filter(
        pk__in=account_ids,
    ).order_by('pk')}
    if len(accounts) != len(account_ids) or any(
        account.entity_id != document.entity_id or not account.is_active for account in accounts.values()
    ):
        raise ValidationError("Document lines and AR/AP mapping require active accounts in the document entity.")
    return accounts


@transaction.atomic
def post_invoice(*, invoice: Invoice, user: User | None = None, source: str = "manual") -> JournalEntry:
    """
    Post an invoice by creating a journal entry.

    Debit: Accounts Receivable from invoice.customer.default_ar_account
    Credit: Revenue accounts from invoice lines

    Returns the created journal entry.
    """
    caller_invoice = invoice
    try:
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    except Invoice.DoesNotExist as exc:
        raise ValidationError("Save the invoice before posting.") from exc
    if invoice.status != Invoice.Status.DRAFT:
        raise ValidationError("Only draft invoices can be posted.")

    customer = Customer.objects.select_for_update().get(pk=invoice.customer_id)
    lines = list(invoice.lines.select_for_update().order_by('pk'))
    accounts = _validate_document_posting(
        document=invoice, party=customer, control_account_id=customer.default_ar_account_id, lines=lines,
    )
    ar_account = accounts[customer.default_ar_account_id]

    # Build journal lines: total debit to AR, individual credits to revenue accounts
    total_amount = Decimal("0.00")
    credit_lines = []

    for line in lines:
        credit_lines.append(
            JournalLineInput(
                account_code=accounts[line.account_id].account_code,
                side="credit",
                amount=line.amount,
                description=f"Invoice {invoice.invoice_number}: {line.line_description}",
            )
        )
        total_amount += line.amount

    # Create the journal entry
    entry = create_and_post_journal_entry(
        entry_date=invoice.date,
        description=f"Invoice {invoice.invoice_number} from {customer.name}",
        lines=[
            JournalLineInput(
                account_code=ar_account.account_code,
                side="debit",
                amount=total_amount,
                description=f"AR for invoice {invoice.invoice_number}",
            ),
            *credit_lines,
        ],
        created_by=user,
        source=source,
    )

    # Update invoice status
    invoice.status = Invoice.Status.POSTED
    invoice.save(update_fields=["status", "updated_at"])

    audit_success(
        action="invoice_posted",
        record=invoice,
        user=user,
        source=source,
        metadata={"journal_entry_id": entry.id, "total_amount": str(total_amount)},
    )

    caller_invoice.refresh_from_db()
    return entry


@transaction.atomic
def post_bill(*, bill: Bill, user: User | None = None, source: str = "manual") -> JournalEntry:
    """
    Post a bill by creating a journal entry.

    Debit: Expense accounts from bill lines
    Credit: Accounts Payable from bill.vendor.default_ap_account

    Returns the created journal entry.
    """
    caller_bill = bill
    try:
        bill = Bill.objects.select_for_update().get(pk=bill.pk)
    except Bill.DoesNotExist as exc:
        raise ValidationError("Save the bill before posting.") from exc
    if bill.status != Bill.Status.DRAFT:
        raise ValidationError("Only draft bills can be posted.")

    vendor = Vendor.objects.select_for_update().get(pk=bill.vendor_id)
    lines = list(bill.lines.select_for_update().order_by('pk'))
    accounts = _validate_document_posting(
        document=bill, party=vendor, control_account_id=vendor.default_ap_account_id, lines=lines,
    )
    ap_account = accounts[vendor.default_ap_account_id]

    # Build journal lines: individual debits to expense accounts, total credit to AP
    total_amount = Decimal("0.00")
    debit_lines = []

    for line in lines:
        debit_lines.append(
            JournalLineInput(
                account_code=accounts[line.account_id].account_code,
                side="debit",
                amount=line.amount,
                description=f"Bill {bill.bill_number}: {line.line_description}",
            )
        )
        total_amount += line.amount

    # Create the journal entry
    entry = create_and_post_journal_entry(
        entry_date=bill.date,
        description=f"Bill {bill.bill_number} from {vendor.name}",
        lines=[
            *debit_lines,
            JournalLineInput(
                account_code=ap_account.account_code,
                side="credit",
                amount=total_amount,
                description=f"AP for bill {bill.bill_number}",
            ),
        ],
        created_by=user,
        source=source,
    )

    # Update bill status
    bill.status = Bill.Status.POSTED
    bill.save(update_fields=["status", "updated_at"])

    audit_success(
        action="bill_posted",
        record=bill,
        user=user,
        source=source,
        metadata={"journal_entry_id": entry.id, "total_amount": str(total_amount)},
    )

    caller_bill.refresh_from_db()
    return entry


@transaction.atomic
def apply_payment_to_invoice(
    *, payment: Payment, invoice: Invoice, applied_amount: Decimal, user: User | None = None, source: str = "manual"
) -> tuple[PaymentApplication, JournalEntry]:
    """
    Apply a payment to an invoice.

    Creates a journal entry: Debit cash/bank, Credit AR
    Updates invoice status based on remaining balance.
    Returns the PaymentApplication and the journal entry.
    """
    if payment.source_type != Payment.SourceType.INVOICE:
        raise ValidationError("Payment must be for an invoice source type.")

    if applied_amount <= Decimal("0.00"):
        raise ValidationError("Applied amount must be positive.")

    if applied_amount > payment.amount:
        raise ValidationError(f"Applied amount cannot exceed payment amount of {payment.amount}.")

    # Get AR account from customer
    ar_account = invoice.customer.default_ar_account
    if not ar_account:
        raise ValidationError(f"Customer {invoice.customer.customer_code} has no default AR account configured.")

    # Create journal entry: Debit cash/bank, Credit AR
    entry = create_and_post_journal_entry(
        entry_date=payment.payment_date,
        description=f"Payment for invoice {invoice.invoice_number}",
        lines=[
            JournalLineInput(
                account_code=payment.account.account_code,
                side="debit",
                amount=applied_amount,
                description=f"Cash receipt for invoice {invoice.invoice_number}",
            ),
            JournalLineInput(
                account_code=ar_account.account_code,
                side="credit",
                amount=applied_amount,
                description=f"AR reduction for invoice {invoice.invoice_number}",
            ),
        ],
        created_by=user,
        source=source,
    )

    # Create payment application
    app = PaymentApplication.objects.create(
        payment=payment,
        invoice=invoice,
        applied_amount=applied_amount,
    )

    # Update invoice status based on remaining balance
    remaining = invoice.outstanding_balance()
    if remaining <= Decimal("0.00"):
        invoice.status = Invoice.Status.PAID
    elif remaining < invoice.total_amount:
        invoice.status = Invoice.Status.PARTIALLY_PAID
    invoice.save(update_fields=["status", "updated_at"])

    audit_success(
        action="payment_applied_to_invoice",
        record=app,
        user=user,
        source=source,
        metadata={
            "invoice_id": invoice.id,
            "applied_amount": str(applied_amount),
            "remaining_balance": str(remaining),
            "journal_entry_id": entry.id,
        },
    )

    return app, entry


@transaction.atomic
def apply_payment_to_bill(
    *, payment: Payment, bill: Bill, applied_amount: Decimal, user: User | None = None, source: str = "manual", existing_entry: JournalEntry | None = None
) -> tuple[PaymentApplication, JournalEntry]:
    """
    Apply a payment to a bill.

    Creates a journal entry: Debit AP, Credit cash/bank
    Updates bill status based on remaining balance.
    Returns the PaymentApplication and the journal entry.
    """
    bill = Bill.objects.select_for_update().get(pk=bill.pk)
    if bill.status not in {Bill.Status.POSTED, Bill.Status.PARTIALLY_PAID}:
        raise ValidationError("Only posted, outstanding bills can receive payments.")
    if applied_amount > bill.outstanding_balance():
        raise ValidationError("Payment cannot exceed the bill outstanding balance.")
    if payment.entity_id != bill.entity_id or payment.source_id != bill.pk:
        raise ValidationError("Payment must belong to the same bill and entity.")
    if payment.account.entity_id != bill.entity_id or not payment.account.is_active:
        raise ValidationError("Funding account must be active and belong to the bill entity.")
    if payment.source_type != Payment.SourceType.BILL:
        raise ValidationError("Payment must be for a bill source type.")

    if applied_amount <= Decimal("0.00"):
        raise ValidationError("Applied amount must be positive.")

    if applied_amount > payment.amount:
        raise ValidationError(f"Applied amount cannot exceed payment amount of {payment.amount}.")

    # Get AP account from vendor
    ap_account = bill.vendor.default_ap_account
    if not ap_account:
        raise ValidationError(f"Vendor {bill.vendor.vendor_code} has no default AP account configured.")

    # Create journal entry: Debit AP, Credit cash/bank
    if existing_entry is not None:
        entry = JournalEntry.objects.select_for_update().get(pk=existing_entry.pk)
        expected = sorted([
            (ap_account.pk, "debit", applied_amount),
            (payment.account_id, "credit", applied_amount),
        ])
        actual = sorted(entry.lines.values_list("account_id", "side", "amount"))
        if (entry.entity_id != bill.entity_id or entry.status != JournalEntry.Status.POSTED
                or entry.reversal_of_id or actual != expected):
            raise ValidationError("Existing journal must be an unreversed, posted AP/funding settlement for the exact amount.")
        if PaymentApplication.objects.filter(journal_entry=entry).exists():
            raise ValidationError("This journal is already allocated to a payment application.")
    else:
        entry = create_and_post_journal_entry(
            entry_date=payment.payment_date,
            description=f"Payment for bill {bill.bill_number}",
            lines=[
                JournalLineInput(
                    account_code=ap_account.account_code,
                    side="debit",
                    amount=applied_amount,
                    description=f"AP reduction for bill {bill.bill_number}",
                ),
                JournalLineInput(
                    account_code=payment.account.account_code,
                    side="credit",
                    amount=applied_amount,
                    description=f"Cash payment for bill {bill.bill_number}",
                ),
            ],
            created_by=user,
            source=source,
        )

    # Create payment application
    app = PaymentApplication.objects.create(
        payment=payment,
        bill=bill,
        applied_amount=applied_amount,
        journal_entry=entry,
    )

    # Update bill status based on remaining balance
    remaining = bill.outstanding_balance()
    if remaining <= Decimal("0.00"):
        bill.status = Bill.Status.PAID
    elif remaining < bill.total_amount:
        bill.status = Bill.Status.PARTIALLY_PAID
    bill.save(update_fields=["status", "updated_at"])

    audit_success(
        action="payment_applied_to_bill",
        record=app,
        user=user,
        source=source,
        metadata={
            "bill_id": bill.id,
            "applied_amount": str(applied_amount),
            "remaining_balance": str(remaining),
            "journal_entry_id": entry.id,
        },
    )

    return app, entry


@transaction.atomic
def issue_customer_credit(
    *, invoice: Invoice, amount: Decimal, reason: str = "", user: User | None = None, source: str = "manual"
) -> tuple[CreditMemo, JournalEntry]:
    """
    Issue a credit memo to a customer.

    Creates a journal entry: Debit Revenue/Liability, Credit AR
    Creates a payment application to reduce outstanding balance.
    Returns the CreditMemo and the journal entry.
    """
    if amount <= Decimal("0.00"):
        raise ValidationError("Credit amount must be positive.")

    ar_account = invoice.customer.default_ar_account
    if not ar_account:
        raise ValidationError(f"Customer {invoice.customer.customer_code} has no default AR account configured.")

    # Create credit memo
    credit = CreditMemo.objects.create(
        entity=invoice.entity,
        type=CreditMemo.Type.CUSTOMER,
        customer=invoice.customer,
        amount=amount,
        memo_date=timezone.now().date(),
        reason=reason,
    )

    # Create journal entry: Debit Revenue (reduce income), Credit AR (reduce receivable)
    # For simplicity, we debit the first revenue account from the invoice
    revenue_line = invoice.lines.first()
    if not revenue_line:
        raise ValidationError("Invoice must have at least one line to issue credit.")

    entry = create_and_post_journal_entry(
        entry_date=credit.memo_date,
        description=f"Customer credit memo for {invoice.customer.name}",
        lines=[
            JournalLineInput(
                account_code=revenue_line.account.account_code,
                side="debit",
                amount=amount,
                description=f"Credit reversal for invoice {invoice.invoice_number}",
            ),
            JournalLineInput(
                account_code=ar_account.account_code,
                side="credit",
                amount=amount,
                description=f"AR reduction for customer credit",
            ),
        ],
        created_by=user,
        source=source,
    )

    # Create a "payment" record for the credit (source_id points to credit memo)
    # We use a synthetic payment to apply the credit to the invoice
    credit_payment = Payment.objects.create(
        entity=invoice.entity,
        source_type=Payment.SourceType.INVOICE,
        source_id=invoice.id,
        amount=amount,
        payment_date=credit.memo_date,
        account=ar_account,  # Dummy account, not used for GL in this context
        is_credit_adjustment=True,
    )

    # Create payment application to reduce outstanding balance
    PaymentApplication.objects.create(
        payment=credit_payment,
        invoice=invoice,
        applied_amount=amount,
    )

    # Update invoice status if fully credited
    remaining = invoice.outstanding_balance()
    if remaining <= Decimal("0.00"):
        invoice.status = Invoice.Status.PAID
        invoice.save(update_fields=["status", "updated_at"])

    audit_success(
        action="customer_credit_issued",
        record=credit,
        user=user,
        source=source,
        metadata={
            "invoice_id": invoice.id,
            "amount": str(amount),
            "reason": reason,
            "journal_entry_id": entry.id,
        },
    )

    return credit, entry


@transaction.atomic
def issue_vendor_credit(
    *, bill: Bill, amount: Decimal, reason: str = "", user: User | None = None, source: str = "manual"
) -> tuple[CreditMemo, JournalEntry]:
    """
    Issue a credit memo to a vendor.

    Creates a journal entry: Debit AP, Credit Expense/Asset
    Creates a payment application to reduce outstanding balance.
    Returns the CreditMemo and the journal entry.
    """
    if amount <= Decimal("0.00"):
        raise ValidationError("Credit amount must be positive.")

    ap_account = bill.vendor.default_ap_account
    if not ap_account:
        raise ValidationError(f"Vendor {bill.vendor.vendor_code} has no default AP account configured.")

    # Create credit memo
    credit = CreditMemo.objects.create(
        entity=bill.entity,
        type=CreditMemo.Type.VENDOR,
        vendor=bill.vendor,
        amount=amount,
        memo_date=timezone.now().date(),
        reason=reason,
    )

    # Create journal entry: Debit AP (reduce payable), Credit Expense (reduce cost)
    # For simplicity, we credit the first expense account from the bill
    expense_line = bill.lines.first()
    if not expense_line:
        raise ValidationError("Bill must have at least one line to issue credit.")

    entry = create_and_post_journal_entry(
        entry_date=credit.memo_date,
        description=f"Vendor credit memo for {bill.vendor.name}",
        lines=[
            JournalLineInput(
                account_code=ap_account.account_code,
                side="debit",
                amount=amount,
                description=f"AP reduction for vendor credit",
            ),
            JournalLineInput(
                account_code=expense_line.account.account_code,
                side="credit",
                amount=amount,
                description=f"Cost reduction for bill {bill.bill_number}",
            ),
        ],
        created_by=user,
        source=source,
    )

    # Create a "payment" record for the credit (source_id points to credit memo)
    # We use a synthetic payment to apply the credit to the bill
    credit_payment = Payment.objects.create(
        entity=bill.entity,
        source_type=Payment.SourceType.BILL,
        source_id=bill.id,
        amount=amount,
        payment_date=credit.memo_date,
        account=ap_account,  # Dummy account, not used for GL in this context
        is_credit_adjustment=True,
    )

    # Create payment application to reduce outstanding balance
    PaymentApplication.objects.create(
        payment=credit_payment,
        bill=bill,
        applied_amount=amount,
        journal_entry=entry,
    )

    # Update bill status if fully credited
    remaining = bill.outstanding_balance()
    if remaining <= Decimal("0.00"):
        bill.status = Bill.Status.PAID
        bill.save(update_fields=["status", "updated_at"])

    audit_success(
        action="vendor_credit_issued",
        record=credit,
        user=user,
        source=source,
        metadata={
            "bill_id": bill.id,
            "amount": str(amount),
            "reason": reason,
            "journal_entry_id": entry.id,
        },
    )

    return credit, entry
