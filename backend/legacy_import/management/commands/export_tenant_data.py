"""
Export everything one organisation has, as a ZIP of CSV files (+ uploaded files).

    python manage.py export_tenant_data --schema mintmine --out /tmp/mintmine.zip --files
"""
from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context

from legacy_import.export import build_export


class Command(BaseCommand):
    help = "Full data export for one tenant (CSV per record type, optionally with uploaded files)."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)
        parser.add_argument("--out", required=True)
        parser.add_argument("--files", action="store_true", help="Include uploaded documents and KYC files.")

    def handle(self, *args, **opts):
        with schema_context(opts["schema"]), open(opts["out"], "wb") as fh:
            summary = build_export(fh, include_files=opts["files"])
        for name, count in summary["tables"].items():
            self.stdout.write(f"  {name:<34} {count}")
        if opts["files"]:
            self.stdout.write(f"  files: {summary['files']}, unreadable: {len(summary['missing_files'])}")
        self.stdout.write(self.style.SUCCESS(f"Wrote {opts['out']}"))
