import logging
from decimal import Decimal

from django.db import connection
from django.db.models import Count, Q, Sum
from django_tenants.utils import get_public_schema_name
from rest_framework import serializers

from clients.models.client import Client
from clients.models.client_profile import ClientProfile
from subscriptions.models.client_subscription import ClientSubscription
from subscriptions.models.subscription_plans import SubscriptionPlan

logger = logging.getLogger(__name__)


# ── Nested: Profile ───────────────────────────────────────────────────────────

class _ProfileSerializer(serializers.ModelSerializer):
    logo = serializers.SerializerMethodField()

    class Meta:
        model = ClientProfile
        fields = ["location", "website", "logo", "brand_color", "secondary_color"]

    def get_logo(self, obj):
        if not obj.logo:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(obj.logo.url) if request else obj.logo.url


# ── Nested: Subscription + Plan ───────────────────────────────────────────────

class _PlanSerializer(serializers.ModelSerializer):
    features = serializers.SerializerMethodField()

    class Meta:
        model = SubscriptionPlan
        fields = [
            "id", "name", "description",
            "monthly_price", "yearly_price", "billing_cycle",
            "duration_days", "is_trial", "is_active",
            "features",
        ]

    def get_features(self, obj):
        return [
            {
                "code": pf.feature.code,
                "name": pf.feature.name,
                "is_included": pf.is_included,
            }
            for pf in obj.features.select_related("feature").filter(is_included=True)
        ]


class _SubscriptionSerializer(serializers.ModelSerializer):
    plan = _PlanSerializer(read_only=True)
    days_remaining = serializers.SerializerMethodField()
    # What the client actually pays a month (agreed discount included).
    monthly_price = serializers.SerializerMethodField()
    discount = serializers.SerializerMethodField()

    class Meta:
        model = ClientSubscription
        fields = [
            "id", "plan",
            "start_date", "end_date", "next_billing_date",
            "subscription_status", "is_trial", "is_cancelled",
            "days_remaining", "monthly_price", "discount",
        ]

    def get_monthly_price(self, obj):
        return str(obj.monthly_price_for(obj.plan))

    def get_discount(self, obj):
        """The agreed discount, for display: price in force + the plan price."""
        return {
            "enabled": obj.discount_enabled,
            "active": obj.discount_active,
            "monthly_price": str(obj.discount_monthly_price) if obj.discount_monthly_price is not None else None,
            "ends_on": obj.discount_ends_on.isoformat() if obj.discount_ends_on else None,
            "note": obj.discount_note,
            "full_monthly_price": str(obj.plan.monthly_price),
        }

    def get_days_remaining(self, obj):
        from django.utils import timezone
        delta = obj.end_date - timezone.now().date()
        return max(delta.days, 0)


# ── Main: ClientDetailSerializer ─────────────────────────────────────────────

