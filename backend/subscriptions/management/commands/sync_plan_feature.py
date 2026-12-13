"""
Bring existing workspaces in line after a feature's plan presets change.

    manage.py sync_plan_feature ussd                  # every workspace
    manage.py sync_plan_feature ussd --schema jomoaa  # one
    manage.py sync_plan_feature ussd --dry-run

Only the named feature keys are touched: each is set to what the workspace's
plan now gives it, with the trial exclusions and the workspace's own
super-admin overrides applied on top — exactly as apply_plan_feature_preset
would, but without rewriting any other feature.
"""
from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context

from clients.models.client import Client
from subscriptions.preset_service import active_overrides
from subscriptions.presets import TRIAL_EXCLUDED_FEATURES, get_preset


class Command(BaseCommand):
    help = "Set feature key(s) on existing workspaces to what their plan now includes"

    def add_arguments(self, parser):
        parser.add_argument("features", nargs="+", help="Feature keys, e.g. ussd bank_integrations")
        parser.add_argument("--schema", help="Only this workspace")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, features, schema=None, dry_run=False, **options):
        from settings.models.tenant_features import TenantFeatures

        clients = Client.objects.exclude(schema_name="public")
        if schema:
            clients = clients.filter(schema_name=schema)
        changed = 0
        for client in clients:
            preset = get_preset((client.plan_slug or "").strip())["features"]
            if not preset:
                self.stdout.write(f"  skip {client.schema_name}: no plan")
                continue
            wanted = {k: bool(preset.get(k, False)) for k in features}
            if client.trial_ends_at is not None:
                wanted.update({k: False for k in TRIAL_EXCLUDED_FEATURES if k in wanted})
            wanted.update({k: v for k, v in active_overrides(client).items() if k in wanted})
            try:
                with schema_context(client.schema_name):
                    tf = TenantFeatures.objects.filter(pk=1).first()
                    if tf is None:
                        self.stdout.write(f"  skip {client.schema_name}: no features row yet")
                        continue
                    diff = {k: v for k, v in wanted.items() if tf.features.get(k) != v}
                    if not diff:
                        continue
                    self.stdout.write(f"  {client.schema_name}: {diff}")
                    changed += 1
                    if not dry_run:
                        tf.features = {**tf.features, **diff}
                        tf.save(update_fields=["features", "updated_at"])
            except Exception as e:
                self.stderr.write(f"  {client.schema_name}: failed — {e}")
        verb = "would change" if dry_run else "changed"
        self.stdout.write(self.style.SUCCESS(f"{changed} workspace(s) {verb}."))
