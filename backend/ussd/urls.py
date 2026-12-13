
from django.urls import path
from ussd import views

app_name = "ussd"

urlpatterns = [
    # ── Africa's Talking callback ──────────────────────────────────────────
    # This is the URL you register in USSDProviderConfig.callback_url
    # Format: https://api.lendpoint.africa/ussd/session/{schema_slug}/
    #
    # ✅ Public domain → public_urls.py → ussd/urls.py → here
    # ✅ No middleware, no auth, no X-Tenant header needed
    # ✅ @csrf_exempt on the view handles CSRF
    path(
        "session/<str:schema_slug>/",
        views.ussd_session_view,
        name="ussd-session",
    ),

    # ── Legacy global entry point (optional, keep until fully migrated) ────
    path("", views.ussd_view, name="ussd"),
]