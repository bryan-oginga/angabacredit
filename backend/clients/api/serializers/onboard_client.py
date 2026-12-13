import logging
import re
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db import transaction
from rest_framework import serializers

from clients.models.client import Client
from clients.models.client_profile import ClientProfile
from subscriptions.models.subscription_plans import SubscriptionPlan
from subscriptions.models.client_subscription import ClientSubscription
from subscriptions.presets import PLAN_PRESETS
from django.utils import timezone

logger = logging.getLogger(__name__)


class OnboardClientSerializer(serializers.Serializer):

    # ── Organisation ──────────────────────────────────────────────────
    organization_name  = serializers.CharField(max_length=255)
    subdomain          = serializers.CharField(max_length=63)
    organization_email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    phone_number       = serializers.CharField(max_length=15, required=False, allow_blank=True, allow_null=True)
    billing_address    = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    # ── Primary contact (admin user) ──────────────────────────────────
    first_name = serializers.CharField(max_length=150)
    last_name  = serializers.CharField(max_length=150)

    # ── Branding ──────────────────────────────────────────────────────
    location        = serializers.CharField(max_length=255, required=False, allow_blank=True, allow_null=True)
    website         = serializers.CharField(max_length=200, required=False, allow_blank=True, allow_null=True)
    brand_color     = serializers.CharField(max_length=27, required=False, allow_blank=True, default="#042C22")
    secondary_color = serializers.CharField(max_length=27, required=False, allow_blank=True, default="#69b662")
    logo            = serializers.ImageField(required=False, allow_null=True)

    # ── Subscription ──────────────────────────────────────────────────
    plan_id       = serializers.IntegerField()
    billing_cycle = serializers.ChoiceField(choices=["monthly", "yearly"])
    is_trial      = serializers.BooleanField(required=False, default=False)

    # ── Read-only output ───────────────────────────────────────────────
    id                = serializers.IntegerField(read_only=True)
    account_number    = serializers.CharField(read_only=True)
    organization_code = serializers.CharField(read_only=True)
    schema_name       = serializers.CharField(read_only=True)
    status            = serializers.CharField(read_only=True)
    created_at        = serializers.DateTimeField(read_only=True)

    # ── Validation ────────────────────────────────────────────────────

    def validate_subdomain(self, value):
        value = value.lower().strip()
        import re
        if not re.match(r'^[a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?$', value):
            raise serializers.ValidationError(
                "Subdomain may only contain lowercase letters, digits, and hyphens."
            )
        from clients.utils import is_reserved_subdomain
        if is_reserved_subdomain(value):
            raise serializers.ValidationError(
                f"'{value}' is a reserved subdomain and cannot be used."
            )
        if Client.objects.filter(subdomain=value).exists():
            raise serializers.ValidationError(
                "A client with this subdomain already exists."
            )
        return value

    def validate_organization_email(self, value):
        if not value:
            return value
        value = value.strip().lower()
        if Client.objects.filter(organization_email__iexact=value).exists():
            raise serializers.ValidationError(
                "A client with this email address already exists."
            )
        return value

    def validate_phone_number(self, value):
        if not value:
            return value
        from clients.utils import client_phone_variants, normalize_client_phone
        try:
            value = normalize_client_phone(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))
        if Client.objects.filter(phone_number__in=client_phone_variants(value)).exists():
            raise serializers.ValidationError(
                "A client with this phone number already exists."
            )
        return value

    def validate_website(self, value):
        if not value:
            return value
        value = value.strip()
        if not re.match(r'^https?://', value, re.IGNORECASE):
            value = f"https://{value}"
        validator = URLValidator()
        try:
            validator(value)
        except DjangoValidationError:
            raise serializers.ValidationError("Enter a valid website domain, e.g. creditsacco.com")
        return value

    def validate_plan_id(self, value):
        try:
            SubscriptionPlan.objects.get(pk=value, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            raise serializers.ValidationError("Selected plan does not exist or is inactive.")
        return value

    # ── Creation ──────────────────────────────────────────────────────

    @transaction.atomic
    def create(self, validated_data):
        plan_id       = validated_data.pop("plan_id")
        billing_cycle = validated_data.pop("billing_cycle")
        is_trial      = validated_data.pop("is_trial", False)

        # Profile fields
        profile_fields = {
            k: validated_data.pop(k, None)
            for k in ["location", "website", "brand_color", "secondary_color", "logo"]
        }

        # Client core fields
        client_fields = {
            k: validated_data.pop(k)
            for k in [
                "organization_name", "subdomain", "organization_email",
                "phone_number", "billing_address", "first_name", "last_name",
            ]
            if k in validated_data
        }

        # ── 1. Create Client ──────────────────────────────────────────
        # Fetch the plan (with select_for_update so it can't be deactivated
        # between validation and creation within this atomic transaction)
        # before creating the Client, so plan_slug can be set up front.
        try:
            plan = SubscriptionPlan.objects.select_for_update().get(pk=plan_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            raise serializers.ValidationError({"plan_id": "Selected plan is no longer active."})

        # plan_slug drives the TenantFeatures preset (see subscriptions.presets).
        # The "Trial" plan has no dedicated preset (seed_plans.py), so trial
        # signups get the trial preset (Professional) rather than failing open.
        # Map by name explicitly — lower-casing "Microfinance Plus" gave a slug
        # with no preset, silently onboarding Professional clients as Starter.
        from subscriptions.presets import TRIAL_PLAN_SLUG, slug_for_plan_name
        plan_name_slug = slug_for_plan_name(plan.name)
        client_fields["plan_slug"] = plan_name_slug if plan_name_slug in PLAN_PRESETS else TRIAL_PLAN_SLUG
        client = Client.objects.create(**client_fields)
        logger.info(
            f"[OnboardClient] Created client {client.account_number} "
            f"— {client.organization_name} ({client.subdomain})"
        )

        # ── 2. Create or update ClientProfile ─────────────────────────
        # Use get_or_create to guard against post_save signals that may
        # have already created a bare profile for this client.
        profile_data = {k: v for k, v in profile_fields.items() if v is not None}
        profile, created = ClientProfile.objects.get_or_create(
            client=client,
            defaults=profile_data,
        )
        if not created and profile_data:
            # Profile was pre-created by a signal — update it with the
            # branding values supplied in this request.
            for field, value in profile_data.items():
                setattr(profile, field, value)
            profile.save(update_fields=list(profile_data.keys()))
            logger.info(
                f"[OnboardClient] Profile already existed for {client.organization_name} "
                f"(created by signal) — updated with branding data."
            )

        # ── 3. Create Subscription ────────────────────────────────────
        start_date = timezone.now().date()
        if is_trial:
            # Same length as a self-service trial (the Trial plan's
            # duration_days, 7) — this used to give admin-onboarded trials a
            # full 30-day month. Extend a serious prospect by hand instead.
            duration = plan.duration_days if plan.is_trial else 7
        else:
            duration = 365 if billing_cycle == "yearly" else 30

        end_date = start_date + timezone.timedelta(days=duration)
        ClientSubscription.objects.create(
            client=client,
            plan=plan,
            start_date=start_date,
            end_date=end_date,
            next_billing_date=end_date,
            # billing_cycle=billing_cycle,
            is_trial=is_trial,
            subscription_status="active",
        )
        logger.info(
            f"[OnboardClient] Subscription created: {plan.name} "
            f"for {client.organization_name}"
        )

        # Keep Client.trial_ends_at in sync so the auto-suspend task can fire correctly
        if is_trial and plan.is_trial:
            trial_ends_dt = timezone.make_aware(
                timezone.datetime.combine(end_date, timezone.datetime.min.time())
            )
            client.trial_ends_at = trial_ends_dt
            client.save(update_fields=["trial_ends_at"])

        return client

    # ── Response ──────────────────────────────────────────────────────

    def to_representation(self, instance):
        profile      = getattr(instance, "profile", None)
        subscription = getattr(instance, "subscription", None)

        rep = {
            "id":                  instance.id,
            "account_number":      instance.account_number,
            "organization_code":   instance.organization_code,
            "organization_name":   instance.organization_name,
            "subdomain":           instance.subdomain,
            "schema_name":         instance.schema_name,
            "organization_email":  instance.organization_email or "",
            "phone_number":        instance.phone_number or "",
            "first_name":          instance.first_name,
            "last_name":           instance.last_name,
            "billing_address":     instance.billing_address or "",
            "status":              instance.status,
            "is_active":           instance.is_active,
            "created_at":          instance.created_at.isoformat() if instance.created_at else None,
        }

        if profile:
            rep["profile"] = {
                "location":        profile.location or "",
                "website":         profile.website or "",
                "brand_color":     profile.brand_color or "#042C22",
                "secondary_color": profile.secondary_color or "#69b662",
                "logo":            profile.logo.url if profile.logo else None,
            }

        if subscription:
            rep["subscription"] = {
                "plan":          subscription.plan.name,
                # "billing_cycle": subscription.billing_cycle,
                "start_date":    subscription.start_date.isoformat(),
                "end_date":      subscription.end_date.isoformat(),
                "is_trial":      subscription.is_trial,
                "status":        subscription.subscription_status,
            }

        return rep