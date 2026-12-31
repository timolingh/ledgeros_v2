"""Approved operator, HMAC, registry and audit policy (#30/#31/#33/#45)."""
from datetime import date
from io import StringIO
from unittest.mock import patch
import json

import pytest
import yaml
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import transaction
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountingPeriod, AuditLog
from apps.accounting.services.api_ingestion import load_api_client_configs
from apps.accounting.services.writes import save_account, save_accounting_period
from .test_api_ingestion import api_ingestion_ready, _signed_headers

pytestmark = pytest.mark.django_db


def operator(name='operator'):
    user = get_user_model().objects.create_user(username=name, password='test-password', is_staff=True)
    user.groups.add(Group.objects.get_or_create(name='Accounting Operator')[0])
    return user


@pytest.mark.parametrize('kind,allowed', [('ordinary', False), ('staff', False), ('operator', True), ('inactive', False), ('superuser', True)])
def test_operator_rule_covers_api_and_admin(kind, allowed):
    user = operator() if kind in ('operator', 'inactive') else get_user_model().objects.create_user(username=kind, is_staff=kind in ('staff', 'superuser'), is_superuser=kind == 'superuser')
    if kind == 'inactive':
        user.is_active = False
        user.save()
    client = APIClient()
    client.force_authenticate(user=user)
    before = Account.objects.count()
    result = client.post('/api/v1/accounts/', {'account_code': '1234', 'name': 'Test', 'type': 'asset', 'normal_balance': 'debit'}, format='json')
    assert (result.status_code == 201) == allowed
    assert Account.objects.count() == before + int(allowed)
    for path in ('accounts', 'periods', 'journal-entries', 'reports', 'tax-codes', 'audit-logs', 'entities'):
        response = client.get(f'/api/v1/{path}/')
        assert (response.status_code == 200) == allowed
    client.force_authenticate(user=None)
    client.force_login(user)
    result = client.get('/admin/accounting/account/')
    assert (result.status_code == 200) == allowed


def test_account_and_period_audit_persisted_before_values_and_rollback():
    user = operator()
    account = save_account(account_code='1234', name='Before', type='asset', normal_balance='debit', user=user, source='api')
    account.name = 'Already changed by form'
    save_account(account=account, account_code='1234', name='After', type='asset', normal_balance='debit', user=user, source='admin')
    audit = AuditLog.objects.get(action='account_updated')
    assert audit.user == user
    assert audit.metadata['before']['name'] == 'Before'
    assert audit.metadata['after']['name'] == 'After'
    with patch('apps.accounting.services.audit.AuditLog.objects.create', side_effect=RuntimeError('audit unavailable')):
        with pytest.raises(RuntimeError):
            save_account(account=account, account_code='1234', name='Must rollback', type='asset', normal_balance='debit')
    account.refresh_from_db()
    assert account.name == 'After'
    before = AccountingPeriod.objects.count()
    with patch('apps.accounting.services.audit.AuditLog.objects.create', side_effect=RuntimeError('audit unavailable')):
        with pytest.raises(RuntimeError):
            save_accounting_period(start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
    assert AccountingPeriod.objects.count() == before
    period = save_accounting_period(start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), name='Before', user=user)
    period.name = 'Form value'
    save_accounting_period(period=period, start_date=period.start_date, end_date=period.end_date, name='After', user=user, source='api')
    audit = AuditLog.objects.get(action='period_updated')
    assert audit.metadata['before']['name'] == 'Before'
    assert audit.metadata['after']['name'] == 'After'
    assert audit.user == user and audit.source == 'api'


def test_admin_period_creation_and_actor_readback():
    client = APIClient()
    user = operator()
    client.force_login(user)
    response = client.post('/admin/accounting/accountingperiod/add/', {'name': 'FY', 'start_date': '2026-01-01', 'end_date': '2026-12-31', '_save': 'Save'})
    assert response.status_code == 302
    audit = AuditLog.objects.get(action='period_created')
    assert audit.user == user and audit.source == 'admin'
    result = client.get('/api/v1/audit-logs/').json()
    rows = result.get('results', []) if isinstance(result, dict) else result
    assert next(row for row in rows if row['id'] == audit.pk)['user'] == user.pk
    assert client.post(f'/api/v1/audit-logs/{audit.pk}/', {}).status_code == 405


