"""Read-only cash P&L recognition, including dated reversals and exact cents.

Source-posting audit rows supply identifiers only: the linked GL facts are
revalidated before use. Missing or ambiguous evidence is reported, never guessed.
"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Q

from apps.accounting.models import AuditLog, Customer, Vendor, JournalEntry, PaymentApplication, PaymentRefund

FUNDING = {'cash', 'bank', 'undeposited', 'card'}
PL = {'revenue', 'expense'}


def funding_role(account):
    role = account.cash_role
    if role in {'cash', 'bank', 'undeposited'} and account.type != 'asset':
        return 'unclassified'
    if role == 'card' and account.type != 'liability':
        return 'unclassified'
    return role if role in FUNDING | {'none'} else 'unclassified'


def cents(value):
    if not value.is_finite() or value < 0 or value != value.quantize(Decimal('.01')):
        raise ValueError('Invalid money amount')
    return int(value * 100)


def money(value):
    return str((Decimal(value) / 100).quantize(Decimal('.01')))


def allocate(amount, weights, previous):
    """Capped whole-cent shares; residuals go to the largest cumulative deficit.

    Input order is stable source-line ID order. Never withdraw a cent from a
    previous receipt. At full settlement the source capacities are exact.
    """
    total = sum(weights)
    capacity = [weight - used for weight, used in zip(weights, previous)]
    if total <= 0 or amount < 0 or min(capacity) < 0 or min(previous) < 0 or amount > sum(capacity):
        raise ValueError('Allocation exceeds source capacity')
    result = [min(limit, amount * weight // total) for weight, limit in zip(weights, capacity)]
    remaining = amount - sum(result)
    target = sum(previous) + amount
    while remaining:
        candidates = [i for i in range(len(weights)) if result[i] < capacity[i]]
        i = max(candidates, key=lambda i: (target * weights[i] - (previous[i] + result[i]) * total, -i))
        result[i] += 1
        remaining -= 1
    return result


def cash_recognition(*, entity, start_date, end_date):
    entries = {entry.pk: entry for entry in JournalEntry.objects.filter(entity=entity)
               .prefetch_related('lines__account').order_by('date', 'pk')}
    reversals = defaultdict(list)
    for entry in entries.values():
        if entry.reversal_of_id:
            reversals[entry.reversal_of_id].append(entry)
    applications = list(PaymentApplication.objects.filter(
        Q(payment__entity=entity) | Q(invoice__entity=entity) | Q(bill__entity=entity)
    ).select_related('payment__account', 'invoice__customer', 'bill__vendor')
        .prefetch_related('invoice__lines__account', 'bill__lines__account'))
    payment_totals = defaultdict(int)
    invalid_payments = set()
    for app in applications:
        settlement = entries.get(app.journal_entry_id)
        if (settlement.date if settlement else app.payment.payment_date) > end_date:
            continue
        try:
            payment_totals[app.payment_id] += cents(app.applied_amount)
            if payment_totals[app.payment_id] > cents(app.payment.amount):
                invalid_payments.add(app.payment_id)
        except ValueError:
            invalid_payments.add(app.payment_id)
    refunds = defaultdict(list)
    for returned in PaymentRefund.objects.filter(entity=entity).order_by('refund_date', 'pk'):
        refunds[returned.application_id].append(returned)
    evidence = defaultdict(set)
    claimed = {app.journal_entry_id for app in applications if app.journal_entry_id}
    for group in refunds.values():
        claimed.update(item.journal_entry_id for item in group)
    for audit in AuditLog.objects.filter(action__in=[
        'invoice_posted', 'bill_posted', 'customer_credit_issued', 'vendor_credit_issued'
    ]):
        entry_id = audit.metadata.get('journal_entry_id')
        if isinstance(entry_id, int) and entry_id in entries:
            evidence[(audit.record_type, audit.record_id)].add(entry_id)
            claimed.add(entry_id)
    claimed.update(entry.pk for entry in entries.values() if entry.reversal_of_id in claimed)
    rows, reviews = [], {}
    control_ids = set(Customer.objects.filter(entity=entity).values_list('default_ar_account_id', flat=True))
    control_ids.update(Vendor.objects.filter(entity=entity).values_list('default_ap_account_id', flat=True))

    def issue(code, *, application=None, entry=None, account=None):
        item = {'code': code}
        if application is not None:
            item['application_id'] = application.pk
        if entry is not None:
            item['journal_entry_id'] = entry.pk
        if account is not None:
            item['account_code'] = account.account_code
        reviews[tuple(sorted(item.items()))] = item

    def valid(entry):
        if entry is None or entry.entity_id != entity.pk or entry.status not in {'posted', 'reversed'}:
            return False
        lines = list(entry.lines.all())
        try:
            return (len(lines) >= 2 and all(line.account.entity_id == entity.pk and
                    line.side in {'debit', 'credit'} and cents(line.amount) > 0 for line in lines)
                    and sum(line.amount if line.side == 'debit' else -line.amount for line in lines) == 0)
        except ValueError:
            return False

    def signature(entry, *, flip=False, amount=None):
        return sorted((line.account_id, ('credit' if line.side == 'debit' else 'debit') if flip else line.side,
                       amount if amount is not None else line.amount) for line in entry.lines.all())

    def dated_reversals(entry, application=None):
        found = reversals[entry.pk]
        if entry.status == 'reversed' and len(found) != 1:
            issue('unverifiable_reversal', application=application, entry=entry)
            return []
        result = []
        for reverse in found:
            if reverse.date > end_date:
                continue
            if (entry.status != 'reversed' or not valid(reverse) or reverse.status != 'posted'
                    or reverse.date < entry.date or signature(reverse) != signature(entry, flip=True)):
                issue('unverifiable_reversal', application=application, entry=reverse)
            else:
                result.append(reverse)
        return result

    def emit(entry, vector, source_lines, *, kind, app=None, refund_id=None, recognized=True):
        if not recognized or not start_date <= entry.date <= end_date:
            return
        for line, amount in zip(source_lines, vector):
            if not amount or line.account.type not in PL:
                continue
            if app:
                source_side = 'credit' if app.invoice_id else 'debit'
                if source_side != line.account.normal_balance:
                    amount = -amount
            row = {'kind': kind, 'journal_entry_id': entry.pk, 'journal_entry_date': str(entry.date),
                   'recognition_date': str(entry.date), 'line_id': line.pk,
                   'line_description': getattr(line, 'line_description', getattr(line, 'description', '')),
                   'account_code': line.account.account_code, 'account_name': line.account.name,
                   'account_type': line.account.type, 'amount': money(amount), 'allocated_amount': money(amount)}
            if app:
                source_kind = 'invoice' if app.invoice_id else 'bill'
                doc = app.invoice or app.bill
                row.update({'source_type': source_kind, 'payment_id': app.payment_id,
                            'payment_date': str(app.payment.payment_date), 'application_id': app.pk,
                            'applied_amount': str(app.applied_amount), f'{source_kind}_id': doc.pk,
                            f'{source_kind}_number': getattr(doc, f'{source_kind}_number')})
            if refund_id is not None:
                row['refund_id'] = refund_id
            rows.append(row)

    documents, events = {}, []
    for app in applications:
        entry = entries.get(app.journal_entry_id)
        relevant = ((entry.date <= end_date or any(reverse.date <= end_date for reverse in reversals[entry.pk]))
                    if entry else app.payment.payment_date <= end_date)
        relevant = relevant or any(returned.refund_date <= end_date for returned in refunds[app.pk])
        if not relevant or app.payment.is_credit_adjustment:
            continue
        if bool(app.invoice_id) == bool(app.bill_id):
            issue('invalid_document_source', application=app)
            continue
        doc = app.invoice or app.bill
        kind = 'invoice' if app.invoice_id else 'bill'
        key = (kind, doc.pk)
        if (app.payment.entity_id != entity.pk or doc.entity_id != entity.pk or
                app.payment.source_type != kind or app.payment.source_id != doc.pk):
            issue('invalid_document_source', application=app)
            continue
        if not valid(entry) or entry.reversal_of_id:
            issue('unverifiable_settlement', application=app, entry=entry)
            continue
        if app.payment_id in invalid_payments:
            issue('inconsistent_payment_amount', application=app, entry=entry)
            continue
        source_lines = sorted(doc.lines.all(), key=lambda line: line.pk)
        source_ids = evidence[(type(doc).__name__, str(doc.pk))]
        source_entry = entries.get(next(iter(source_ids))) if len(source_ids) == 1 else None
        source_side = 'credit' if kind == 'invoice' else 'debit'
        controls = [line for line in source_entry.lines.all() if line.side != source_side] if source_entry else []
        try:
            weights = [cents(line.amount) for line in source_lines]
            expected = sorted((line.account_id, source_side, line.amount) for line in source_lines)
            source_ok = (bool(weights) and min(weights) > 0 and sum(weights) == cents(doc.total_amount)
                and doc.status in {'posted', 'partially_paid', 'paid'} and valid(source_entry)
                and (doc.customer if kind == 'invoice' else doc.vendor).entity_id == entity.pk
                and not source_entry.reversal_of_id and source_entry.date == doc.date and source_entry.date <= entry.date
                and len(controls) == 1 and controls[0].amount == doc.total_amount
                and signature(source_entry) == sorted(expected + [(controls[0].account_id, controls[0].side, controls[0].amount)])
                and all(line.account.entity_id == entity.pk for line in source_lines))
        except ValueError:
            source_ok = False
        if not source_ok:
            issue('unverifiable_document_posting', application=app)
            continue
        if dated_reversals(source_entry, app):
            issue('reversed_document_requires_review', application=app, entry=source_entry)
        funding_side = 'debit' if kind == 'invoice' else 'credit'
        if (app.payment.account_id == controls[0].account_id or signature(entry) != sorted([
                (app.payment.account_id, funding_side, app.applied_amount),
                (controls[0].account_id, source_side, app.applied_amount)])):
            issue('unverifiable_settlement', application=app, entry=entry)
            continue
        role = funding_role(app.payment.account)
        if role == 'unclassified':
            issue('unclassified_funding', application=app, account=app.payment.account)
        recognized = role in FUNDING
        documents.setdefault(key, {'lines': source_lines, 'weights': weights, 'used': [0] * len(weights)})
        events.append((entry, 'payment_application', app, None, key, recognized))
        for reverse in dated_reversals(entry, app):
            events.append((reverse, 'payment_reversal', app, None, key, recognized))
        for returned in refunds[app.pk]:
            refund_entry = entries.get(returned.journal_entry_id)
            if returned.refund_date > end_date:
                continue
            if (not valid(refund_entry) or refund_entry.reversal_of_id or refund_entry.date != returned.refund_date
                    or refund_entry.date < entry.date
                    or signature(refund_entry) != signature(entry, flip=True, amount=returned.amount)):
                issue('unverifiable_refund', application=app, entry=refund_entry)
                continue
            events.append((refund_entry, 'payment_refund', app, returned, key, recognized))
            for reverse in dated_reversals(refund_entry, app):
                events.append((reverse, 'refund_reversal', app, returned, key, recognized))

    allocations, refund_allocations, refunded = {}, {}, {}
    for entry, kind, app, returned, key, recognized in sorted(events, key=lambda event: (event[0].date, event[0].pk)):
        if entry.date > end_date:
            continue
        state = documents[key]
        try:
            if kind == 'payment_application':
                vector = allocate(cents(app.applied_amount), state['weights'], state['used'])
                allocations[app.pk] = vector
                refunded[app.pk] = [0] * len(vector)
            elif kind == 'payment_reversal':
                vector = [-value for value in allocations[app.pk]]
            elif kind == 'payment_refund':
                positive = allocate(cents(returned.amount), allocations[app.pk], refunded[app.pk])
                refund_allocations[returned.pk] = positive
                refunded[app.pk] = [a + b for a, b in zip(refunded[app.pk], positive)]
                vector = [-value for value in positive]
            else:
                vector = refund_allocations[returned.pk]
                refunded[app.pk] = [a - b for a, b in zip(refunded[app.pk], vector)]
        except (ValueError, KeyError):
            issue('inconsistent_settlement_allocation', application=app, entry=entry)
            continue
        state['used'] = [a + b for a, b in zip(state['used'], vector)]
        if any(value < 0 or value > limit for value, limit in zip(state['used'], state['weights'])):
            issue('inconsistent_settlement_allocation', application=app, entry=entry)
        emit(entry, vector, state['lines'], kind=kind, app=app,
             refund_id=returned.pk if returned else None, recognized=recognized)

    # Only unclaimed, unambiguous journals can supply direct cash recognition.
    for entry in entries.values():
        if entry.pk in claimed or not start_date <= entry.date <= end_date or entry.status == 'draft':
            continue
        lines = list(entry.lines.all())
        pl_lines = [line for line in lines if line.account.type in PL]
        if not pl_lines:
            if any(funding_role(line.account) in FUNDING for line in lines):
                if any(line.account_id in control_ids for line in lines):
                    issue('unattributed_control_settlement', entry=entry)
                for line in lines:
                    if line.account.type in {'asset', 'liability'} and funding_role(line.account) == 'unclassified':
                        issue('unclassified_funding', entry=entry, account=line.account)
            continue
        if not valid(entry):
            issue('invalid_direct_journal', entry=entry)
            continue
        unknown = [line for line in lines if line.account.type in {'asset', 'liability'} and funding_role(line.account) == 'unclassified']
        if unknown:
            for line in unknown:
                issue('unclassified_funding', entry=entry, account=line.account)
            continue
        funding = [line for line in lines if funding_role(line.account) in FUNDING]
        if not funding:
            continue
        if (len({line.side for line in funding}) != 1 or
                any(line.side == funding[0].side for line in lines if line not in funding)):
            issue('ambiguous_cash_journal', entry=entry)
            continue
        if entry.reversal_of_id:
            original = entries.get(entry.reversal_of_id)
            if not original or entry not in dated_reversals(original):
                issue('unverifiable_reversal', entry=entry)
                continue
        else:
            dated_reversals(entry)
        emit(entry, [cents(line.amount) * (1 if line.side == line.account.normal_balance else -1)
                     for line in pl_lines], pl_lines, kind='direct_cash_journal')

    return {'rows': sorted(rows, key=lambda row: (row['recognition_date'], row['journal_entry_id'], row['line_id'])),
            'complete': not reviews, 'review_items': sorted(reviews.values(), key=lambda item: str(sorted(item.items())))}
