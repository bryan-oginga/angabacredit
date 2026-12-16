from django.conf import settings
import logging

from accounts.models.global_user import GlobalUser
from clients.models.client import Client
from clients.models.client_domain import Domain
from clients.models.client_profile import ClientProfile
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group, Permission
from django.contrib.admin import AdminSite
from django.db.utils import ProgrammingError
from django.shortcuts import redirect
from django.urls import reverse
from django.contrib import admin
from django.contrib.admin.models import LogEntry, ADDITION
from django.utils.encoding import force_str
from django.utils.translation import gettext_lazy as _
from django.contrib.auth import login as auth_login
from django.contrib.auth.views import LoginView as DjangoLoginView
from django.template.response import TemplateResponse

logger = logging.getLogger(__name__)

# Session keys carrying a super-admin login across its two steps
# (credentials, then the mandatory OTP code) — see SuperAdminSite.login.
OTP_PENDING_LOGIN_REF = "super_admin_otp_login_ref"
OTP_PENDING_BACKEND = "super_admin_otp_login_backend"
OTP_PENDING_NEXT_URL = "super_admin_otp_login_next"


class _SuperAdminCredentialsView(DjangoLoginView):
    """
    Step 1 of super-admin login: validates username+password only.
    Deliberately does NOT call the base LoginView.form_valid()'s
    auth_login() — this panel has unrestricted platform CRUD (see
    AXES_FAILURE_LIMIT comment in settings/base.py), so a correct
    password alone must never complete a session. Instead it requests a
    one-time code via the same LoginOTPService the API/SPA login already
    requires (TenantTokenObtainPairSerializer._requires_otp), and hands
    off to SuperAdminSite._otp_verify for the second step.
    """

    def form_valid(self, form):
        from accounts.services.login_otp_service import LoginOTPService

        user = form.get_user()
        login_ref = LoginOTPService.request_otp(user)
        request = self.request
        request.session[OTP_PENDING_LOGIN_REF] = login_ref
        request.session[OTP_PENDING_BACKEND] = user.backend
        request.session[OTP_PENDING_NEXT_URL] = self.get_redirect_url()
        return redirect(reverse("super_admin_site:login"))


def _delete_global_user_safely(global_user):
    """
    Delete a GlobalUser whose only DB-level reverse relation
    (tenant_accounts.TenantUser.user) lives in a per-tenant schema, not the
    public schema the super admin operates in. Django's deletion Collector
    can't see that table from "public", so the default cascade raises
    ProgrammingError: relation "tenant_users" does not exist.

    We search every tenant schema for a matching TenantUser, delete it there
    (TenantUser.delete() also deletes the linked GlobalUser — see
    tenant_accounts/models/tenant_user.py), then fall back to a direct
    delete for platform-only users (e.g. super_admin/platform_staff) that
    have no tenant profile at all.
    """
    from django.db import transaction
    from django_tenants.utils import schema_context
    from tenant_accounts.models.tenant_user import TenantUser

    for client in Client.objects.exclude(schema_name="public"):
        try:
            with schema_context(client.schema_name):
                # Wrapped in its own savepoint: if the lookup raises
                # ProgrammingError (schema not migrated), atomic() rolls
                # back to the savepoint so the outer transaction stays
                # usable instead of being left "aborted".
                with transaction.atomic():
                    tenant_user = TenantUser.objects.filter(user_id=global_user.pk).first()
                if tenant_user:
                    with transaction.atomic():
                        tenant_user.delete()
                    return
        except ProgrammingError:
            # Schema exists in `clients` but its tables aren't migrated.
            logger.warning(
                f"[AdminDelete] tenant_users missing in schema "
                f"'{client.schema_name}' — skipping."
            )
            continue

    # No TenantUser link found anywhere (platform-only account, e.g.
    # super_admin/platform_staff, or an orphan whose tenant is already
    # gone) — a plain global_user.delete() still makes the collector
    # check the tenant_users reverse FK, which doesn't exist in public.
    from accounts.services.global_user_cleanup import hard_delete_global_users
    hard_delete_global_users(GlobalUser.objects.filter(pk=global_user.pk))

