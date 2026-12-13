"""
migrate_tenants_safe
──────────────────────────────────────────────────────────────────────────────
Safe alternative to `migrate_schemas --tenant`.

Problems with bare `migrate_schemas`:
  - Iterates ALL Client rows regardless of status.
  - If any tenant's Postgres schema is missing (orphaned Client record from a
    failed provisioning run), Django-tenants raises ProgrammingError and
    migrate_schemas crashes — aborting migrations for ALL remaining tenants.
    On a deploy this takes down the entire app.

This command:
  1. Runs shared migrations first (same as `migrate_schemas --shared`).
  2. Queries every Client from the public schema.
  3. For each tenant, checks information_schema.schemata to confirm the
     Postgres schema actually exists before touching it.
  4. Skips (with a WARNING) any tenant whose schema is missing or whose
     status is ERROR/CREATING — those are handled by the provisioning task.
  5. Migrates each surviving schema individually in a try/except so a single
     broken tenant cannot abort the others.
  6. Prints a final summary: total / skipped / migrated / failed.

Usage:
    python manage.py migrate_tenants_safe
    python manage.py migrate_tenants_safe --skip-shared   # shared already ran
"""

import logging
from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.db import connections

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Migrate all tenant schemas safely — skips missing schemas instead of crashing."

    def add_arguments(self, parser):
        parser.add_argument(
            "--skip-shared",
            action="store_true",
            default=False,
            help="Skip the shared-schema migration step (useful if already run).",
        )

    def handle(self, *args, **options):
        skip_shared = options["skip_shared"]

        # ── Step 1: Shared migrations ─────────────────────────────────────────
        if not skip_shared:
            self.stdout.write(self.style.MIGRATE_HEADING("=== Shared schema migrations ==="))
            try:
                call_command(
                    "migrate_schemas",
                    shared=True,
                    interactive=False,
                    verbosity=1,
                )
                self.stdout.write(self.style.SUCCESS("✅ Shared migrations done"))
            except Exception as exc:
                self.stderr.write(self.style.ERROR(f"❌ Shared migration failed: {exc}"))
                logger.critical("migrate_tenants_safe: shared migration failed", exc_info=True)
                raise SystemExit(1)

        # ── Step 2: Collect all tenant clients ────────────────────────────────
        from django_tenants.utils import schema_context
        from clients.models import Client

        with schema_context("public"):
            all_clients = list(
                Client.objects.exclude(schema_name="public").values(
                    "id", "schema_name", "subdomain", "organization_name", "status"
                )
            )

        total   = len(all_clients)
        skipped = 0
        migrated = 0
        failed  = 0

        self.stdout.write(
            self.style.MIGRATE_HEADING(f"\n=== Tenant migrations — {total} tenant(s) found ===")
        )

        # ── Step 3: Fetch all existing schemas once (one DB round-trip) ───────
        with connections["default"].cursor() as cursor:
            cursor.execute(
                "SELECT schema_name FROM information_schema.schemata"
            )
            existing_schemas = {row[0] for row in cursor.fetchall()}

        # ── Step 4: Migrate each tenant individually ──────────────────────────
        for tenant in all_clients:
            schema  = tenant["schema_name"]
            subdomain = tenant["subdomain"]
            name    = tenant["organization_name"]
            status  = tenant["status"]

            label = f"[{subdomain}] {name}"

            # ── 4a: Skip tenants whose schema doesn't exist in Postgres ───────
            if schema not in existing_schemas:
                self.stderr.write(
                    self.style.WARNING(
                        f"⚠️  SKIP {label} — schema '{schema}' does not exist in Postgres. "
                        "The provisioning task has not completed or failed. "
                        "This tenant will be migrated automatically when provisioning succeeds."
                    )
                )
                logger.warning(
                    "migrate_tenants_safe: schema '%s' missing for tenant %s (status=%s) — skipping",
                    schema, subdomain, status,
                )
                skipped += 1
                continue

            # ── 4b: Skip tenants in error/creating state ───────────────────
            if status in ("error", "creating"):
                self.stderr.write(
                    self.style.WARNING(
                        f"⚠️  SKIP {label} — status is '{status}'. "
                        "Provisioning is still in progress or failed. Skipping."
                    )
                )
                logger.warning(
                    "migrate_tenants_safe: tenant %s has status '%s' — skipping",
                    subdomain, status,
                )
                skipped += 1
                continue

            # ── 4c: Attempt migration ──────────────────────────────────────
            try:
                self.stdout.write(f"  ⏳ Migrating {label} (schema: {schema})…")
                call_command(
                    "migrate_schemas",
                    schema_name=schema,
                    tenant=True,
                    interactive=False,
                    verbosity=0,
                )
                self.stdout.write(self.style.SUCCESS(f"  ✅ {label}"))
                logger.info("migrate_tenants_safe: migrated schema '%s'", schema)
                migrated += 1
            except Exception as exc:
                self.stderr.write(
                    self.style.ERROR(
                        f"  ❌ FAILED {label}: {exc}"
                    )
                )
                logger.error(
                    "migrate_tenants_safe: migration failed for schema '%s': %s",
                    schema, exc, exc_info=True,
                )
                failed += 1
                # Continue to the next tenant — do NOT raise

        # ── Step 5: Summary ───────────────────────────────────────────────────
        self.stdout.write("")
        self.stdout.write(
            self.style.MIGRATE_HEADING(
                f"=== Migration summary: "
                f"{migrated} migrated, {skipped} skipped, {failed} failed "
                f"(of {total} tenants) ==="
            )
        )

        if failed:
            logger.error(
                "migrate_tenants_safe: %d tenant(s) failed migration. "
                "Check logs above for details.",
                failed,
            )
        if skipped:
            logger.warning(
                "migrate_tenants_safe: %d tenant(s) skipped (missing schema or error status). "
                "They will migrate automatically when provisioning completes.",
                skipped,
            )