@pytest.mark.parametrize('path,method', [('/api/v1/customers/', 'post'), ('/api/v1/bank-accounts/', 'get')])
def test_key_only_accounting_requests_fail_even_when_configured(api_ingestion_ready, monkeypatch, path, method):
    from pathlib import Path
    import os
    config_path = Path(os.environ['LEDGEROS_API_CLIENTS_CONFIG'])
    data = yaml.safe_load(config_path.read_text())
    data['api_clients'][0]['api_key_env'] = 'LEGACY_TEST_KEY'
    config_path.write_text(yaml.safe_dump(data))
    monkeypatch.setenv('LEGACY_TEST_KEY', 'must-not-be-recorded')
    response = getattr(APIClient(), method)(path, {}, format='json', HTTP_X_LEDGEROS_CLIENT_ID='api_full', HTTP_X_LEDGEROS_API_KEY='must-not-be-recorded')
    assert response.status_code in (401, 403)
    audit = AuditLog.objects.latest('id')
    assert audit.action == 'api_auth_failed'
    assert audit.metadata['claimed_client_id'] == 'api_full'
    assert 'must-not-be-recorded' not in json.dumps(audit.metadata)


def test_scoped_denial_and_validation_failure_are_audited(api_ingestion_ready):
    client = APIClient()
    path = '/api/v1/customers/'
    headers = _signed_headers(client_id='api_invoice_only', secret='invoice-secret', path=path, payload={}, idempotency_key='denied')
    response = client.post(path, {}, format='json', **headers)
    assert response.status_code == 403
    audit = AuditLog.objects.latest('id')
    assert audit.metadata['client_id'] == 'api_invoice_only'
    assert audit.metadata['reason'] == 'scope_denied'
    headers = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload={}, idempotency_key='invalid')
    assert client.post(path, {}, format='json', **headers).status_code == 400
    assert AuditLog.objects.latest('id').action == 'accounting_write_rejected'


def test_failed_write_rolls_back_success_audit_and_records_rejection():
    client = APIClient()
    client.force_authenticate(user=operator())
    with patch('apps.accounting.api.serializers.save_account') as save:
        def reject(**kwargs):
            with transaction.atomic():
                save_account(account_code='9000', name='Rollback', type='asset', normal_balance='debit')
                raise ValidationError('unsafe raw message SECRET')
        save.side_effect = reject
        result = client.post('/api/v1/accounts/', {'account_code': '9000', 'name': 'Rollback', 'type': 'asset', 'normal_balance': 'debit'}, format='json')
    assert result.status_code == 400
    assert not Account.objects.filter(account_code='9000').exists()
    assert not AuditLog.objects.filter(action='account_created').exists()
    audit = AuditLog.objects.latest('id')
    assert audit.action == 'accounting_write_rejected'
    assert 'SECRET' not in json.dumps(audit.metadata)


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.setenv('TEST_CLIENT_SECRET', 'private-secret-sentinel')
    path = tmp_path / 'clients.yml'
    data = {'api_clients': [{'client_id': 'test', 'enabled': True, 'secret_env': 'TEST_CLIENT_SECRET', 'scopes': ['customers'], 'allowed_event_types': ['customer.upsert_requested']}]}
    return path, data


@pytest.mark.parametrize('key,value', [('enabled', 'false'), ('enabled', 1), ('client_id', 123), ('secret_env', 'not a variable'), ('scopes', ['unknown']), ('scopes', []), ('scopes', [1]), ('allowed_event_types', ['unknown']), ('allowed_event_types', []), ('secret', 'private-secret-sentinel')])
def test_registry_rejects_invalid_types_and_vocabulary(registry, key, value):
    path, data = registry
    data['api_clients'][0][key] = value
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValidationError) as exc:
        load_api_client_configs(path)
    assert 'private-secret-sentinel' not in str(exc.value)


def test_registry_duplicates_malformed_yaml_and_explicit_command(registry):
    path, data = registry
    for text in ('api_clients: [SECRET: [', 'api_clients: []', 'api_clients: []\napi_clients: []', yaml.safe_dump({'api_clients': data['api_clients'] * 2})):
        path.write_text(text)
        with pytest.raises(ValidationError) as exc:
            load_api_client_configs(path)
        assert 'SECRET' not in str(exc.value)
    path.write_text(yaml.safe_dump(data))
    output = StringIO()
    call_command('validate_api_clients', str(path), stdout=output)
    assert '1' in output.getvalue() and 'private-secret-sentinel' not in output.getvalue()


