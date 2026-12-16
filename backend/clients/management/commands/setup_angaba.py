"""
One-time setup of Angaba's single-organisation deployment.

    python manage.py migrate_schemas --shared
    python manage.py setup_angaba --admin-phone +256700000000 \
        --admin-email ops@angabalokolumcredit.com --admin-first Jane --admin-last Doe

Creates, idempotently:
  1. the public tenant (landing site) with domains <BASE_DOMAIN> (primary) and www.<BASE_DOMAIN>;
  2. the Angaba workspace: schema SINGLE_TENANT_SCHEMA ("angaba"), subdomain
     "admin" — so every `{subdomain}.{BASE_DOMAIN}` link the engine builds for
     staff points at admin.<BASE_DOMAIN> — plus a clients.<BASE_DOMAIN> domain,
     and clients' sign-in link (activation SMS/email) set to clients.<BASE_DOMAIN>;
  3. its first business admin (password printed once, and emailed if email is set up);
  4. an Enterprise subscription with no trial and no billing date, so the
     LendPoint SaaS lifecycle (trial expiry, non-payment suspension) never applies.

Safe to re-run: existing rows are kept, the subscription is re-pinned to Enterprise.
"""
from datetime import date

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

FAR_FUTURE = date(2099, 12, 31)


class Command(BaseCommand):
    help = "Create the public site and the single Angaba workspace."

    def add_arguments(self, parser):
        parser.add_argument("--org-name", default="Angaba Credit")
        parser.add_argument("--admin-phone", required=True, help="International format, e.g. +256700000000")
        parser.add_argument("--admin-email", required=True)
        parser.add_argument("--admin-first", default="Angaba")
        parser.add_argument("--admin-last", default="Admin")

    def handle(self, *args, **opts):
        from clients.models import Client, Domain

        schema = settings.SINGLE_TENANT_SCHEMA
        base = settings.BASE_DOMAIN
        phone = opts["admin_phone"].replace(" ", "")
        if not phone.startswith("+"):
            raise CommandError("--admin-phone must be in international format, e.g. +256700000000")

        # ── 1. Public tenant (landing site) ─────────────────────────────
        public, _ = Client.objects.get_or_create(
            schema_name="public",
            defaults={"subdomain": "www", "organization_name": f"{opts['org_name']} (public site)",
                      "status": Client.Status.ACTIVE},
        )
        for i, host in enumerate((base, f"www.{base}")):
            Domain.objects.get_or_create(domain=host, defaults={"tenant": public, "is_primary": i == 0})
        self.stdout.write(f"Public site: https://{base}")

        # ── 2. Plans (the workspace is pinned to Enterprise) ────────────
        from subscriptions.models.subscription_plans import SubscriptionPlan
        if not SubscriptionPlan.objects.filter(name="Enterprise", is_active=True).exists():
            call_command("seed_plans")
        enterprise = SubscriptionPlan.objects.get(name="Enterprise", is_active=True)

        # ── 3. The workspace ────────────────────────────────────────────
        client = Client.objects.filter(schema_name=schema).first()
        if client is None:
            client = Client.objects.create(
                schema_name=schema,
                subdomain="admin",
                organization_name=opts["org_name"],
                organization_email=opts["admin_email"],
                first_name=opts["admin_first"],
                last_name=opts["admin_last"],
                phone_number=phone,
                plan_slug="enterprise",
                status=Client.Status.PENDING,
                is_active=True,
                # The LendPoint mobile app is not part of this deployment (yet).
                mobile_app_enabled=False,
            )
            self.stdout.write(f"Created workspace '{schema}' — provisioning (migrations take a few minutes)…")
            self._provision(client)
        else:
            self.stdout.write(f"Workspace '{schema}' exists ({client.status}) — keeping it.")
            if client.status != Client.Status.ACTIVE:
                self._provision(client)

        # ── 4. Enterprise, no trial, never billed ───────────────────────
        from subscriptions.models.client_subscription import ClientSubscription
        from subscriptions.preset_service import apply_plan_change
        with transaction.atomic():
            client.refresh_from_db()
            client.trial_ends_at = None
            client.grace_period_ends_at = None
            client.plan_slug = "enterprise"
            # SMS go out on the deployment's own SMS account (env SMS_*), which
            # the engine treats as "the platform account" and caps monthly.
            # Angaba pays its provider directly, so lift the cap.
            client.platform_sms_limit = 1_000_000_000
            client.save(update_fields=["trial_ends_at", "grace_period_ends_at", "plan_slug", "platform_sms_limit"])
            today = timezone.localdate()
            ClientSubscription.objects.update_or_create(
                client=client,
                defaults={
                    "plan": enterprise, "is_trial": False, "is_cancelled": False,
                    "subscription_status": "active", "start_date": today,
                    "end_date": FAR_FUTURE, "next_billing_date": FAR_FUTURE,
                },
            )
            for note in apply_plan_change(client, "enterprise") or []:
                self.stdout.write(f"  • {note}")

        # ── 5. Client portal host + links ───────────────────────────────
        Domain.objects.get_or_create(domain=f"clients.{base}", defaults={"tenant": client, "is_primary": False})
        # Shareholders' portal (shareholders app): same workspace, owners log in here.
        Domain.objects.get_or_create(domain=f"shareholders.{base}", defaults={"tenant": client, "is_primary": False})
        from django_tenants.utils import schema_context
        from settings.models.organization_profile import OrganizationProfile
        with schema_context(client.schema_name):
            profile = OrganizationProfile.objects.first()
            if profile is not None:
                profile.client_sign_in_url = f"https://clients.{base}/login"
                profile.notification_from_email = settings.DEFAULT_FROM_EMAIL
                profile.save(update_fields=["client_sign_in_url", "notification_from_email"])
            else:
                self.stdout.write(self.style.WARNING(
                    "No organization profile yet: open Settings → Organization once, then re-run "
                    "this command to set the clients' sign-in link."))
            # HR: Uganda's standard leave types (Employment Act), once. Staff can change them.
            from hrm.services import load_default_leave_types
            if load_default_leave_types():
                self.stdout.write("  • Loaded the standard leave types (HR → Settings)")

        self.stdout.write(self.style.SUCCESS(
            f"\nDone. Staff: https://admin.{base}  (admin logs in with {phone})\n"
            f"      Clients: https://clients.{base}\n      Shareholders: https://shareholders.{base}\n"
            f"      Site: https://{base}"
        ))

    def _provision(self, client):
        """Run the engine's provisioning pipeline inline (no Celery worker needed)."""
        from lendpoint.celery import app as celery_app
        from onboarding.tasks.create_client_schema import create_client_schema

        celery_app.conf.task_always_eager = True
        celery_app.conf.task_eager_propagates = True
        try:
            create_client_schema.apply(args=[client.id], throw=True)
        finally:
            celery_app.conf.task_always_eager = False

        client.refresh_from_db()
        if client.status != client.Status.ACTIVE:
            raise CommandError(f"Provisioning did not finish: {client.status} — {client.last_error_message}")
        self.stdout.write(self.style.SUCCESS(
            "Workspace provisioned. The admin's starting password went out in the welcome "
            "email/SMS; if email/SMS isn't configured yet, reset it with:\n"
            "  python manage.py changepassword <admin email>"
        ))
