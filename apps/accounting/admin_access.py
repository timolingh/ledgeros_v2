"""Audit access administration through the existing Django auth Admin."""
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin, GroupAdmin
from django.contrib.auth.models import Group
from django.db import transaction
from apps.accounting.services.audit import audit_success


def access_snapshot(obj):
    if not obj.pk:
        return None
    current = type(obj).objects.filter(pk=obj.pk).first()
    if current is None:
        return None
    if isinstance(current, Group):
        return {'name': current.name, 'permissions': list(current.permissions.order_by('pk').values_list('pk', flat=True))}
    return {'is_active': current.is_active, 'is_staff': current.is_staff, 'is_superuser': current.is_superuser,
            'groups': list(current.groups.order_by('pk').values_list('pk', flat=True)),
            'permissions': list(current.user_permissions.order_by('pk').values_list('pk', flat=True))}


class AccessAuditMixin:
    def save_model(self, request, obj, form, change):
        request.access_before = access_snapshot(obj)
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        before = getattr(request, 'access_before', None)
        after = access_snapshot(form.instance)
        if before != after:
            audit_success(action='access_configuration_changed', record=form.instance, user=request.user,
                          source='admin', metadata={'before': before, 'after': after})

    @transaction.atomic
    def delete_model(self, request, obj):
        audit_success(action='access_configuration_deleted', record=obj, user=request.user,
                      source='admin', metadata={'before': access_snapshot(obj), 'after': None})
        super().delete_model(request, obj)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        for obj in queryset:
            self.delete_model(request, obj)


admin.site.unregister(get_user_model())
admin.site.unregister(Group)
@admin.register(get_user_model())
class AuditedUserAdmin(AccessAuditMixin, UserAdmin):
    pass


@admin.register(Group)
class AuditedGroupAdmin(AccessAuditMixin, GroupAdmin):
    pass
