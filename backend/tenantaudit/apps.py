from django.apps import AppConfig


class TenantauditConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'tenantaudit'

    def ready(self):
        from tenantaudit import activity
        activity.connect()
