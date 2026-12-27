"""
Re-post automatic postings that failed (see PostingFailure).

    python manage.py accounting_retry --schema acme

Postings are idempotent per source, so retrying one that later succeeded
on its own is harmless.
"""
from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import schema_context


class Command(BaseCommand):
    help = "Retry failed double-entry postings for one tenant."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)

    def handle(self, *args, schema, **options):
        from clients.models import Client
        if not Client.objects.filter(schema_name=schema).exists():
            raise CommandError(f"No tenant with schema '{schema}'.")

        with schema_context(schema):
            from finance.services import accounting_service as acc
            ok, failing = acc.retry_failed_postings()
            for f, msg in failing:
                self.stderr.write(f"{f.source_type}:{f.source_id} still failing — {msg}")
            self.stdout.write(self.style.SUCCESS(f"Retried: {ok} posted, {len(failing)} still failing."))
