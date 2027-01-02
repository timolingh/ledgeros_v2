"""Return original payment funds without issuing credit or rewriting settlement."""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum

from apps.accounting.models import Bill, Invoice, JournalEntry, Payment, PaymentApplication, PaymentRefund
from apps.accounting.services.audit import audit_success
from apps.accounting.services.entities import get_default_entity
from apps.accounting.services.posting import JournalLineInput, create_and_post_journal_entry


@transaction.atomic
def refund_payment_application(*, application, amount, refund_date, refund_reference,
                               client_id="", reason="", user=None, source="manual"):
    if (not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0
            or amount > Decimal('999999999999.99') or amount != amount.quantize(Decimal('0.01'))):
        raise ValidationError('Refund amount must be finite, positive, and in whole cents.')
    if type(refund_date) is not date:
        raise ValidationError('An explicit refund accounting date is required.')
    if not isinstance(refund_reference, str) or not refund_reference.strip() or len(refund_reference) > 255:
        raise ValidationError('A stable refund reference of at most 255 characters is required.')
    if not isinstance(reason, str) or len(reason) > 255 or not isinstance(client_id, str) or len(client_id) > 128:
        raise ValidationError('Invalid refund reason or client identity.')
    try:
        # Discover target, then use the same target -> payment lock order as settlement.
        initial = PaymentApplication.objects.get(pk=application.pk)
        if bool(initial.invoice_id) == bool(initial.bill_id):
            raise ValidationError('Refund source must identify exactly one document.')
        kind = 'invoice' if initial.invoice_id else 'bill'
        model = Invoice if kind == 'invoice' else Bill
        document = model.objects.select_for_update().get(pk=initial.invoice_id or initial.bill_id)
        payment = Payment.objects.select_for_update().get(pk=initial.payment_id)
        app = PaymentApplication.objects.select_for_update().get(pk=initial.pk)
    except (PaymentApplication.DoesNotExist, Payment.DoesNotExist, Invoice.DoesNotExist, Bill.DoesNotExist) as exc:
        raise ValidationError('Unknown payment application.') from exc
    entity = get_default_entity()
    if (app.payment_id != payment.pk or app.invoice_id != initial.invoice_id or app.bill_id != initial.bill_id
            or document.entity_id != entity.pk or payment.entity_id != entity.pk
            or payment.source_type != kind or payment.source_id != document.pk):
        raise ValidationError('Payment application must match the document and entity.')
    if client_id and document.external_source_client_id != client_id:
        raise ValidationError('Unknown payment application for this client.')
    existing = PaymentRefund.objects.filter(entity=entity, client_id=client_id, refund_reference=refund_reference).first()
    if existing:
        if (existing.application_id, existing.amount, existing.refund_date, existing.reason) != (app.pk, amount, refund_date, reason):
            raise ValidationError('Refund reference was already used with different details.')
        return existing
    if payment.is_credit_adjustment or document.status not in {'posted', 'partially_paid', 'paid'}:
        raise ValidationError('Only actual payments on posted documents can be refunded.')
    party = document.customer if kind == 'invoice' else document.vendor
    if party.entity_id != entity.pk or not app.journal_entry_id:
        raise ValidationError('Refund requires a same-entity counterparty and linked original settlement.')
    # Lock original and prior refund journals against simultaneous generic reversals.
    prior = list(app.refunds.all())
    journal_ids = [app.journal_entry_id] + [item.journal_entry_id for item in prior]
    entries = {entry.pk: entry for entry in JournalEntry.objects.select_for_update().filter(pk__in=journal_ids).order_by('pk')}
    if any(entry.entity_id != entity.pk or entry.status != 'posted' or entry.reversal_of_id for entry in entries.values()):
        raise ValidationError('Original settlement or refund was reversed; operator review is required.')
    original = entries[app.journal_entry_id]
    if refund_date < max(original.date, payment.payment_date, document.date):
        raise ValidationError('Refund date cannot precede the original payment or document.')
    lines = list(original.lines.select_related('account').order_by('pk'))
    funding_side = 'debit' if kind == 'invoice' else 'credit'
    funding = [line for line in lines if line.account_id == payment.account_id and line.side == funding_side]
    control_side = 'credit' if kind == 'invoice' else 'debit'
    controls = [line for line in lines if line.account_id != payment.account_id and line.side == control_side]
    if (len(lines) != 2 or len(funding) != 1 or len(controls) != 1
            or any(line.amount != app.applied_amount for line in lines)):
        raise ValidationError('Original settlement must have exact funding and control lines for this application.')
    # Use the original control account even if the counterparty mapping changed.
    if any(line.account.entity_id != entity.pk or not line.account.is_active for line in lines):
        raise ValidationError('Original funding and control accounts must be active and in the same entity.')
    used = payment.applications.aggregate(total=Sum('applied_amount'))['total'] or Decimal('0')
    refunded = sum((item.amount for item in prior), Decimal('0'))
    outstanding = document.outstanding_balance()
    if (not used.is_finite() or not payment.amount.is_finite() or used > payment.amount
            or not outstanding.is_finite() or outstanding < 0 or outstanding + amount > document.total_amount
            or amount > app.applied_amount - refunded):
        raise ValidationError('Refund exceeds available original settlement or document requires review.')
    entry = create_and_post_journal_entry(entry_date=refund_date,
        description=f'Refund of payment application {app.pk}: {refund_reference}',
        lines=[JournalLineInput(account_code=line.account.account_code,
               side='credit' if line.side == 'debit' else 'debit', amount=amount) for line in lines],
        created_by=user, source=source)
    try:
        with transaction.atomic():
            returned = PaymentRefund.objects.create(entity=entity, application=app, journal_entry=entry,
                amount=amount, refund_date=refund_date, refund_reference=refund_reference, client_id=client_id, reason=reason)
    except IntegrityError as exc:
        raise ValidationError('Refund reference is already being processed; retry with the same details.') from exc
    remaining = document.outstanding_balance()
    document.status = 'posted' if remaining == document.total_amount else 'partially_paid'
    document.save(update_fields=['status', 'updated_at'])
    audit_success(action='payment_refunded', record=returned, user=user, source=source,
        metadata={'application_id': app.pk, 'payment_id': payment.pk, 'source_type': kind,
                  'source_id': document.pk, 'original_journal_entry_id': original.pk,
                  'journal_entry_id': entry.pk, 'amount': str(amount), 'refund_date': str(refund_date),
                  'outstanding_before': str(outstanding), 'outstanding_after': str(remaining)})
    return returned
