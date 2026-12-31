"""#32: authenticated attempts consume client-scoped nonces independently of accounting."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.db import close_old_connections, transaction, OperationalError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounting.models import ApiRequestNonce, ApiRequestRecord, AuditLog, Customer
from apps.accounting.services.nonces import reserve_api_nonce, NonceAlreadyUsed
from .test_api_ingestion import api_ingestion_ready, _signed_headers

pytestmark = pytest.mark.django_db(transaction=True)


def headers(path='/api/v1/bank-accounts/', **kwargs):
    return _signed_headers(client_id='api_full', secret='full-secret', path=path, method='GET', nonce='once', **kwargs)


def test_reads_consume_nonce_and_do_not_audit_success(api_ingestion_ready):
    client = APIClient()
    before = AuditLog.objects.count()
    signed = headers()
    assert client.get('/api/v1/bank-accounts/', **signed).status_code == 200
    assert AuditLog.objects.count() == before
    assert client.get('/api/v1/bank-accounts/', **signed).status_code == 403
    assert AuditLog.objects.latest('id').metadata['reason'] == 'nonce_reused'
    assert ApiRequestNonce.objects.count() == 1


def test_invalid_credentials_do_not_consume_nonce(api_ingestion_ready):
    signed = headers()
    wrong = signed | {'HTTP_X_LEDGEROS_SIGNATURE': '0' * 64}
    client = APIClient()
    assert client.get('/api/v1/bank-accounts/', **wrong).status_code == 403
    assert not ApiRequestNonce.objects.exists()
    assert client.get('/api/v1/bank-accounts/', **signed).status_code == 200


def test_scope_and_serializer_rejections_consume_nonce(api_ingestion_ready):
    path = '/api/v1/customers/'
    for client_id, secret, first_status in [('api_invoice_only', 'invoice-secret', 403), ('api_full', 'full-secret', 400)]:
        signed = _signed_headers(client_id=client_id, secret=secret, path=path, payload={}, nonce='same')
        client = APIClient()
        assert client.post(path, {}, format='json', **signed).status_code == first_status
        assert client.post(path, {}, format='json', **signed).status_code == 403
        assert AuditLog.objects.latest('id').metadata['reason'] == 'nonce_reused'
    assert ApiRequestNonce.objects.count() == 2  # Same nonce, independent clients.


def test_accounting_rollback_does_not_release_nonce(api_ingestion_ready):
    from django.core.exceptions import ValidationError
    from apps.accounting.api.views import CustomerUpsertView
    path = '/api/v1/customers/'
    payload = {'customer_code': 'ROLLBACK', 'name': 'Rollback', 'default_ar_account_code': '1100'}
    signed = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload=payload, nonce='rollback', idempotency_key='rollback')
    def fail(**kwargs):
        with transaction.atomic():
            Customer.objects.create(entity=api_ingestion_ready['entity'], customer_code='ROLLBACK', name='Rollback')
            raise ValidationError('Rejected')
    with patch.object(CustomerUpsertView, 'service_func', staticmethod(fail)):
        assert APIClient().post(path, payload, format='json', **signed).status_code == 400
    assert not Customer.objects.filter(customer_code='ROLLBACK').exists()
    assert ApiRequestNonce.objects.filter(nonce='rollback').exists()
    assert APIClient().post(path, payload, format='json', **signed).status_code == 403


def test_fresh_nonce_replays_operation_without_extra_success(api_ingestion_ready):
    path = '/api/v1/customers/'
    payload = {'customer_code': 'REPLAY', 'name': 'Replay', 'default_ar_account_code': '1100'}
    def signed(nonce):
        return _signed_headers(client_id='api_full', secret='full-secret', path=path, payload=payload, nonce=nonce, idempotency_key='operation')
    client = APIClient()
    first = client.post(path, payload, format='json', **signed('first'))
    assert first.status_code == 201
    before = AuditLog.objects.count()
    replay = client.post(path, payload, format='json', **signed('second'))
    assert replay.status_code == 201 and replay.json() == first.json()
    assert AuditLog.objects.count() == before and ApiRequestRecord.objects.count() == 1
    assert client.post(path, payload, format='json', **signed('second')).status_code == 403


def test_expiry_cleanup_and_client_scope():
    now = timezone.now()
    with patch('apps.accounting.services.nonces.timezone.now', return_value=now):
        reserve_api_nonce(client_id='one', nonce='n')
        reserve_api_nonce(client_id='two', nonce='n')
    assert ApiRequestNonce.objects.get(client_id='one').expires_at == now + timedelta(minutes=15)
    with patch('apps.accounting.services.nonces.timezone.now', return_value=now + timedelta(minutes=15)):
        reserve_api_nonce(client_id='one', nonce='n')
    with patch('apps.accounting.management.commands.purge_api_nonces.timezone.now', return_value=now + timedelta(minutes=15)):
        call_command('purge_api_nonces')
    assert list(ApiRequestNonce.objects.values_list('client_id', flat=True)) == ['one']


@pytest.mark.parametrize('expired', [False, True])
def test_concurrent_nonce_reservation_has_one_winner(expired):
    if expired:
        reserve_api_nonce(client_id='client', nonce='simultaneous')
        ApiRequestNonce.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    barrier = Barrier(2)
    def reserve():
        close_old_connections()
        try:
            barrier.wait(timeout=5)
            try:
                reserve_api_nonce(client_id='client', nonce='simultaneous')
                return 'accepted'
            except NonceAlreadyUsed:
                return 'rejected'
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reserve) for _ in range(2)]
        assert sorted(f.result(timeout=10) for f in futures) == ['accepted', 'rejected']
    assert ApiRequestNonce.objects.count() == 1


def test_nonce_store_failure_fails_closed(api_ingestion_ready):
    with patch('apps.accounting.api.authentication.reserve_api_nonce', side_effect=OperationalError('secret diagnostic')):
        response = APIClient().get('/api/v1/bank-accounts/', **headers())
    assert response.status_code == 403
    audit = AuditLog.objects.latest('id')
    assert audit.metadata['reason'] == 'nonce_store_unavailable'
    assert 'secret diagnostic' not in str(audit.metadata) + str(response.data)


def test_nested_transaction_cannot_accept_a_rollbackable_reservation():
    with transaction.atomic():
        with pytest.raises(RuntimeError):
            reserve_api_nonce(client_id='client', nonce='nested')
    assert not ApiRequestNonce.objects.exists()


def test_stale_signed_request_does_not_consume_nonce(api_ingestion_ready):
    import time
    with patch('apps.accounting.tests.test_api_ingestion.time.time', return_value=time.time() - 600):
        signed = headers()
    assert APIClient().get('/api/v1/bank-accounts/', **signed).status_code == 403
    assert not ApiRequestNonce.objects.exists()
    assert AuditLog.objects.latest('id').metadata['reason'] == 'stale_timestamp'


def test_expired_reservation_cannot_replay_old_signature_but_allows_new_request(api_ingestion_ready):
    now = timezone.now().replace(microsecond=0)
    path = '/api/v1/customers/'
    client = APIClient()
    def submit(key, code):
        payload = {'customer_code': code, 'name': code, 'default_ar_account_code': '1100'}
        signed = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload=payload, nonce='reusable', idempotency_key=key)
        return payload, signed, client.post(path, payload, format='json', **signed)
    with patch('django.utils.timezone.now', return_value=now), patch('apps.accounting.tests.test_api_ingestion.time.time', return_value=now.timestamp() + 300):
        payload, signed, first = submit('one', 'ONE')
    assert first.status_code == 201
    later = now + timedelta(minutes=15)
    with patch('django.utils.timezone.now', return_value=later), patch('apps.accounting.tests.test_api_ingestion.time.time', return_value=later.timestamp()):
        call_command('purge_api_nonces')
        assert not ApiRequestNonce.objects.exists()
        assert client.post(path, payload, format='json', **signed).status_code == 403
        assert not ApiRequestNonce.objects.exists()
        assert submit('two', 'TWO')[2].status_code == 201
    assert ApiRequestRecord.objects.filter(nonce='reusable').count() == 2


def test_server_error_rolls_back_accounting_but_retains_nonce(api_ingestion_ready):
    path = '/api/v1/customers/'
    payload = {'customer_code': 'ERROR', 'name': 'Error', 'default_ar_account_code': '1100'}
    signed = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload=payload, nonce='error', idempotency_key='error')
    client = APIClient(raise_request_exception=False)
    with patch('apps.accounting.services.api_ingestion.audit_success', side_effect=RuntimeError('Audit unavailable')):
        assert client.post(path, payload, format='json', **signed).status_code == 500
    assert not Customer.objects.filter(customer_code='ERROR').exists()
    assert not ApiRequestRecord.objects.exists()
    assert ApiRequestNonce.objects.filter(nonce='error').exists()
    assert client.post(path, payload, format='json', **signed).status_code == 403


def test_concurrent_signed_reads_have_one_winner(api_ingestion_ready):
    signed = headers()
    barrier = Barrier(2)
    def request():
        close_old_connections()
        try:
            barrier.wait(timeout=5)
            return APIClient().get('/api/v1/bank-accounts/', **signed).status_code
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request) for _ in range(2)]
        assert sorted(f.result(timeout=10) for f in futures) == [200, 403]


def test_migration_preserves_recent_nonces_and_request_history():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    old = [('accounting', '0012_bill_supplier_invoice_number')]
    new = [('accounting', '0013_api_request_nonce')]
    executor = MigrationExecutor(connection)
    executor.migrate(old)
    try:
        apps = executor.loader.project_state(old).apps
        entity = apps.get_model('accounting', 'Entity').objects.create(name='Migration', slug='migration')
        Request = apps.get_model('accounting', 'ApiRequestRecord')
        recent = Request.objects.create(entity=entity, client_id='client', event_type='test', idempotency_key='recent', nonce='recent', request_hash='a' * 64)
        expired = Request.objects.create(entity=entity, client_id='client', event_type='test', idempotency_key='expired', nonce='expired', request_hash='b' * 64)
        Request.objects.filter(pk=expired.pk).update(created_at=timezone.now() - timedelta(hours=1))
    finally:
        MigrationExecutor(connection).migrate(new)
    assert ApiRequestRecord.objects.filter(pk__in=[recent.pk, expired.pk]).count() == 2
    assert list(ApiRequestNonce.objects.values_list('nonce', flat=True)) == ['recent']
    assert ApiRequestNonce.objects.get().expires_at == recent.created_at + timedelta(minutes=15)
