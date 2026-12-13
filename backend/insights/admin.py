from django.contrib import admin
from insights.models import FinancialAnalysis, IdentityAnalysis


@admin.register(FinancialAnalysis)
class FinancialAnalysisAdmin(admin.ModelAdmin):
    list_display  = ("id", "member_id", "mobile_number", "credit_score", "decision", "created_at")
    list_filter   = ("decision",)
    readonly_fields = ("raw_text", "transactions", "ai_result")


@admin.register(IdentityAnalysis)
class IdentityAnalysisAdmin(admin.ModelAdmin):
    list_display  = ("id", "member_id", "is_tampered", "authenticity_score", "created_at")
    list_filter   = ("is_tampered",)
    readonly_fields = ("ai_result",)
