"""
python manage.py backfill_plan_slug [--dry-run]

Clients created via OnboardClientSerializer (admin onboarding) before the
fix in clients/api/serializers/onboard_client.py never had Client.plan_slug
set, even though they have a ClientSubscription pointing at a real
SubscriptionPlan. That leaves TenantFeatures empty (fail-open) — see the
"[Preset] Client ... has no plan_slug" warning in subscriptions/preset_service.py.

This derives plan_slug from each affected client's subscription
(ClientSubscription.plan.name.lower()) and, where that matches a known
preset, sets it and re-applies the feature preset. Clients with no
subscription, or whose plan name doesn't match a known preset slug, are
reported and skipped — set Client.plan_slug manually for those.
"""

from django.core.management.base import BaseCommand
from django.db.models import Q
from clients.models import Client
from subscriptions.presets import PLAN_PRESETS
from subscriptions.preset_service import apply_plan_feature_preset


class Command(BaseCommand):
    help = "Backfill Client.plan_slug from ClientSubscription.plan for clients missing it"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Report what would change without writing")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        clients = Client.objects.exclude(schema_name="public").filter(
            Q(plan_slug__isnull=True) | Q(plan_slug="")
        )

        updated, skipped = 0, []

        for client in clients:
            subscription = getattr(client, "subscription", None)
            if not subscription:
                skipped.append((client, "no subscription"))
                continue

            plan_slug = subscription.plan.name.strip().lower()
            if plan_slug not in PLAN_PRESETS:
                if subscription.plan.is_trial:
                    # Trial plan has no dedicated preset (seed_plans.py) — default
                    # to microfinance's broad feature set for trial signups.
                    plan_slug = "microfinance"
                else:
                    skipped.append((client, f"plan name '{subscription.plan.name}' has no matching preset"))
                    continue

            if dry_run:
                self.stdout.write(f"  Would set: {client.organization_name} ({client.schema_name}) plan_slug={plan_slug}")
            else:
                client.plan_slug = plan_slug
                client.save(update_fields=["plan_slug"])
                apply_plan_feature_preset(client)
                self.stdout.write(f"  Updated: {client.organization_name} ({client.schema_name}) plan_slug={plan_slug}")
            updated += 1

        self.stdout.write(self.style.SUCCESS(f"\n{updated} client(s) {'would be ' if dry_run else ''}updated."))

        if skipped:
            self.stdout.write(self.style.WARNING(f"\n{len(skipped)} client(s) skipped:"))
            for client, reason in skipped:
                self.stdout.write(f"  - {client.organization_name} ({client.schema_name}): {reason}")
            self.stdout.write(
                "\nSet Client.plan_slug manually for these (microfinance/professional/enterprise), "
                "then run backfill_tenant_labels."
            )