class ClientDetailSerializer(serializers.ModelSerializer):
    """
    Full detail serializer used on the client management/detail page.
    Covers identity, profile, subscription, billing stats, recent invoices,
    recent payments, contact persons, integrations status, onboarding logs,
    and lifecycle state.
    """

    profile           = _ProfileSerializer(read_only=True)
    subscription      = _SubscriptionSerializer(read_only=True)
    recent_invoices   = serializers.SerializerMethodField()
    recent_payments   = serializers.SerializerMethodField()
    contact_persons   = serializers.SerializerMethodField()
    integrations      = serializers.SerializerMethodField()
    onboarding_logs   = serializers.SerializerMethodField()
    stats             = serializers.SerializerMethodField()
    lifecycle         = serializers.SerializerMethodField()
    domains           = serializers.SerializerMethodField()

    class Meta:
        model = Client
        fields = [
            # ── Identity ──────────────────────────────────────────────
            "id", "account_number", "organization_code",
            "organization_name", "subdomain", "schema_name",
            "organization_email", "phone_number",
            "first_name", "last_name", "billing_address",
            # ── Status ───────────────────────────────────────────────
            "status", "is_active", "mobile_app_enabled",
            # ── Timestamps ───────────────────────────────────────────
            "created_at", "updated_at",
            "onboarding_completed_at", "provisioning_started_at",
            # ── Nested ───────────────────────────────────────────────
            "profile", "subscription",
            "recent_invoices", "recent_payments",
            "contact_persons", "integrations",
            "onboarding_logs", "stats", "lifecycle", "domains",
        ]

    # ── Recent invoices (last 5) ──────────────────────────────────────

    def get_recent_invoices(self, obj):
        invoices = (
            obj.invoice_set
            .select_related("subscription__plan")
            .order_by("-created_at")[:5]
        )
        return [
            {
                "id":                inv.id,
                "invoice_number":    inv.invoice_number,
                "invoice_type":      inv.invoice_type,
                "description":       inv.invoice_description or "",
                "plan_name":         inv.subscription.plan.name if inv.subscription else "",
                "amount_due":        str(inv.amount_due),
                "status":            inv.status,
                "is_paid":           inv.is_paid,
                "is_overdue":        inv.is_overdue,
                "days_until_due":    inv.days_until_due,
                "issue_date":        inv.issue_date.isoformat() if inv.issue_date else None,
                "due_date":          inv.due_date.isoformat() if inv.due_date else None,
                "payment_date":      inv.payment_date.isoformat() if inv.payment_date else None,
                "payment_method":    inv.payment_method or "",
                "payment_reference": inv.payment_reference or "",
            }
            for inv in invoices
        ]

    # ── Recent payments (last 5) ──────────────────────────────────────

    def get_recent_payments(self, obj):
        payments = (
            obj.subscriptionpayment_set
            .select_related("invoice")
            .order_by("-paid_at")[:5]
        )
        return [
            {
                "id":                p.id,
                "transaction_id":    p.transaction_id,
                "invoice_number":    p.invoice.invoice_number if p.invoice else "",
                "amount":            str(p.amount),
                "method":            p.method,
                "status":            p.status,
                "paid_at":           p.paid_at.isoformat() if p.paid_at else None,
                "payment_reference": p.payment_reference or "",
            }
            for p in payments
        ]

    # ── Contact persons ───────────────────────────────────────────────

    def get_contact_persons(self, obj):
        contacts = [
            {
                "type":         "primary",
                "role":         "primary_contact",
                "first_name":   obj.first_name,
                "last_name":    obj.last_name,
                "email":        obj.organization_email or "",
                "phone_number": obj.phone_number or "",
                "is_active":    True,
            }
        ]

        try:
            from indexing.models import PublicMemberIndex
            from accounts.models.global_user import GlobalUser

            indices = list(
                PublicMemberIndex.objects.filter(
                    client=obj,
                    user_role__in=["business_admin", "branch_manager"],
                ).values("phone_number", "user_role", "is_active")
            )

            if indices:
                role_map = {i["phone_number"]: i for i in indices}
                users = GlobalUser.objects.filter(
                    phone_number__in=list(role_map.keys())
                ).values("email", "first_name", "last_name", "phone_number", "is_active")

                for user in users:
                    phone = user["phone_number"]
                    idx = role_map.get(phone, {})
                    contacts.append({
                        "type":         "tenant_user",
                        "role":         idx.get("user_role", "unknown"),
                        "first_name":   user["first_name"] or "",
                        "last_name":    user["last_name"] or "",
                        "email":        user["email"],
                        "phone_number": phone,
                        "is_active":    bool(user["is_active"] and idx.get("is_active", True)),
                    })
        except Exception as exc:
            logger.warning(f"[ClientDetail] Could not load contact persons: {exc}")

        return contacts

    # ── Integrations (status only — no sensitive keys) ────────────────
    # USSDProviderConfig, SMSConfig, TenantMpesaConfig are TENANT-only
    # tables — they exist only inside each tenant's schema, NOT in the
    # public schema where Client lives.
    #
    # Querying them from the public schema raises ProgrammingError which
    # psycopg2 uses to mark the entire connection transaction as ABORTED.
    # A bare `except Exception` catches the Python exception but cannot
    # un-poison the DB connection, so every subsequent query in the same
    # request would also fail with "InFailedSqlTransaction".
    #
    # Fix: skip entirely when the active schema is public.

    def get_integrations(self, obj):
        if connection.schema_name == get_public_schema_name():
            return {"ussd": None, "sms": None, "mpesa": None}

        result = {"ussd": None, "sms": None, "mpesa": None}

        ussd = getattr(obj, "ussd_config", None)
        if ussd:
            result["ussd"] = {
                "provider":     ussd.provider_name,
                "ussd_code":    ussd.ussd_code,
                "is_live":      ussd.is_live,
                "is_active":    ussd.is_active,
                "callback_url": ussd.callback_url,
            }

        sms = getattr(obj, "sms_config", None)
        if sms:
            result["sms"] = {
                "api_url":     sms.api_url,
                "username":    sms.username,
                "sender_name": sms.sender_name,
            }

        mpesa = obj.mpesa_config.first()
        if mpesa:
            result["mpesa"] = {
                "shortcode":            mpesa.shortcode,
                "base_url":             mpesa.base_url,
                "stk_callback_url":     mpesa.stk_callback_url,
                "c2b_confirmation_url": mpesa.c2b_confirmation_url,
                "b2c_callback_url":     mpesa.b2c_callback_url,
            }

        return result

    # ── Onboarding logs (last 10) ─────────────────────────────────────

    def get_onboarding_logs(self, obj):
        logs = obj.onboarding_logs.order_by("-created_at")[:10]
        return [
            {
                "step":          log.step,
                "status":        log.status,
                "error_message": log.error_message or "",
                "created_at":    log.created_at.isoformat(),
            }
            for log in logs
        ]

    # ── Billing stats ────────────────────────────────────────────────

    def get_stats(self, obj):
        agg = obj.invoice_set.aggregate(
            total_count=Count("id"),
            paid_count=Count("id", filter=Q(is_paid=True)),
            overdue_count=Count("id", filter=Q(status="Overdue")),
            total_billed=Sum("amount_due"),
            total_paid=Sum("amount_due", filter=Q(is_paid=True)),
        )
        total_billed = agg["total_billed"] or Decimal("0.00")
        total_paid   = agg["total_paid"]   or Decimal("0.00")

        return {
            "total_invoices":   agg["total_count"],
            "paid_invoices":    agg["paid_count"],
            "overdue_invoices": agg["overdue_count"],
            "total_billed":     str(total_billed),
            "total_paid":       str(total_paid),
            "outstanding":      str(total_billed - total_paid),
        }

    # ── Lifecycle state ───────────────────────────────────────────────

    def get_lifecycle(self, obj):
        reason_display = (
            dict(Client.SuspensionReason.choices).get(obj.suspension_reason, "")
            if obj.suspension_reason else ""
        )
        return {
            "suspended_at":                 obj.suspended_at.isoformat() if obj.suspended_at else None,
            "suspension_reason":            obj.suspension_reason,
            "suspension_reason_display":    reason_display,
            "suspension_note":              obj.suspension_note or "",
            "suspended_by":                 getattr(obj.suspended_by, "email", None),
            "trial_ends_at":                obj.trial_ends_at.isoformat() if obj.trial_ends_at else None,
            "trial_expired":                obj.is_trial_expired,
            "is_in_grace_period":           obj.is_in_grace_period,
            "grace_period_ends_at":         obj.grace_period_ends_at.isoformat() if obj.grace_period_ends_at else None,
            "schema_deletion_scheduled_at": obj.schema_deletion_scheduled_at.isoformat() if obj.schema_deletion_scheduled_at else None,
            "schema_deleted_at":            obj.schema_deleted_at.isoformat() if obj.schema_deleted_at else None,
            "last_activity_at":             obj.last_activity_at.isoformat() if obj.last_activity_at else None,
            "last_activity_actor":          obj.last_activity_actor,
            "last_activity_channel":        obj.last_activity_channel,
            "last_activity_user":           obj.last_activity_user,
            "last_activity_blocked":        obj.last_activity_blocked,
            "activity_breakdown":           obj.activity_breakdown or {},
            "activity_status":              obj.activity_status,
        }

    # ── Domains ───────────────────────────────────────────────────────

    def get_domains(self, obj):
        return list(
            obj.domains.values("domain", "is_primary", "ssl_enabled")
        )
