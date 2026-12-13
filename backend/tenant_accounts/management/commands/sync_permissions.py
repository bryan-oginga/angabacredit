from django.apps import apps
from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand
from django_tenants.utils import get_tenant_model, schema_context


class Command(BaseCommand):
    help = "Re-sync allowed_apps and allowed_actions for all TenantUsers across all schemas"

    def add_arguments(self, parser):
        parser.add_argument(
            "--schema",
            type=str,
            help="Sync only a specific tenant schema (omit to sync all tenants)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print what would be changed without writing to the DB",
        )

    def handle(self, *args, **options):
        TenantModel = get_tenant_model()
        dry_run = options["dry_run"]
        target_schema = options.get("schema")

        tenants = TenantModel.objects.exclude(schema_name="public")
        if target_schema:
            tenants = tenants.filter(schema_name=target_schema)

        if not tenants.exists():
            self.stdout.write(self.style.WARNING("No matching tenants found."))
            return

        for tenant in tenants:
            self.stdout.write(f"\nSchema: {tenant.schema_name}")
            try:
                with schema_context(tenant.schema_name):
                    self._sync_schema(dry_run)
            except Exception as exc:
                self.stdout.write(
                    self.style.ERROR(f"  FAILED: {exc}")
                )

    def _sync_schema(self, dry_run):
        from tenant_accounts.models import TenantUser
        from tenant_accounts.managers.tenant_user import TenantUserManager
        from tenant_accounts.policy.role_policy import ROLE_POLICY

        users = TenantUser.objects.all()
        if not users.exists():
            self.stdout.write("  No TenantUsers found.")
            return

        mgr = TenantUserManager()
        mgr.model = TenantUser

        for tenant_user in users:
            config = ROLE_POLICY.get(tenant_user.role)
            if not config:
                self.stdout.write(
                    self.style.WARNING(
                        f"  [{tenant_user.staff_id}] unknown role '{tenant_user.role}' — skipped"
                    )
                )
                continue

            expected_apps    = config["apps"]
            expected_actions = config["actions"]

            # Expected Permission codenames: standard {action}_{model} for
            # every model under an allowed app, plus each custom_perms
            # entry's codename half.
            expected_codenames = set()
            for app_label in expected_apps:
                try:
                    app = apps.get_app_config(app_label)
                    for model in app.get_models():
                        for action in expected_actions:
                            expected_codenames.add(f"{action}_{model._meta.model_name}")
                except LookupError:
                    pass
            expected_codenames.update(
                p.split(".")[1] for p in config.get("custom_perms", [])
            )
            actual_codenames = set(
                tenant_user.user.user_permissions.values_list("codename", flat=True)
            )

            apps_ok    = set(tenant_user.allowed_apps)    == set(expected_apps)
            actions_ok = set(tenant_user.allowed_actions) == set(expected_actions)
            # Only counts codenames that actually resolve to a real
            # Permission row — comparing against every expected_codename
            # verbatim would re-flag roles forever if a custom_perm was
            # declared before its model permission was migrated in.
            resolvable_codenames = set(
                Permission.objects.filter(codename__in=expected_codenames)
                .values_list("codename", flat=True)
            )
            perms_ok = actual_codenames == resolvable_codenames

            if apps_ok and actions_ok and perms_ok:
                self.stdout.write(
                    f"  [{tenant_user.staff_id}] role={tenant_user.role} — already in sync"
                )
                continue

            self.stdout.write(
                self.style.NOTICE(
                    f"  [{tenant_user.staff_id}] role={tenant_user.role} — "
                    f"apps {list(tenant_user.allowed_apps)} → {expected_apps} | "
                    f"actions {list(tenant_user.allowed_actions)} → {expected_actions} | "
                    f"missing perms: {sorted(resolvable_codenames - actual_codenames)}"
                )
            )

            if not dry_run:
                try:
                    mgr._assign_permissions(tenant_user)
                    self.stdout.write(
                        self.style.SUCCESS(f"  [{tenant_user.staff_id}] synced ✓")
                    )
                except Exception as exc:
                    self.stdout.write(
                        self.style.ERROR(f"  [{tenant_user.staff_id}] FAILED: {exc}")
                    )

        if dry_run:
            self.stdout.write(self.style.WARNING("  Dry-run — no changes written."))
