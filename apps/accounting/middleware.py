from django.core.exceptions import ValidationError
from django.http import HttpResponseForbidden

from apps.accounting.permissions import is_accounting_operator
from apps.accounting.services.audit import audit_failure, request_context


class AccountingAuditMiddleware:
    """Emit rejections after the view's transaction/savepoints have unwound."""
    def __init__(self, get_response):
        self.get_response = get_response

    def process_exception(self, request, exception):
        if isinstance(exception, ValidationError):
            request.audit_failure_reason = 'validation_failed'

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.path.startswith('/admin/accounting/') and not is_accounting_operator(request.user):
            request.audit_failure_reason = 'operator_access_denied'
            return HttpResponseForbidden('Accounting Operator access is required.')

    def __call__(self, request):
        token = request_context.set(request)
        try:
            response = self.get_response(request)
            reason = getattr(request, 'audit_failure_reason', None)
            write = request.method not in ('GET', 'HEAD', 'OPTIONS')
            accounting = request.path.startswith(('/api/v1/', '/admin/accounting/', '/admin/auth/'))
            context = getattr(response, 'context_data', None) or {}
            adminform = context.get('adminform')
            form_invalid = bool(adminform and (adminform.form.errors or any(
                inline.formset.errors or inline.formset.non_form_errors() for inline in context.get('inline_admin_formsets', []))))
            login_form = context.get('form') if request.path == '/admin/login/' else None
            if write and login_form is not None and login_form.errors:
                reason = reason or 'login_rejected'
                request.audit_claimed_username = request.POST.get('username', '')[:64]
            if not reason and accounting:
                if response.status_code in (401, 403):
                    reason = 'access_denied'
                elif write and (response.status_code >= 400 or form_invalid):
                    reason = 'validation_failed' if response.status_code < 500 else 'write_failed'
            if reason:
                principal = getattr(request, 'user', None)
                client_id = getattr(principal, 'client_id', None)
                metadata = {'reason': reason, 'method': request.method, 'status': response.status_code,
                            'route': getattr(getattr(request, 'resolver_match', None), 'view_name', '')}
                if client_id:
                    metadata['client_id'] = client_id
                elif request.headers.get('X-LedgerOS-Client-Id'):
                    metadata['claimed_client_id'] = request.headers['X-LedgerOS-Client-Id'][:64]
                login = getattr(request, 'audit_claimed_username', None)
                if login is not None:
                    metadata['claimed_username'] = login
                auth_failure = getattr(request, 'audit_auth_failure', False)
                action = 'django_login_failed' if login is not None else ('api_auth_failed' if auth_failure else
                         ('accounting_access_denied' if response.status_code in (401, 403) else 'accounting_write_rejected'))
                match = getattr(request, 'resolver_match', None)
                identifiers = getattr(match, 'kwargs', {}) or {}
                record_id = identifiers.get('pk') or identifiers.get('object_id', '')
                audit_failure(action=action, record_type='Request', record_id=record_id or 'unknown',
                              source='admin' if request.path.startswith('/admin/') else 'api',
                              metadata=metadata, user=principal)
            return response
        finally:
            request_context.reset(token)
