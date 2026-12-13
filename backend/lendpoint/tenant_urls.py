from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from client_admin.admin.tenant_admin import tenant_admin_site
from django.contrib.auth import views as auth_views

app_name = "client"

urlpatterns = [
    # Admin portal FIRST
    path("admin-portal/", tenant_admin_site.urls),
    
    # Auth
    path("login/", auth_views.LoginView.as_view(template_name="tenants/tenant_homepage.html",
        redirect_authenticated_user=True), name="login"),
        
    path("logout/", auth_views.LogoutView.as_view(next_page="/"), name="logout"),
    
    # Specific routes
    path("dashboard/", include("dashboard.urls", namespace="dashboard")),
    path("members/", include("members.urls", namespace="members")),
    path("loans/", include("loans.urls", namespace="loans")),
    path("integrations/", include("integrations.urls",)),
    path("banking/", include("banking.urls")),
    path("billing/", include("billing.urls", namespace="billing")),
    path("accounts/", include("tenant_accounts.urls", namespace="accounts")),
    path("api/", include("api.urls")),  
    
    path("", include("clients.urls", namespace="client")),  
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
# JSON 404s for /api/ — see lendpoint/common/error_views.py
handler404 = "lendpoint.common.error_views.handler404"
