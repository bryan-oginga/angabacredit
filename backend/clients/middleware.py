# clients/middleware.py
from django.db import connection
from clients.models.client import Client as Tenant  

class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            request.tenant = Tenant.objects.get(schema_name=connection.schema_name)
        except Tenant.DoesNotExist:
            request.tenant = None
        return self.get_response(request)
