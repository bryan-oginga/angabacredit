from django.apps import AppConfig

class ClientAdminConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'client_admin'

    def ready(self):
        import client_admin.admin.tenant_admin
        import client_admin.admin.loan_admin
        import client_admin.admin.member_admin
       