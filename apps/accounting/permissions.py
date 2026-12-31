"""One human accounting role, shared by Django Admin and the core API."""
from rest_framework.permissions import BasePermission

OPERATOR_GROUP = 'Accounting Operator'


def is_accounting_operator(user):
    return bool(getattr(user, 'is_authenticated', False) and getattr(user, 'is_active', False)
                and (getattr(user, 'is_superuser', False) or
                     (getattr(user, 'is_staff', False) and user.groups.filter(name=OPERATOR_GROUP).exists())))


class IsAccountingOperator(BasePermission):
    message = 'Accounting Operator access is required.'

    def has_permission(self, request, view):
        allowed = is_accounting_operator(request.user)
        if not allowed:
            request._request.audit_failure_reason = 'operator_access_denied'
        return allowed


class AccountingAdminMixin:
    def has_module_permission(self, request):
        return is_accounting_operator(request.user)

    def has_view_permission(self, request, obj=None):
        return is_accounting_operator(request.user)

    def has_add_permission(self, request):
        return is_accounting_operator(request.user)

    def has_change_permission(self, request, obj=None):
        return is_accounting_operator(request.user)

    def has_delete_permission(self, request, obj=None):
        return is_accounting_operator(request.user)

    def delete_model(self, request, obj):
        from apps.accounting.services.audit import delete_accounting_record
        delete_accounting_record(record=obj, user=request.user)

    def delete_queryset(self, request, queryset):
        from django.db import transaction
        with transaction.atomic():
            for obj in queryset:
                self.delete_model(request, obj)
