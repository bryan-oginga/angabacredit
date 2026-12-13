from django.apps import AppConfig


class PartnerApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "partner_api"
    label = "partner_api"
    verbose_name = "Partner API"

    def ready(self):
        from partner_api import signals  # noqa: F401
