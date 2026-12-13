"""
Move a tenant onto a plan — the command-line twin of the admin's
Subscriptions → change plan.

    python manage.py change_plan --schema jomoaa --plan professional
    python manage.py change_plan --schema acme --plan starter

Sets the subscription's plan (keeping its trial status and dates), then the
tenant's plan features, Main Branch (multi-branch plans) and double-entry
books (plans with full accounting, when the tenant has no money history yet).
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

PLAN_NAMES = {"starter": "Starter", "professional": "Professional", "enterprise": "Enterprise"}


class Command(BaseCommand):
    help = "Change a tenant's subscription plan and apply its features."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True, help="Tenant schema name, e.g. jomoaa")
        parser.add_argument("--plan", required=True, choices=sorted(PLAN_NAMES), help="Plan to move to")

    def handle(self, *args, schema, plan, **options):
        from clients.models import Client
        from subscriptions.models.client_subscription import ClientSubscription
        from subscriptions.models.subscription_plans import SubscriptionPlan
        from subscriptions.preset_service import apply_plan_change
        from subscriptions.presets import slug_for_plan_name

        client = Client.objects.filter(schema_name=schema).first()
        if client is None:
            raise CommandError(f"No tenant with schema '{schema}'.")
        plan_row = SubscriptionPlan.objects.filter(name=PLAN_NAMES[plan], is_active=True).first()
        if plan_row is None:
            raise CommandError(f"Plan '{PLAN_NAMES[plan]}' not found — run `manage.py seed_plans` first.")

        with transaction.atomic():
            sub = ClientSubscription.objects.filter(client=client).first()
            old = sub.plan.name if sub else "none"
            if sub is not None:
                sub.plan = plan_row
                sub.save(update_fields=["plan"])
            notes = apply_plan_change(client, slug_for_plan_name(plan_row.name))

        self.stdout.write(self.style.SUCCESS(
            f"{client.organization_name} ({schema}): {old} → {plan_row.name}"
            + ("" if sub else " (no subscription row — only features changed)")
        ))
        for note in notes:
            self.stdout.write(f"  • {note}")
        self.stdout.write("Users should log out and back in to see the new menus.")
