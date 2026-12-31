from django.contrib.admin import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm


class OperatorAdminAuthenticationForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user):
        if user.is_active and user.is_superuser:
            return
        super().confirm_login_allowed(user)


class LedgerOSAdminSite(AdminSite):
    login_form = OperatorAdminAuthenticationForm

    def has_permission(self, request):
        user = request.user
        return user.is_active and (user.is_staff or user.is_superuser)
