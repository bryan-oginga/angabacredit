from django.contrib import admin
from django.utils import timezone

from refferal.models import ReferralEarning


@admin.register(ReferralEarning)
class ReferralEarningAdmin(admin.ModelAdmin):
    list_display = ("referrer", "referred_client", "amount", "status", "created_at", "withdrawal_requested_at")
    list_filter = ("status",)
    search_fields = ("referrer__organization_name", "referred_client__organization_name")
    ordering = ("-created_at",)
    readonly_fields = ("referrer", "referred_client", "invoice", "amount", "created_at")
    actions = ["mark_paid_out"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Mark selected earnings as paid out")
    def mark_paid_out(self, request, queryset):
        queryset.filter(status=ReferralEarning.Status.WITHDRAWAL_REQUESTED).update(
            status=ReferralEarning.Status.PAID_OUT, paid_out_at=timezone.now()
        )