from billing.models.subscription_payment import SubscriptionPayment
from subscriptions.models.client_subscription import  ClientSubscription
from subscriptions.models.subscription_plans import SubscriptionPlan
from subscriptions.models.plan_features import PlanFeature,Feature


from invoicing.models import Invoice

# from system_configs.models.mpesa_access_token import MpesaTransaction
from system_configs.models.mpesa_access_token import MpesaAccessToken
from system_configs.models.register_urls import  MpesaURLRegistration

from .mpesa_transaction_admin import  MpesaAccessTokenAdmin, MpesaURLRegistrationAdmin
from .billing_admin import SubscriptionPaymentAdmin
from .invoicing_admin import InvoiceAdmin
from .subscriptions_admin import SubscriptionPlanAdmin, ClientSubscriptionAdmin, PlanFeatureAdmin, FeatureAdmin
from .client_admin import ClientAdmin, ClientProfileAdmin
from .refferal_admin import ReferralEarningAdmin


from indexing.models import PublicMemberIndex
from .indexing_admin import PublicMemberIndexAdmin

from refferal.models import ReferralEarning

from django.contrib.auth.admin import UserAdmin
from django.utils.translation import gettext_lazy as _

from billing.models.subscription_payment import SubscriptionPayment
from django.utils.timezone import now
from clients.models.client import Client
from invoicing.models import Invoice


