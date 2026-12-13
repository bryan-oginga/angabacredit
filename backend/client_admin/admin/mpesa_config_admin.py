from django.contrib import admin, messages
from integrations.models.mpesa_config import TenantMpesaConfig as MpesaConfig
from integrations.models.mpesa_access_token import TenantMpesaAccessToken as MpesaAccessToken
from integrations.models.register_urls import TenantMpesaURLRegistration as MpesaURLRegistration


@admin.register(MpesaConfig)
class MpesaConfigAdmin(admin.ModelAdmin):
    """
    Admin interface for managing M-Pesa configurations.
    Includes actions to refresh access tokens and register URLs.
    """
    list_display = ("shortcode", "label", "is_primary", "base_url", "created_at", "updated_at")
    search_fields = ("shortcode", "label")
    actions = ["refresh_access_token", "register_urls"]

    def refresh_access_token(self, request, queryset):
        """Admin action to refresh the M-Pesa access token for selected configs."""
        from integrations.services.mpesa_service import MpesaClient  # Lazy import
        for config in queryset:
            client = MpesaClient(config)
            try:
                token = client.get_access_token()
                self.message_user(
                    request,
                    f"✅ Access token refreshed for shortcode {config.shortcode}: {token[:12]}...",
                    messages.SUCCESS,
                )
            except Exception as e:
                self.message_user(
                    request,
                    f"❌ Failed to refresh token for {config.shortcode}: {e}",
                    messages.ERROR,
                )

    refresh_access_token.short_description = "🔄 Refresh Access Token"

    def register_urls(self, request, queryset):
        """Admin action to register/refresh C2B URLs for selected configs."""
        from integrations.services.mpesa_service import MpesaClient  # Lazy import
        for config in queryset:
            client = MpesaClient(config)
            try:
                result = client.register_c2b_urls()
                self.message_user(
                    request,
                    f"📡 URLs registered for shortcode {config.shortcode}: {result}",
                    messages.SUCCESS,
                )
            except Exception as e:
                self.message_user(
                    request,
                    f"❌ Failed to register URLs for {config.shortcode}: {e}",
                    messages.ERROR,
                )

    register_urls.short_description = "📡 Register/Update URLs"


@admin.register(MpesaURLRegistration)
class TenantMpesaURLRegistrationAdmin(admin.ModelAdmin):
    """
    Admin interface for tracking registered M-Pesa URLs.
    """
    list_display = ["short_code", "response_type", "is_registered", "registered_at"]
    list_filter = ["response_type", "is_registered", "created_at"]
    search_fields = ["short_code", "confirmation_url", "validation_url"]
    readonly_fields = [
        "id",
        "originator_conversation_id",
        "response_code",
        "response_description",
        "created_at",
        "updated_at",
    ]


@admin.register(MpesaAccessToken)
class TenantMpesaAccessTokenAdmin(admin.ModelAdmin):
    """
    Admin interface for viewing system-generated M-Pesa access tokens.
    Prevents manual creation.
    """
    list_display = ["created_at", "expires_at"]
    readonly_fields = ["token", "created_at"]
    ordering = ["-created_at"]

    def has_add_permission(self, request):
        """Disable manual creation of tokens from the admin UI."""
        return False

