# tenant_accounts/management/commands/create_business_admin.py

from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import schema_context, get_tenant_model
from getpass import getpass
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Create a Business Admin inside a specific tenant schema"

    def add_arguments(self, parser):
        parser.add_argument(
            "--schema",
            type=str,
            help="Tenant schema name (e.g. 'acme_sacco')",
        )
        parser.add_argument("--first-name", type=str)
        parser.add_argument("--last-name",  type=str)
        parser.add_argument("--phone",      type=str)
        parser.add_argument("--email",      type=str)

    def handle(self, *args, **options):
        try:
            # ── 1. Resolve schema ──────────────────────────────────────
            schema = options.get("schema") or self._prompt("Tenant schema name")
            self._validate_schema(schema)

            with schema_context(schema):
                self.stdout.write(self.style.NOTICE(
                    f"\n=== Creating Business Admin in schema: '{schema}' ==="
                ))

                # ── 2. Collect fields ──────────────────────────────────
                first_name = options.get("first_name") or self._prompt("First name")
                last_name  = options.get("last_name")  or self._prompt("Last name")
                phone      = options.get("phone")      or self._prompt("Phone number")
                email      = options.get("email")      or self._prompt_optional("Email (optional, press Enter to skip)")
                password   = self._get_password()

                # ── 3. Delegate entirely to TenantUserManager ──────────
                from tenant_accounts.models import TenantUser

                admin = TenantUser.objects.create_business_admin(
                    first_name=first_name,
                    last_name=last_name,
                    phone_number=phone,
                    email=email or None,
                    password=password,
                )

                self.stdout.write(self.style.SUCCESS(
                    f"\n✅ Business Admin created successfully!"
                    f"\n   Name:     {admin.full_name}"
                    f"\n   Staff ID: {admin.staff_id}"
                    f"\n   Phone:    {admin.phone_number}"
                    f"\n   Email:    {admin.email or '—'}"
                    f"\n   Schema:   {schema}"
                ))

        except ValueError as e:
            raise CommandError(str(e))
        except Exception as e:
            logger.exception("Failed to create business admin")
            raise CommandError(str(e))

    # ── Validation ────────────────────────────────────────────────────

    def _validate_schema(self, schema):
        """Ensure the tenant schema actually exists before switching into it."""
        Client = get_tenant_model()
        # This runs in the public schema (default before schema_context)
        if not Client.objects.filter(schema_name=schema).exists():
            raise CommandError(
                f"No tenant found with schema_name='{schema}'. "
                f"Run `python manage.py list_tenants` to see available schemas."
            )

    # ── Prompts ───────────────────────────────────────────────────────

    def _prompt(self, label):
        value = input(f"{label}: ").strip()
        while not value:
            print("⚠️  This field is required.")
            value = input(f"{label}: ").strip()
        return value

    def _prompt_optional(self, label):
        return input(f"{label}: ").strip() or None

    def _get_password(self):
        while True:
            password = getpass("Password: ")
            confirm  = getpass("Confirm password: ")
            if not password:
                print("⚠️  Password cannot be empty.")
            elif password != confirm:
                print("⚠️  Passwords do not match. Please try again.")
            else:
                return password