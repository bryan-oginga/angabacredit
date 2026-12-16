from django.conf import settings
from django.contrib import admin
from django.contrib.admin import AdminSite
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.timezone import now

# Models
from members.models.member import Member
from loans.models.loan_product import LoanProduct
from loans.models.loan_application import LoanApplication
from tenant_accounts.models.tenant_user import TenantUser
from django.contrib.auth.models import Group, Permission
from finance.models.b2c_transactions import MpesaB2CTransaction
from integrations.models.mpesa_config import TenantMpesaConfig as MpesaConfig
from integrations.models.mpesa_access_token import TenantMpesaAccessToken as MpesaAccessToken
from integrations.models.register_urls import TenantMpesaURLRegistration as MpesaURLRegistration
from loans.models.repayment_schedule import LoanRepaymentSchedule
from finance.models.b2c_transactions import MpesaB2CTransaction
from finance.models.c2b_transactions import MpesaC2BTransaction
from finance.models.general_ledger import GeneralLedger

# Local admin imports
from .loan_admin import LoanProductAdmin, LoanApplicationAdmin
from .member_admin import MemberAdmin
from .disbursements_admin import MpesaB2CTransactionAdmin
# from .staff_admin import StaffAdmin
from .mpesa_config_admin import MpesaConfigAdmin,TenantMpesaAccessTokenAdmin,TenantMpesaURLRegistrationAdmin
from .loan_schedule_admin import LoanRepaymentScheduleAdmin
from .repayments_admin import MpesaC2BTransactionAdmin
from .member_ledger_admin import GeneralLedgerAdmin


# -------------------------------
# Tenant Admin Site
# -------------------------------

class TenantAdminSite(AdminSite):
    site_header = f"{settings.PLATFORM_NAME} Client Admin"
    site_title = "Tenant Admin Portal"
    index_title = "System Management"
    index_template = 'admin/tenant_admin.html'
    def index(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context.update({
            "members_count": Member.objects.count(),
            "active_loans": LoanApplication.objects.filter(loan_status="Active").count(),
            "transactions_today": MpesaB2CTransaction.objects.filter(created_at__date=now().date()).count(),
        })
        return super().index(request, extra_context=extra_context)

    def has_permission(self, request):
        return request.user.is_active and request.user.is_staff

    def login(self, request, extra_context=None):
        if request.method == "GET" and request.user.is_authenticated:
            return redirect(reverse("tenant_admin_site:index"))
        return super().login(request, extra_context)


# Instantiate Tenant Admin Site
tenant_admin_site = TenantAdminSite(name="tenant_admin_site")


# -------------------------------
# TenantUser Admin
# -------------------------------

class TenantUserAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "phone_number",
        "role",
        "is_active"
    )
    list_filter = ("role", "is_active",)
    search_fields = (
        "first_name",
        "last_name",
        "middle_name",
        "phone_number",
    )
    readonly_fields = ("staff_id", "created_at", "updated_at")

    fieldsets = (
        ("Identity", {"fields": ("first_name", "middle_name", "last_name", "phone_number", )}),
        ("Role & Branch", {"fields": ("role", )}),
        ("Status", {"fields": ("is_active", "is_email_verified", "is_phone_verified")}),
        ("Security", {"fields": ("pin_hash", "pin_salt", "pin_attempts", "pin_locked_until"), "classes": ("collapse",)}),
        ("Metadata", {"fields": ("staff_id","created_at", "updated_at"), "classes": ("collapse",)}),
    )


tenant_admin_site.register(Member, MemberAdmin)
tenant_admin_site.register(LoanProduct, LoanProductAdmin)
tenant_admin_site.register(LoanApplication, LoanApplicationAdmin)
tenant_admin_site.register(Group, admin.ModelAdmin)
tenant_admin_site.register(Permission, admin.ModelAdmin)
tenant_admin_site.register(TenantUser, TenantUserAdmin) 
tenant_admin_site.register(MpesaConfig,MpesaConfigAdmin) 
tenant_admin_site.register(MpesaB2CTransaction,MpesaB2CTransactionAdmin)
tenant_admin_site.register(MpesaC2BTransaction,MpesaC2BTransactionAdmin)
tenant_admin_site.register(MpesaAccessToken,TenantMpesaAccessTokenAdmin)
tenant_admin_site.register(MpesaURLRegistration,TenantMpesaURLRegistrationAdmin)
tenant_admin_site.register(LoanRepaymentSchedule,LoanRepaymentScheduleAdmin)
tenant_admin_site.register(GeneralLedger,GeneralLedgerAdmin)