@admin.register(GlobalUser)
class SuperAdminUserAdmin(UserAdmin):
    """Global Super Admin site: full access to all GlobalUser records"""

    ordering = ("email",)
    list_display = (
        "email",  "user_category",
        "is_staff", "is_active", "is_superuser",
    )
    list_filter = ("is_staff", "is_active", "is_superuser", "user_category")
    search_fields = ("email", )

    fieldsets = (
        (_("Personal Info"), {
            "fields": ("email", )
        }),
        (_("Permissions"), {
            "fields": ("user_category", "is_active", "is_staff", "is_superuser", "groups", "user_permissions")
        }),
        (_("Verification"), {
            "fields": ("is_email_verified", "is_phone_verified")
        }),
        (_("Important dates"), {
            "fields": ("last_login", "date_joined")
        }),
       
    )

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": (
                "email", "password1", "password2",
                "is_active", "is_staff", "is_superuser"
            ),
        }),
    )

    def get_queryset(self, request):
        """Super admin sees ALL users (no tenant filtering)."""
        return super().get_queryset(request)

    def get_deleted_objects(self, objs, request):
        # Default implementation follows the reverse FK from TenantUser
        # (tenant-only table) to build the confirmation page, which raises
        # ProgrammingError from the public schema. Catching the exception
        # alone doesn't recover the connection — Postgres leaves the whole
        # surrounding transaction (delete_view wraps itself in atomic())
        # aborted until a savepoint rollback happens. Run the risky call in
        # its own atomic() so failure only rolls back to that savepoint.
        from django.db import transaction

        try:
            with transaction.atomic():
                return super().get_deleted_objects(objs, request)
        except ProgrammingError:
            return list(objs), {}, set(), []

    def delete_model(self, request, obj):
        _delete_global_user_safely(obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            _delete_global_user_safely(obj)

class SuperAdminSite(AdminSite):
    from super_admin.forms import GlobalUserLoginForm
    site_header = f"{settings.PLATFORM_NAME} Super Admin"
    site_title = "Super Admin Portal"
    index_title = "System Management"
    index_template = "admin/super_admin.html"
    login_form = GlobalUserLoginForm  
    
    def log_action(self, request, object, message):
        # prevent FK issue by not setting user_id
        LogEntry.objects.log_action(
            user_id=0,  # 👈 no FK
            content_type_id=None,
            object_id=object.pk,
            object_repr=force_str(object),
            action_flag=ADDITION,
            change_message=message,
        )

    
    def index(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context["clients_count"] = Client.objects.count()
        extra_context["payments_today"] = SubscriptionPayment.objects.filter(paid_at__date=now().date()).count()
        extra_context["invoices_count"] = Invoice.objects.count()
        return super().index(request, extra_context=extra_context)

    def has_permission(self, request):
        """Only global superadmins can access this admin"""
        return request.user.is_active and request.user.is_superuser

    def login(self, request, extra_context=None):
        """
        Two-step login: username+password (_SuperAdminCredentialsView),
        then a mandatory OTP code (_otp_verify) before a session is ever
        created. Both steps live at this same /super-admin/login/ URL —
        which sub-view handles a given request is decided purely by
        whether OTP_PENDING_LOGIN_REF is already sitting in the session
        from a successful step 1.
        """
        if request.method == 'GET' and request.user.is_authenticated:
            # ✅ Correct redirect to custom admin index
            return redirect(reverse('super_admin_site:index'))

        if request.session.get(OTP_PENDING_LOGIN_REF):
            return self._otp_verify(request, extra_context)

        context = {
            **self.each_context(request),
            "title": _("Log in"),
            "subtitle": None,
            "app_path": request.get_full_path(),
            "username": request.user.get_username(),
        }
        context.update(extra_context or {})

        defaults = {
            "extra_context": context,
            "authentication_form": self.login_form,
            "template_name": self.login_template or "admin/login.html",
        }
        request.current_app = self.name
        return _SuperAdminCredentialsView.as_view(**defaults)(request)

    def _otp_verify(self, request, extra_context=None):
        """Step 2: the one-time code _SuperAdminCredentialsView requested."""
        from accounts.services.login_otp_service import LoginOTPService

        login_ref = request.session.get(OTP_PENDING_LOGIN_REF)

        if request.method == 'POST':
            code = request.POST.get('otp_code', '')
            try:
                user = LoginOTPService.verify_otp(login_ref, code)
            except ValueError as exc:
                error = str(exc)
                if not login_ref or "Too many incorrect" in error:
                    # Ref invalidated (lockout) or never existed (stale/
                    # expired session) — no point re-showing this form,
                    # send them back to start a clean login.
                    request.session.pop(OTP_PENDING_LOGIN_REF, None)
                    request.session.pop(OTP_PENDING_BACKEND, None)
                    request.session.pop(OTP_PENDING_NEXT_URL, None)
                    return redirect(reverse('super_admin_site:login'))
                return self._render_otp_form(request, extra_context, error=error)

            backend = request.session.pop(OTP_PENDING_BACKEND, None)
            next_url = request.session.pop(OTP_PENDING_NEXT_URL, None)
            request.session.pop(OTP_PENDING_LOGIN_REF, None)
            auth_login(request, user, backend=backend)
            return redirect(next_url or reverse('super_admin_site:index'))

        return self._render_otp_form(request, extra_context)

    def _render_otp_form(self, request, extra_context=None, error=None):
        context = {
            **self.each_context(request),
            "title": _("Verification required"),
            "subtitle": None,
        }
        if error:
            context["error"] = error
        context.update(extra_context or {})
        request.current_app = self.name
        return TemplateResponse(request, "admin/super_admin_otp.html", context)


# ✅ Register your custom admin site
super_admin_site = SuperAdminSite(name="super_admin_site")

# custom user admin
super_admin_site.register(GlobalUser, SuperAdminUserAdmin)
# Registering models with the super admin site
# client models
super_admin_site.register(Client, ClientAdmin)
super_admin_site.register(ClientProfile, ClientProfileAdmin)

super_admin_site.register(PlanFeature, PlanFeatureAdmin)
super_admin_site.register(Feature, FeatureAdmin)

# subscription models
super_admin_site.register(SubscriptionPlan, SubscriptionPlanAdmin)
super_admin_site.register(ClientSubscription,ClientSubscriptionAdmin)
# invoicing models
super_admin_site.register(Invoice, InvoiceAdmin)
# payments models
# super_admin_site.register(MpesaTransaction, MpesaTransactionAdmin)
super_admin_site.register(MpesaAccessToken, MpesaAccessTokenAdmin)
super_admin_site.register(MpesaURLRegistration, MpesaURLRegistrationAdmin)
# billing models
super_admin_site.register(SubscriptionPayment, SubscriptionPaymentAdmin)
# referral models
super_admin_site.register(ReferralEarning, ReferralEarningAdmin)

# Registering indexing models
super_admin_site.register(PublicMemberIndex, PublicMemberIndexAdmin)
# Registering default Django models
super_admin_site.register(Group)
super_admin_site.register(Permission)