def test_nonstaff_superuser_qualifies_and_operator_cannot_manage_access():
    client = APIClient()
    user = get_user_model().objects.create_user(username='super', is_superuser=True, is_staff=False)
    client.force_login(user)
    assert client.get('/admin/accounting/account/').status_code == 200
    client.force_login(operator())
    assert client.get('/admin/auth/user/').status_code == 403
    assert client.get('/admin/auth/group/').status_code == 403


def test_membership_removal_denies_existing_session_and_reads_are_not_audited():
    client = APIClient()
    user = operator()
    client.force_login(user)
    before = AuditLog.objects.count()
    assert client.get('/api/v1/accounts/').status_code == 200
    assert client.get('/admin/accounting/account/').status_code == 200
    assert AuditLog.objects.count() == before
    user.groups.clear()
    assert client.get('/api/v1/accounts/').status_code == 403
    assert client.get('/admin/accounting/account/').status_code == 403


def test_audit_storage_failure_keeps_denial_and_emits_safe_operational_error(caplog):
    client = APIClient()
    with patch('apps.accounting.services.audit.AuditLog.objects.create', side_effect=RuntimeError('SECRET-in-exception')):
        response = client.post('/api/v1/accounts/', {}, format='json')
    assert response.status_code in (401, 403)
    assert 'could not be persisted' in caplog.text
    assert 'SECRET-in-exception' not in caplog.text
    assert not Account.objects.exists()


@pytest.mark.parametrize('bad', ['stale', 'invalid_timestamp', 'missing', 'signature', 'unicode_signature', 'invalid_json'])
def test_hmac_failures_have_safe_reason_and_claimed_identity(api_ingestion_ready, bad):
    import time
    path = '/api/v1/customers/'
    headers = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload={}, idempotency_key='bad')
    payload = '{}'
    if bad == 'stale':
        headers['HTTP_X_LEDGEROS_TIMESTAMP'] = str(int(time.time()) - 1000)
    elif bad == 'invalid_timestamp':
        headers['HTTP_X_LEDGEROS_TIMESTAMP'] = '9999999999999999999999999999'
    elif bad == 'missing':
        headers.pop('HTTP_X_LEDGEROS_NONCE')
    elif bad == 'signature':
        headers['HTTP_X_LEDGEROS_SIGNATURE'] = 'private-signature-sentinel'
    elif bad == 'unicode_signature':
        headers['HTTP_X_LEDGEROS_SIGNATURE'] = 'é' * 64
    else:
        payload = 'invalid JSON private-body-sentinel'
    response = APIClient().post(path, payload, content_type='application/json', **headers)
    assert response.status_code in (401, 403)
    audit = AuditLog.objects.latest('id')
    assert audit.action == 'api_auth_failed'
    assert audit.user is None
    assert audit.metadata['claimed_client_id'] == 'api_full'
    assert 'client_id' not in audit.metadata
    text = json.dumps(audit.metadata)
    for secret in ('full-secret', 'private-signature-sentinel', 'private-body-sentinel'):
        assert secret not in text


def test_hmac_success_replay_does_not_duplicate_audit(api_ingestion_ready):
    client = APIClient()
    path = '/api/v1/customers/'
    payload = {'customer_code': 'AUDIT-CUSTOMER', 'name': 'Audit Customer', 'default_ar_account_code': '1100'}
    headers = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload=payload, idempotency_key='once', nonce='first')
    headers['HTTP_X_LEDGEROS_API_KEY'] = 'irrelevant-legacy-key'
    assert client.post(path, payload, format='json', **headers).status_code == 201
    before = AuditLog.objects.count()
    headers = _signed_headers(client_id='api_full', secret='full-secret', path=path, payload=payload, idempotency_key='once', nonce='second')
    assert client.post(path, payload, format='json', **headers).status_code == 201
    assert AuditLog.objects.count() == before
    audit = AuditLog.objects.get(action='customer_created', metadata__client_id='api_full')
    assert audit.metadata['after']['customer_code'] == 'AUDIT-CUSTOMER'
    assert audit.user is None


