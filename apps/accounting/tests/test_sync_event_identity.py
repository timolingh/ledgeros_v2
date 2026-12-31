"""#34: one client-owned accounting result per shared source identity."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connections
from rest_framework.test import APIClient

from apps.accounting.models import Account, ApiRequestRecord, AuditLog, JournalEntry, SyncEventRecord
from apps.accounting.selectors.balances import account_balance
from apps.accounting.services.api_ingestion import submit_sync_event
from .test_api_ingestion import api_ingestion_ready, _signed_headers

pytestmark = pytest.mark.django_db(transaction=True)


def event_payload():
    return {
        'source_system': 'source', 'domain_event_type': 'receipt', 'external_id': 'receipt-1',
        'source_object_type': 'receipt', 'source_object_id': '1',
        'occurred_at': datetime(2026, 5, 17, 12, tzinfo=timezone.utc),
        'payload': {'accounting_entries': [
            {'account_code': '1000', 'direction': 'debit', 'amount': '125.00'},
            {'account_code': '4000', 'direction': 'credit', 'amount': '125.00'},
        ]},
    }


def submit(key='first', payload=None, client='api_full'):
    return submit_sync_event(client_id=client, idempotency_key=key, nonce=key, payload=payload or event_payload())


def test_new_keys_replay_original_result_without_posting_or_audit(api_ingestion_ready):
    first = submit()
    before = AuditLog.objects.count()
    assert submit('second') == first == submit('second')
    assert first[1]['sync_event']['status'] == 'processed'
    assert JournalEntry.objects.count() == 1
    assert ApiRequestRecord.objects.count() == 2
    assert AuditLog.objects.count() == before
    event = SyncEventRecord.objects.get()
    assert event.owner_client_id == 'api_full'
    assert event.journal_entry_id == first[1]['journal_entry']['id']
    assert account_balance(Account.objects.get(account_code='1000')) == Decimal('125.00')
    assert account_balance(Account.objects.get(account_code='4000')) == Decimal('125.00')


@pytest.mark.parametrize('key', ['first', 'new'])
def test_conflicting_payload_cannot_overwrite_result(api_ingestion_ready, key):
    original = submit()
    before = AuditLog.objects.count()
    changed = event_payload()
    changed['payload']['accounting_entries'][0]['amount'] = '150.00'
    with pytest.raises(ValidationError):
        submit(key, changed)
    assert SyncEventRecord.objects.get().response_payload == original[1]
    assert JournalEntry.objects.count() == ApiRequestRecord.objects.count() == 1
    assert AuditLog.objects.count() == before


def test_other_client_cannot_claim_source_but_has_own_operation_keys(api_ingestion_ready):
    submit()
    with pytest.raises(ValidationError):
        submit('other', client='other_client')
    different = event_payload()
    different['external_id'] = 'receipt-2'
    submit('first', different, client='other_client')
    assert JournalEntry.objects.count() == 2
    assert set(SyncEventRecord.objects.values_list('owner_client_id', flat=True)) == {'api_full', 'other_client'}


def test_metadata_only_event_replays_and_cannot_gain_accounting_entries(api_ingestion_ready):
    payload = event_payload()
    payload['payload'] = {'description': 'Informational'}
    first = submit(payload=payload)
    assert submit('second', payload) == first
    assert first[1]['sync_event']['status'] == 'received'
    with pytest.raises(ValidationError):
        submit('third')
    assert not JournalEntry.objects.exists()


@pytest.mark.parametrize('change', ['account', 'period'])
def test_replay_does_not_revalidate_for_a_new_posting(api_ingestion_ready, change):
    first = submit()
    if change == 'account':
        Account.objects.filter(account_code='1000').update(is_active=False)
    else:
        from apps.accounting.models import AccountingPeriod
        from apps.accounting.services.periods import change_period_status
        change_period_status(period=AccountingPeriod.objects.get(), status='closed')
    assert submit('second') == first
    assert JournalEntry.objects.count() == 1


def test_failed_posting_and_audit_roll_back_source_claim(api_ingestion_ready):
    before = AuditLog.objects.count()
    bad = event_payload()
    bad['payload']['accounting_entries'][0]['amount'] = '150.00'
    with pytest.raises(ValidationError):
        submit(payload=bad)
    with patch('apps.accounting.services.api_ingestion.audit_success', side_effect=RuntimeError('failure')):
        with pytest.raises(RuntimeError):
            submit()
    assert not SyncEventRecord.objects.exists()
    assert not ApiRequestRecord.objects.exists()
    assert not JournalEntry.objects.exists()
    assert AuditLog.objects.count() == before
    assert submit()[0] == 201


@pytest.mark.parametrize('same_key', [False, True])
def test_concurrent_retries_create_one_result(api_ingestion_ready, same_key):
    barrier = Barrier(2)
    def request(key):
        close_old_connections()
        try:
            barrier.wait(timeout=5)
            return submit(key)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request, 'first' if same_key else str(i)) for i in range(2)]
        results = [f.result(timeout=20) for f in futures]
    assert results[0] == results[1]
    assert JournalEntry.objects.count() == SyncEventRecord.objects.count() == 1
    assert AuditLog.objects.filter(action='api_sync.event_received_submitted').count() == 1


@pytest.mark.parametrize('conflict', ['content', 'owner'])
def test_concurrent_conflicting_claims_have_one_winner(api_ingestion_ready, conflict):
    barrier = Barrier(2)
    def request(index):
        close_old_connections()
        try:
            payload = event_payload()
            client = 'api_full'
            if index:
                if conflict == 'content':
                    payload['payload']['description'] = 'Different content'
                else:
                    client = 'other_client'
            barrier.wait(timeout=5)
            try:
                return submit(str(index), payload, client)[0]
            except ValidationError:
                return 400
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request, i) for i in range(2)]
        assert sorted(f.result(timeout=20) for f in futures) == [201, 400]
    assert JournalEntry.objects.count() == ApiRequestRecord.objects.count() == SyncEventRecord.objects.count() == 1
    assert AuditLog.objects.filter(action='api_sync.event_received_submitted').count() == 1


def test_review_required_event_blocks_even_original_key(api_ingestion_ready):
    submit()
    SyncEventRecord.objects.update(requires_review=True)
    for key in ['first', 'new']:
        with pytest.raises(ValidationError, match='review'):
            submit(key)
    assert JournalEntry.objects.count() == ApiRequestRecord.objects.count() == 1


def test_http_retries_and_permission_denial(api_ingestion_ready):
    path = '/api/v1/sync-events/'
    payload = event_payload()
    payload['occurred_at'] = payload['occurred_at'].isoformat()
    def request(key, client='api_full', secret='full-secret'):
        signed = _signed_headers(client_id=client, secret=secret, path=path, payload=payload, idempotency_key=key)
        return APIClient().post(path, payload, format='json', **signed)
    assert request('denied', 'api_invoice_only', 'invoice-secret').status_code == 403
    assert not SyncEventRecord.objects.exists()
    first = request('first')
    second = request('second')
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert first.json()['sync_event']['status'] == 'processed'
    assert JournalEntry.objects.count() == 1


def test_retry_key_cannot_be_reassigned_to_another_source(api_ingestion_ready):
    submit()
    submit('alias')
    different = event_payload()
    different['external_id'] = 'receipt-2'
    with pytest.raises(ValidationError):
        submit('alias', different)
    assert SyncEventRecord.objects.count() == JournalEntry.objects.count() == 1


def test_migration_preserves_history_and_holds_ambiguous_events(api_ingestion_ready):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    results = {}
    for name in ['good', 'duplicate', 'mixed', 'orphan', 'bad_hash', 'metadata']:
        payload = event_payload()
        payload['external_id'] = name
        if name == 'metadata':
            payload['payload'] = {'description': 'Information only'}
        results[name] = submit(name, payload)[1]
    journal_snapshot = list(JournalEntry.objects.order_by('pk').values())
    audit_snapshot = list(AuditLog.objects.order_by('pk').values())
    old = [('accounting', '0013_api_request_nonce')]
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    MigrationExecutor(connection).migrate(old)
    try:
        apps = MigrationExecutor(connection).loader.project_state(old).apps
        Event = apps.get_model('accounting', 'SyncEventRecord')
        Request = apps.get_model('accounting', 'ApiRequestRecord')
        # Reproduce the historical stale response status without changing journals.
        for event in Event.objects.all():
            response = deepcopy(event.response_payload)
            response['sync_event']['status'] = 'received'
            Event.objects.filter(pk=event.pk).update(response_payload=response)
            Request.objects.filter(domain_object_id=str(event.pk)).update(response_payload=response)
        for name in ['duplicate', 'mixed']:
            event_id = results[name]['sync_event']['id']
            original = Request.objects.get(domain_object_id=str(event_id))
            original.pk = None
            original.idempotency_key = name + '-again'
            original.nonce = name + '-again'
            if name == 'duplicate':
                original.journal_entry_id = str(results['good']['journal_entry']['id'])
            else:
                original.client_id = 'another_client'
            original.save()
        Request.objects.filter(domain_object_id=str(results['orphan']['sync_event']['id'])).delete()
        Request.objects.filter(domain_object_id=str(results['bad_hash']['sync_event']['id'])).update(request_hash='x' * 64)
        request_snapshot = list(Request.objects.order_by('pk').values())
        ambiguous_snapshot = list(Event.objects.exclude(external_id__in=['good', 'metadata']).order_by('pk').values())
    finally:
        MigrationExecutor(connection).migrate(latest)
    assert list(JournalEntry.objects.order_by('pk').values()) == journal_snapshot
    assert list(AuditLog.objects.order_by('pk').values()) == audit_snapshot
    assert list(ApiRequestRecord.objects.order_by('pk').values()) == request_snapshot
    assert set(SyncEventRecord.objects.filter(requires_review=True).values_list('external_id', flat=True)) == {'duplicate', 'mixed', 'orphan', 'bad_hash'}
    for original in ambiguous_snapshot:
        migrated = SyncEventRecord.objects.values().get(pk=original['id'])
        assert all(migrated[key] == value for key, value in original.items())
    for name in ['good', 'metadata']:
        event = SyncEventRecord.objects.get(external_id=name)
        assert event.owner_client_id == 'api_full' and not event.requires_review
        payload = event_payload()
        payload['external_id'] = name
        if name == 'metadata':
            payload['payload'] = {'description': 'Information only'}
        assert submit(name, payload) == (201, results[name])
        assert submit(name + '-new', payload) == (201, results[name])
    for name in ['duplicate', 'mixed', 'orphan', 'bad_hash']:
        payload = event_payload()
        payload['external_id'] = name
        with pytest.raises(ValidationError, match='review'):
            submit(name, payload)
