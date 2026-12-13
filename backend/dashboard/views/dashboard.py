from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django_tenants.utils import get_tenant

@login_required
def dashboard_view(request):
    tenant = get_tenant(request)
    return render(request, "tenants/dashboard.html", {
        "tenant": tenant,
    })