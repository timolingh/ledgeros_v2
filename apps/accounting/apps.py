from django.apps import AppConfig


class AccountingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounting"
    label = "accounting"

    def ready(self) -> None:
        from . import signals  # noqa: F401


from django.contrib.admin.apps import AdminConfig


class LedgerOSAdminConfig(AdminConfig):
    default_site = 'apps.accounting.admin_site.LedgerOSAdminSite'
