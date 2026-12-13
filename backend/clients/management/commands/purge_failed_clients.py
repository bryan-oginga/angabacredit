"""
Management command: purge_failed_clients

Removes Client records (and their related GlobalUser / Postgres schema) that
never completed onboarding. Targets:

  - PENDING_VERIFICATION  — old flow; email was never clicked, no schema exists
  - ERROR                 — provisioning crashed; schema may be partial
  - CREATING / PROVISIONING that have been stuck for > --stuck-hours (default 2)
  - PENDING with is_active=False stuck for > --stuck-hours

Safe by default: runs in dry-run mode. Pass --force to actually delete.

Usage:
    python manage.py purge_failed_clients                  # dry-run summary
    python manage.py purge_failed_clients --force          # delete
    python manage.py purge_failed_clients --force --stuck-hours 4
"""

import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import connections, transaction
from django.utils import timezone
from django_tenants.utils import schema_context

logger = logging.getLogger(__name__)

# Statuses that are always candidates regardless of age
ALWAYS_STALE = ("pending_verification", "failed")

# Statuses that are candidates only when stuck beyond --stuck-hours
STUCK_STATUSES = ("pending", "creating", "provisioning")


class Command(BaseCommand):
    help = "Purge Client records that failed or stalled during onboarding."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            default=False,
            help="Actually delete records. Without this flag the command only prints what it would do.",
        )
        parser.add_argument(
            "--stuck-hours",
            type=int,
            default=2,
            metavar="N",
            help="Hours after which a PENDING/CREATING/PROVISIONING record is considered stuck (default: 2).",
        )

    def handle(self, *args, **options):
        force = options["force"]
        stuck_hours = options["stuck_hours"]
        cutoff = timezone.now() - timedelta(hours=stuck_hours)

        from clients.models import Client

        # ── Collect candidates ─────────────────────────────────────────
        always_stale_qs = Client.objects.filter(status__in=ALWAYS_STALE)

        stuck_qs = Client.objects.filter(
            status__in=STUCK_STATUSES,
            created_at__lte=cutoff,
        ).exclude(is_active=True, status="pending")
        # Exclude actively-provisioning new signups: those are PENDING + is_active=True
        # created very recently. We only want ones stuck for > stuck_hours.

        candidates = list(always_stale_qs) + list(stuck_qs)

        # Deduplicate (a client could theoretically match both, though unlikely)
        seen = set()
        unique_candidates = []
        for c in candidates:
            if c.pk not in seen:
                seen.add(c.pk)
                unique_candidates.append(c)

        if not unique_candidates:
            self.stdout.write(self.style.SUCCESS("No failed/stalled clients found. Nothing to do."))
            return

        # ── Print summary ──────────────────────────────────────────────
        self.stdout.write(f"\nFound {len(unique_candidates)} candidate(s):\n")
        self.stdout.write(
            f"  {'ID':<6}  {'Status':<24}  {'Schema':<30}  {'Email':<35}  {'Created'}"
        )
        self.stdout.write("  " + "-" * 120)
        for c in unique_candidates:
            self.stdout.write(
                f"  {c.pk:<6}  {c.status:<24}  {c.schema_name or '(none)':<30}  "
                f"{c.organization_email or '(none)':<35}  {c.created_at.strftime('%Y-%m-%d %H:%M UTC')}"
            )

        if not force:
            self.stdout.write(
                self.style.WARNING(
                    f"\nDry-run — nothing deleted. Re-run with --force to purge these {len(unique_candidates)} record(s).\n"
                )
            )
            return

        # ── Delete ─────────────────────────────────────────────────────
        deleted_count = 0
        error_count = 0

        for client in unique_candidates:
            org = client.organization_name
            schema = client.schema_name
            email = client.organization_email

            try:
                # 1. Drop Postgres schema if it was ever created
                if schema:
                    self._drop_schema(schema)

                # 2. Delete GlobalUsers: every row scoped to this tenant's
                #    schema, plus (for older/legacy clients) the single
                #    org-owner row matched by email.
                if schema:
                    self._delete_global_users_for_schema(schema)
                if email:
                    self._delete_global_user(email)

                # 3. Delete Domain records (FK to Client — must go before client)
                with schema_context("public"):
                    client.domains.all().delete()

                # 4. Delete the Client row itself via raw SQL, not the ORM.
                #    integrations.TenantMpesaConfig (a TENANT_APPS model) has a
                #    plain ForeignKey(Client, on_delete=CASCADE) — Django's
                #    deletion Collector doesn't know about django-tenants'
                #    schema separation, so client.delete() always tries to
                #    query integrations_tenantmpesaconfig against whatever
                #    schema is active. That table only exists inside each
                #    tenant's own schema, which by this point either never
                #    existed (never provisioned) or was just dropped above
                #    (DROP SCHEMA ... CASCADE) — either way the query 404s
                #    with UndefinedTable. Domains/GlobalUsers (the only real
                #    public-schema dependents) are already handled above, so
                #    skipping the collector here is safe.
                with schema_context("public"):
                    with connections["default"].cursor() as cursor:
                        cursor.execute("DELETE FROM clients_client WHERE id = %s", [client.pk])

                self.stdout.write(self.style.SUCCESS(f"  ✓  Deleted: {org} ({schema or 'no schema'})"))
                logger.info(f"[purge_failed_clients] Deleted client {org} schema={schema} email={email}")
                deleted_count += 1

            except Exception as exc:
                self.stdout.write(self.style.ERROR(f"  ✗  Failed to delete {org} ({schema}): {exc}"))
                logger.exception(f"[purge_failed_clients] Error deleting client id={client.pk}: {exc}")
                error_count += 1

        self.stdout.write(
            f"\nDone — {deleted_count} deleted, {error_count} error(s).\n"
        )

    # ── Helpers ────────────────────────────────────────────────────────

    def _drop_schema(self, schema_name: str):
        """Drop the Postgres schema and all its tables if it exists."""
        from clients.services.schema_guard import assert_droppable
        assert_droppable(schema_name)
        with connections["default"].cursor() as cursor:
            cursor.execute(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s",
                [schema_name],
            )
            if not cursor.fetchone():
                self.stdout.write(f"     Schema '{schema_name}' does not exist — skipping DROP.")
                return
            # CASCADE drops all tables inside the schema
            cursor.execute(f'DROP SCHEMA "{schema_name}" CASCADE')
            self.stdout.write(f"     Dropped schema '{schema_name}'.")

    def _delete_global_users_for_schema(self, schema_name: str):
        """Delete every GlobalUser exclusively scoped to this tenant's schema."""
        from accounts.services.global_user_cleanup import delete_global_users_for_schema
        deleted = delete_global_users_for_schema(schema_name)
        if deleted:
            self.stdout.write(f"     Deleted {deleted} GlobalUser row(s) for schema '{schema_name}'.")

    def _delete_global_user(self, email: str):
        """Delete the platform-pool GlobalUser for this email, if any."""
        from accounts.models import GlobalUser
        from accounts.services.global_user_cleanup import hard_delete_global_users
        with schema_context("public"):
            queryset = GlobalUser.objects.filter(email=email, tenant_schema__isnull=True)
            if hard_delete_global_users(queryset):
                self.stdout.write(f"     Deleted GlobalUser {email}.")
            else:
                self.stdout.write(f"     No GlobalUser found for {email} — skipping.")
