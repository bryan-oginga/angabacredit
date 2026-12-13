from loans.models.repayment_schedule import LoanRepaymentSchedule
from django.contrib import admin

@admin.register(LoanRepaymentSchedule)
class LoanRepaymentScheduleAdmin(admin.ModelAdmin):
    list_display = (
        "loan",
        "installment_number",
        "due_date",
        "amount_due",
        "penalty_amount",
        "amount_paid",
        "paid_on",
        "is_paid",
    )
    list_filter = ("loan", "is_paid")
    search_fields = ("loan__borrower__name", "loan__id")
    ordering = ("due_date",)
    readonly_fields = ("penalty_amount", "amount_paid", "paid_on", "is_paid")