def test_admin_invalid_form_is_audited_without_submitted_values():
    client = APIClient()
    client.force_login(operator())
    response = client.post('/admin/accounting/account/add/', {'account_code': '', 'name': 'private-body-sentinel'})
    assert response.status_code == 200
    audit = AuditLog.objects.latest('id')
    assert audit.action == 'accounting_write_rejected'
    assert 'private-body-sentinel' not in json.dumps(audit.metadata)


def test_access_membership_changes_have_actor_before_after_and_rollback(admin_client, admin_user):
    user = get_user_model().objects.create_user(username='new-operator', is_staff=True)
    group = Group.objects.get_or_create(name='Accounting Operator')[0]
    payload = {'username': user.username, 'is_active': 'on', 'is_staff': 'on', 'groups': [str(group.pk)],
               'date_joined_0': '2026-12-30', 'date_joined_1': '12:00:00', '_save': 'Save'}
    path = f'/admin/auth/user/{user.pk}/change/'
    result = admin_client.post(path, payload)
    assert result.status_code == 302
    audit = AuditLog.objects.get(action='access_configuration_changed', record_id=str(user.pk))
    assert audit.user == admin_user
    assert audit.metadata['before']['groups'] == []
    assert audit.metadata['after']['groups'] == [group.pk]
    payload['groups'] = []
    with patch('apps.accounting.services.audit.AuditLog.objects.create', side_effect=RuntimeError('audit unavailable')):
        with pytest.raises(RuntimeError):
            admin_client.post(path, payload)
    assert user.groups.filter(pk=group.pk).exists()


def test_disabled_client_cannot_authenticate(api_ingestion_ready):
    import os
    from pathlib import Path
    config = Path(os.environ['LEDGEROS_API_CLIENTS_CONFIG'])
    data = yaml.safe_load(config.read_text())
    data['api_clients'][0]['enabled'] = False
    config.write_text(yaml.safe_dump(data))
    path = '/api/v1/bank-accounts/'
    headers = _signed_headers(client_id='api_full', secret='full-secret', path=path, method='GET')
    assert APIClient().get(path, **headers).status_code in (401, 403)
    assert AuditLog.objects.latest('id').metadata['reason'] == 'disabled_client'


@pytest.mark.parametrize('staff', [False, True])
def test_group_without_staff_or_model_permissions_without_group_do_not_qualify(staff):
    from django.contrib.auth.models import Permission
    user = get_user_model().objects.create_user(username='limited', is_staff=staff)
    if staff:
        user.user_permissions.set(Permission.objects.filter(content_type__app_label='accounting'))
    else:
        user.groups.add(Group.objects.get_or_create(name='Accounting Operator')[0])
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.post('/api/v1/journal-entries/999/post/', {}, format='json').status_code == 403
    assert not AuditLog.objects.exclude(action='accounting_access_denied').exists()


def test_admin_rejected_login_and_nonstaff_superuser_login():
    client = APIClient()
    user = get_user_model().objects.create_user(username='login-user', password='private-password-sentinel')
    payload = {'username': user.username, 'password': 'private-password-sentinel', 'next': '/admin/'}
    assert client.post('/admin/login/', payload).status_code == 200
    audit = AuditLog.objects.get(action='django_login_failed')
    assert audit.metadata['claimed_username'] == user.username
    assert 'private-password-sentinel' not in json.dumps(audit.metadata)
    user.is_superuser = True
    user.save()
    assert client.post('/admin/login/', payload).status_code == 302
    assert client.get('/admin/accounting/account/').status_code == 200


@pytest.mark.parametrize('missing', ['client_id', 'enabled', 'secret_env', 'scopes', 'allowed_event_types'])
def test_registry_requires_every_field(registry, missing):
    path, data = registry
    del data['api_clients'][0][missing]
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValidationError):
        load_api_client_configs(path)


def test_registry_missing_file_or_environment_secret_fails_closed(registry, monkeypatch):
    path, data = registry
    with pytest.raises(ValidationError):
        load_api_client_configs(path)
    path.write_text(yaml.safe_dump(data))
    monkeypatch.delenv('TEST_CLIENT_SECRET')
    with pytest.raises(ValidationError, match='environment variable is missing'):
        load_api_client_configs(path)
