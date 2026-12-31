from django.contrib.auth.signals import user_login_failed
from django.db.models.signals import post_migrate
from django.dispatch import receiver

from apps.accounting.services.audit import audit_failure


@receiver(post_migrate, dispatch_uid='accounting.operator_group')
def create_operator_group(sender, using, **kwargs):
    if sender.label == 'accounting':
        from django.contrib.auth.models import Group
        from apps.accounting.permissions import OPERATOR_GROUP
        Group.objects.using(using).get_or_create(name=OPERATOR_GROUP)


@receiver(user_login_failed, dispatch_uid='accounting.user_login_failed_audit')
def audit_failed_login(sender, credentials, request, **kwargs):
    username = str(credentials.get('username') or credentials.get('email') or credentials.get('login') or '')[:64] if isinstance(credentials, dict) else ''
    if request is not None:
        raw = getattr(request, '_request', request)
        raw.audit_claimed_username = username
        raw.audit_failure_reason = 'invalid_credentials'
        return
    audit_failure(action='django_login_failed', record_type='User', record_id=username or 'unknown',
                  source='django_auth', metadata={'path': '', 'reason': 'invalid_credentials', 'claimed_username': username})
