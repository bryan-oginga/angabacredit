# accounts/admin/client_admin/loan_admin.py

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from loans.models.loan_product import LoanProduct
from loans.models.loan_application import LoanApplication


@admin.register(LoanProduct)
class LoanProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'interest_rate', 'loan_duration', 'min_amount', 'max_amount', 'created_at')
    search_fields = ('name', 'description')
    list_filter = ('loan_duration', 'created_at')
    readonly_fields = ('created_at', 'updated_at')

    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'description',)
        }),
        ('Loan Terms', {
            'fields': ('interest_rate', 'loan_duration', 'min_amount', 'max_amount')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def save_model(self, request, obj, form, change):
        if obj.min_amount >= obj.max_amount:
            raise ValidationError(_("Minimum amount must be less than maximum amount."))
        super().save_model(request, obj, form, change)


@admin.register(LoanApplication)
class LoanApplicationAdmin(admin.ModelAdmin):
    list_display = (
        'application_ref', 'applicant', 'loan_product',
        'principal_amount', 'loan_status', 'application_date'
    )
    search_fields = (
        'application_ref',
        'applicant__first_name', 'applicant__last_name',
        'loan_product__name'
    )
    list_filter = ('loan_status', 'application_date', 'payment_complete')

    # 🔒 Mark system-calculated fields as read-only
    readonly_fields = (
        'application_ref', 'application_date', 'disbursement_date',
        'loan_yield', 'total_repayment', 'processing_fee',
        'outstanding_balance'
    )

    fieldsets = (
        ('Application Details', {
            'fields': ('application_ref', 'applicant', 'loan_product', 'principal_amount')
        }),
        ('Loan Terms', {
            'fields': ('interest_rate', 'loan_status', 'due_date')
        }),
        ('Financial Details (auto-calculated)', {
            'fields': (
                'loan_yield', 'total_repayment', 'processing_fee',
                'outstanding_balance', 'loan_penalty', 'payment_complete'
            )
        }),
        ('Dates', {
            'fields': ('application_date', 'approval_date', 'disbursement_date'),
            'classes': ('collapse',)
        }),
    )

    # 🔒 loan_status is locked once a loan has actually moved money (Active,
    # Disbursed, Closed) — editing it here would flip a loan to "look"
    # disbursed without ever calling LoanDisbursementService.disburse(), so
    # no GeneralLedger entry (the source of truth for all reports/dashboards)
    # would exist. That's exactly how a loan can end up showing a principal
    # amount in the Loan Book while Total Disbursed correctly shows 0 for it.
    # Disbursement/repayment/rollover must go through the app's own services.
    _LOCKED_STATUS_ONCE_REACHED = {"Active", "Disbursed", "Closed"}

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj is not None and obj.loan_status in self._LOCKED_STATUS_ONCE_REACHED:
            fields = tuple(fields) + ("loan_status",)
        return fields

    def save_model(self, request, obj, form, change):
        from django.utils import timezone
        if change:  # Editing existing object
            old_obj = LoanApplication.objects.get(pk=obj.pk)
            old_status = old_obj.loan_status
            new_status = form.cleaned_data.get("loan_status")

            # Handle approval (Pending → Approved)
            if old_status == "Pending" and new_status == "Approved":
                obj.loan_status = old_status  # keep as Pending so approve_loan passes
                obj.approve_loan()
                return  # approve_loan() already saves

            # Handle rejection (Pending → Rejected)
            if old_status == "Pending" and new_status == "Rejected":
                obj.loan_status = "Rejected"
                obj.rejection_date = timezone.now()
                obj.save(update_fields=["loan_status", "rejection_date"])
                return

            # loan_status is read-only once locked (see get_readonly_fields), so
            # form.cleaned_data won't include it — obj.loan_status still holds
            # the unchanged DB value here. Nothing else to guard.

        super().save_model(request, obj, form, change)
