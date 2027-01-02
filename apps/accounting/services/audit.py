"""Domain success records are transactional; boundary rejection records are best effort."""
from contextvars import ContextVar
from contextlib import contextmanager
import logging

from django.contrib.auth import get_user_model
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
import json

from apps.accounting.models import AuditLog

request_context = ContextVar('accounting_audit_request', default=None)
client_context = ContextVar('accounting_audit_client', default=None)
logger = logging.getLogger('ledgeros.audit')
SECRET_KEYS = {'password', 'secret', 'signature', 'authorization', 'headers', 'body', 'request_payload', 'nonce', 'api_key'}


def clean_metadata(value):
    if isinstance(value, dict):
        return {str(k): clean_metadata(v) for k, v in value.items()
                if not any(word in str(k).lower() for word in SECRET_KEYS)}
    if isinstance(value, (list, tuple)):
        return [clean_metadata(v) for v in value]
    return value


def snapshot(record, fields):
    if record is None or not record.pk:
        return None
    current = type(record).objects.filter(pk=record.pk).values(*fields).first()
    return json.loads(json.dumps(current, cls=DjangoJSONEncoder)) if current is not None else None


@contextmanager
def audit_client(client_id):
    token = client_context.set(client_id)
    try:
        yield
    finally:
        client_context.reset(token)


def audit_success(*, action: str, record, user=None, source: str = 'system', metadata: dict | None = None) -> AuditLog:
    request = request_context.get()
    principal = getattr(request, 'user', None)
    user = user if user is not None else principal
    client_id = client_context.get() or getattr(principal, 'client_id', None)
    values = dict(metadata or {})
    if client_id:
        values['client_id'] = client_id
    if request is not None:
        values['route'] = getattr(getattr(request, 'resolver_match', None), 'view_name', '')
        if source in ('manual', 'system'):
            source = 'admin' if request.path.startswith('/admin/') else 'api'
    return AuditLog.objects.create(action=action, record_type=record.__class__.__name__, record_id=str(record.pk),
        user=user if isinstance(user, get_user_model()) and user.pk else None,
        source=source, metadata=clean_metadata(values))


def audit_failure(*, action, record_type, record_id, source, metadata, user=None):
    try:
        # A savepoint keeps a failed logging INSERT from poisoning a caller's transaction.
        with transaction.atomic():
            AuditLog.objects.create(action=action, record_type=record_type, record_id=str(record_id)[:64],
                source=source, user=user if isinstance(user, get_user_model()) and user.pk else None,
                metadata=clean_metadata(metadata))
    except Exception:
        # Never emit exception text, headers, submitted fields or credentials.
        logger.error('Security audit record could not be persisted (action=%s).', action)


@transaction.atomic
def delete_accounting_record(*, record, user, source='admin'):
    record = type(record).objects.select_for_update().get(pk=record.pk)
    fields = [field for field in ('name', 'account_code', 'status', 'date', 'type') if hasattr(record, field)]
    audit_success(action='record_deleted', record=record, user=user, source=source,
                  metadata={'before': snapshot(record, fields) if fields else {}, 'after': None})
    record.delete()
