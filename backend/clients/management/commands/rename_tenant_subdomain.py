"""
Management command: rename_tenant_subdomain

CLI wrapper around clients.services.tenant_subdomain_service.TenantSubdomainService
— see that module's docstring for why a tenant's subdomain can't just be
edited directly, and exactly what moving one involves.

Safe by default: runs in dry-run mode. Pass --force to actually execute.

Usage:
    python manage.py rename_tenant_subdomain <current-subdomain-or-schema> <new-subdomain>
    python manage.py rename_tenant_subdomain miliki-old miliki --force

Also available from the super-admin panel (Client detail page → Change
Subdomain) via PATCH /api/v1/clients/<id>/subdomain/, which calls the same
service — use whichever is more convenient.
"""

from django.core.management.base import BaseCommand, CommandError

from clients.services.tenant_subdomain_service import TenantSubdomainService


class Command(BaseCommand):
    help = "Move a tenant to a new subdomain: renames its Postgres schema and every place the old schema name is stored."

    def add_arguments(self, parser):
        parser.add_argument("current", help="Current subdomain or schema_name of the tenant to move.")
        parser.add_argument("new_subdomain", help="New subdomain, e.g. 'miliki'.")
        parser.add_argument(
            "--force",
            action="store_true",
            default=False,
            help="Actually perform the rename. Without this flag the command only prints what it would do.",
        )

    def handle(self, *args, **options):
        current = options["current"].strip().lower()
        new_subdomain = options["new_subdomain"].strip().lower()
        force = options["force"]

        from clients.models import Client

        client = (
            Client.objects.filter(subdomain=current).first()
            or Client.objects.filter(schema_name=current).first()
        )
        if client is None:
            raise CommandError(f"No Client found with subdomain or schema_name '{current}'.")

        try:
            plan = TenantSubdomainService.plan_rename(client, new_subdomain)
        except ValueError as exc:
            raise CommandError(str(exc))

        self.stdout.write(f"\nTenant: {client.organization_name} ({client.account_number})")
        self.stdout.write(f"  subdomain:    {plan['old_subdomain']!r} -> {plan['new_subdomain']!r}")
        self.stdout.write(f"  schema_name:  {plan['old_schema']!r} -> {plan['new_schema']!r}")
        self.stdout.write(f"  GlobalUser rows to repoint (tenant_schema): {plan['user_count']}")
        self.stdout.write(f"  PublicMemberIndex rows to repoint (tenant_schema): {plan['index_count']}")
        self.stdout.write(f"  Domain -> {plan['new_domain']!r}")
        self.stdout.write(
            self.style.WARNING(
                "\nEvery currently logged-in user of this tenant will be signed out "
                "(their JWT's 'schema' claim will no longer match) and must log in again."
            )
        )

        if not force:
            self.stdout.write(self.style.WARNING("\nDry-run — nothing changed. Re-run with --force to apply.\n"))
            return

        TenantSubdomainService.rename(client, new_subdomain, performed_by="cli")

        self.stdout.write(
            self.style.SUCCESS(
                f"\nDone. {client.organization_name} is now served at https://{plan['new_domain']}\n"
            )
        )
