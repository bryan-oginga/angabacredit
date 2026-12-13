import logging
from celery import shared_task
from django.db import transaction, connections
from django.core.management import call_command
from django.utils import timezone
from django_tenants.utils import schema_context

from datetime import timedelta
from clients.models import Client, Domain
from onboarding.utils.client_onboarding import check_client_exists, setup_tenant_defaults
from onboarding.utils.ws_status import push_status
from onboarding.tasks.create_business_admin import create_business_admin
from django.conf import settings
from clients.services.domain_service import DomainService


logger = logging.getLogger("clients")
BASE_DOMAIN = settings.BASE_DOMAIN

# Must stay >= clients.tasks.reprovision_stuck_tenants._STUCK_CREATING_MINUTES.
# A client already in CREATING/PROVISIONING within this window is assumed to
# have a live worker on it (duplicate dispatch); past it, the worker is
# assumed dead and this run is treated as the legitimate re-provisioning.
_DUPLICATE_RUN_GRACE_MINUTES = 30


# ─── Main provisioning task ───────────────────────────────────────────────────

@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={"max_retries": 3, "countdown": 60})
def create_client_schema(self, client_id):
    """
    Tenant provisioning pipeline:
      1. Lock + mark CREATING
      2. Create Postgres schema
      3. Run tenant migrations
      4. Mark PROVISIONING
      5. Create primary domain
      6. Setup tenant defaults
      7. Kick off admin-user creation
      8. Mark ACTIVE
    A WebSocket push is sent after every meaningful state change so the
    frontend ProvisioningOverlay updates in real time.
    """
    try:
        # ── Step 1: Fetch, lock, and mark CREATING ────────────────────
        with schema_context("public"):
            client = check_client_exists(client_id)
            if not client:
                logger.error(f"[Provisioning] Client {client_id} not found — aborting")
                push_status(client_id, "failed", "Client record not found.", error="Client not found")
                return f"Client {client_id} not found"

            with transaction.atomic():
                locked_client = Client.objects.select_for_update().get(pk=client_id)
                if locked_client.status == Client.Status.ACTIVE:
                    logger.info(f"[Provisioning] Client {locked_client.subdomain} already active — skipping")
                    return f"Client {locked_client.subdomain} already active"

                if locked_client.status in (Client.Status.CREATING, Client.Status.PROVISIONING):
                    started = locked_client.provisioning_started_at
                    grace_cutoff = timezone.now() - timedelta(minutes=_DUPLICATE_RUN_GRACE_MINUTES)
                    if started and started > grace_cutoff:
                        # Another invocation (duplicate dispatch, or a retry that
                        # overlapped with a still-running attempt) is already
                        # provisioning this client — proceeding here would race
                        # it on the same Postgres schema DDL. Skip; whichever
                        # invocation finishes first wins.
                        logger.warning(
                            f"[Provisioning] Client {locked_client.subdomain} already "
                            f"{locked_client.status} (started {started}) — likely a "
                            "concurrent/duplicate run, skipping"
                        )
                        return f"Client {locked_client.subdomain} provisioning already in progress"
                    logger.warning(
                        f"[Provisioning] Client {locked_client.subdomain} stuck in "
                        f"{locked_client.status} since {started} — treating prior "
                        "worker as dead, re-provisioning"
                    )

                locked_client.status = Client.Status.CREATING
                locked_client.provisioning_started_at = timezone.now()
                locked_client.last_error_message = None
                locked_client.save(update_fields=["status", "provisioning_started_at", "last_error_message"])

        push_status(client_id, "creating", "Creating database schema…")

        schema_name = client.schema_name

        # ── Step 2: Create Postgres schema if absent ──────────────────
        # Each CREATE SCHEMA is auto-committed by Postgres (DDL is not
        # transactional across schema creation + subsequent DML in django-tenants).
        # We check existence first so retries are idempotent.
        with connections["default"].cursor() as cursor:
            cursor.execute(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s",
                [schema_name],
            )
            if not cursor.fetchone():
                cursor.execute(f'CREATE SCHEMA "{schema_name}"')
                logger.info(f"[Provisioning] Created schema '{schema_name}'")
            else:
                logger.info(f"[Provisioning] Schema '{schema_name}' already exists — skipping CREATE")

        # ── Step 3: Close stale connections before migrations ─────────
        connections.close_all()

        # ── Step 4: Apply tenant-scoped migrations ────────────────────
        logger.info(f"[Provisioning] Applying migrations for '{schema_name}'")
        call_command(
            "migrate_schemas",
            schema_name=schema_name,
            tenant=True,
            interactive=False,
            verbosity=1,
        )
        logger.info(f"[Provisioning] Migrations applied to '{schema_name}'")

        # ── Step 5: Mark PROVISIONING (migrations done, seeding next) ─
        with schema_context("public"):
            with transaction.atomic():
                client.refresh_from_db()
                client.status = Client.Status.PROVISIONING
                client.save(update_fields=["status"])

        push_status(client_id, "provisioning", "Seeding initial data…")

        # ── Step 6: Create primary domain ─────────────────────────────
        with schema_context("public"):
            with transaction.atomic():
                domain_service = DomainService()
                domain_service.create_tenant_domain(client)

        # ── Step 7: Setup tenant defaults (runs inside tenant schema) ─
        setup_tenant_defaults(client)

        # ── Step 7a: Create trial subscription ────────────────────────
        with schema_context("public"):
            try:
                from subscriptions.services import SubscriptionService
                subscription = SubscriptionService().ensure_trial(client)
                logger.info(f"[Provisioning] Trial subscription created for {client.subdomain}")
            except Exception as sub_exc:
                logger.warning(f"[Provisioning] Could not create trial subscription: {sub_exc}")

        # ── Step 7b: Set trial_ends_at (7-day trial) ──────────────────
        with schema_context("public"):
            with transaction.atomic():
                client.refresh_from_db()
                if not client.trial_ends_at:
                    client.trial_ends_at = timezone.now() + timedelta(days=7)
                    client.save(update_fields=["trial_ends_at"])
            logger.info(f"[Provisioning] trial_ends_at set for {client.subdomain}: {client.trial_ends_at}")

        # ── Step 7c: Apply plan feature preset ────────────────────────
        try:
            from subscriptions.preset_service import apply_plan_feature_preset
            apply_plan_feature_preset(client)
        except Exception as preset_exc:
            logger.warning(f"[Provisioning] Could not apply plan preset: {preset_exc}")

        # ── Step 7c-bis: Main Branch for multi-branch plans ───────────
        try:
            from settings.models.tenant_features import TenantFeatures
            from branch.utils import get_or_create_main_branch
            with schema_context(client.schema_name):
                if TenantFeatures.for_tenant().features.get("multi_branch"):
                    get_or_create_main_branch()
        except Exception as branch_exc:
            logger.warning(f"[Provisioning] Could not create Main Branch: {branch_exc}")

        # ── Step 7d: Double-entry accounting on from day one ──────────
        # Brand-new tenants only — existing tenants are opted in separately
        # with `manage.py enable_accounting` (which replays their history).
        try:
            from finance.services.accounting_service import enable_for_new_tenant
            with schema_context(client.schema_name):
                enable_for_new_tenant()
        except Exception as acct_exc:
            logger.warning(f"[Provisioning] Could not enable accounting: {acct_exc}")

        # ── Step 8: Create tenant admin user (async sub-task) ─────────
        # Schema/data provisioning is done, but the tenant has no usable
        # login until this succeeds — it owns the ACTIVE transition and
        # the "live and ready" push, not this task. See
        # create_business_admin.py for the success/failure handling.
        create_business_admin.apply_async(kwargs={"client_id": client.id})

        push_status(client_id, "provisioning", "Finishing setup — creating admin account…")
        logger.info(f"[Provisioning] Client {client.subdomain} schema ready, admin creation queued")
        return f"Client {client.subdomain} schema provisioned, admin creation queued"

    except Exception as exc:
        error_msg = str(exc)
        logger.error(f"[Provisioning] Error provisioning client {client_id}: {exc}", exc_info=True)

        # Mark client as ERROR and surface the message
        try:
            with schema_context("public"):
                with transaction.atomic():
                    failed_client = Client.objects.get(pk=client_id)
                    failed_client.status = Client.Status.ERROR
                    failed_client.last_error_message = error_msg
                    failed_client.save(update_fields=["status", "last_error_message"])
        except Exception as cleanup_exc:
            logger.error(f"[Provisioning] Failed to mark client {client_id} as error: {cleanup_exc}")

        push_status(client_id, "failed", "Provisioning failed. Please contact support.", error=error_msg)

        # Celery will retry up to max_retries — raise so it knows to retry
        raise self.retry(exc=exc, countdown=30)