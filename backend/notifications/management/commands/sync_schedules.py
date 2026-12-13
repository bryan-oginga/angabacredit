import logging

from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context, get_tenant_model
from django_tenants.management.commands import InteractiveTenantOption

from automations.models import ScheduledJob
from automations.utils.job_registry import JOB_REGISTRY

logger = logging.getLogger("notifications.management")


class Command(BaseCommand):
    help = "Bootstrap and sync ScheduledJob rows to django-celery-beat for all (or one) tenant."

    def add_arguments(self, parser):
        parser.add_argument(
            "--tenant",
            type=str,
            help="Schema name of a specific tenant to sync (default: all tenants)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview what would be created/updated without making changes",
        )

    def handle(self, *args, **options):
        Tenant = get_tenant_model()
        dry_run = options["dry_run"]
        target_schema = options.get("tenant")

        tenants = Tenant.objects.exclude(schema_name="public")
        if target_schema:
            tenants = tenants.filter(schema_name=target_schema)
            if not tenants.exists():
                self.stderr.write(self.style.ERROR(f"Tenant '{target_schema}' not found."))
                return

        self.stdout.write(self.style.HTTP_INFO(
            f"\n{'[DRY RUN] ' if dry_run else ''}Syncing {tenants.count()} tenant(s)...\n"
        ))

        total_created = 0
        total_updated = 0

        for tenant in tenants:
            self.stdout.write(f"  → Tenant: {tenant.schema_name}")
            created, updated = self._sync_tenant(tenant, dry_run)
            total_created += created
            total_updated += updated
            self.stdout.write(
                f"     created={created}  updated={updated}"
            )

        self.stdout.write(self.style.SUCCESS(
            f"\nDone. Total created={total_created}, updated={total_updated}\n"
        ))

    def _sync_tenant(self, tenant, dry_run: bool):
        created = 0
        updated = 0

        with schema_context(tenant.schema_name):
            existing = {j.job_key: j for j in ScheduledJob.objects.all()}

            for key, config in JOB_REGISTRY.items():
                if key not in existing:
                    if not dry_run:
                        job = ScheduledJob.objects.create(
                            job_key=key,
                            enabled=config.get("default_enabled", True),
                            time_of_day=config.get("default_time_of_day", "08:00"),
                            day_of_week=config.get("default_day_of_week"),
                            day_of_month=config.get("default_day_of_month"),
                            frequency=config.get("default_frequency"),
                            days_before_due=config.get("default_days_before_due"),
                        )
                        # save() triggers post_save signal → sync_to_celery
                    created += 1
                    self.stdout.write(f"     + Created '{key}'")
                else:
                    job = existing[key]
                    if not dry_run:
                        # Re-sync to Beat in case PeriodicTask was deleted
                        with schema_context("public"):
                            job.sync_to_celery(tenant.schema_name)
                    updated += 1

        return created, updated