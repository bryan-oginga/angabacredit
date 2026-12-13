"""
python manage.py backfill_tenant_labels [--dry-run]

Existing tenants created before TenantFeatures/plan presets existed (or
before plan_slug was set) never got their TenantFeatures.labels populated,
so the frontend falls back to the hardcoded "Member" terminology regardless
of org type (chama/sacco vs microfinance).

This re-runs apply_plan_feature_preset() for every tenant that has a
plan_slug, so labels/features get backfilled to match their plan. Safe to
run multiple times. Tenants with no plan_slug are reported but skipped —
set Client.plan_slug for those first (via shell_plus or Django admin), then
re-run this command.
"""

from django.core.management.base import BaseCommand
from clients.models import Client
from subscriptions.preset_service import apply_plan_feature_preset


class Command(BaseCommand):
    help = "Backfill TenantFeatures (labels/features) for existing tenants based on their plan_slug"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Report what would change without writing")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        clients = Client.objects.exclude(schema_name="public")

        updated, skipped = 0, []

        for client in clients:
            plan_slug = (client.plan_slug or "").strip().lower()
            if not plan_slug:
                skipped.append(client)
                continue

            if dry_run:
                self.stdout.write(f"  Would update: {client.organization_name} ({client.schema_name}) plan={plan_slug}")
            else:
                apply_plan_feature_preset(client)
                self.stdout.write(f"  Updated: {client.organization_name} ({client.schema_name}) plan={plan_slug}")
            updated += 1

        self.stdout.write(self.style.SUCCESS(f"\n{updated} tenant(s) {'would be ' if dry_run else ''}updated."))

        if skipped:
            self.stdout.write(self.style.WARNING(f"\n{len(skipped)} tenant(s) skipped — no plan_slug set:"))
            for client in skipped:
                self.stdout.write(f"  - {client.organization_name} ({client.schema_name})")
            self.stdout.write(
                "\nSet plan_slug on these Client rows (microfinance/professional/enterprise), "
                "then re-run this command."
            )
