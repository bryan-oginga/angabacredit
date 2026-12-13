"""
python manage.py migrate_legacy_media_to_cloudinary --dry-run
python manage.py migrate_legacy_media_to_cloudinary

Before Cloudinary was wired in as the default storage backend, uploads were
written straight to the local filesystem under MEDIA_ROOT. Two directories
of those pre-cutover files are still sitting on disk with DB rows (across
the public schema and every tenant schema) still pointing at the old local
relative paths:

    backend/lendpoint/media/uploads/{financial_statements,identification_docs,member_profile_pictures}/
    backend/media/customer_logos/

This command finds every FileField/ImageField value across the known
models whose underlying file still exists on local disk (the tell that it
predates the Cloudinary cutover — anything uploaded since then has no local
file at all, since the default storage backend is Cloudinary), uploads it
to Cloudinary under CLOUDINARY_FOLDER_PREFIX (env-specific — lendpoint/dev
vs lendpoint/production), and repoints the DB field at the new Cloudinary
public_id.

Local files are never deleted — this only copies and updates DB references.

Idempotent: a field already pointing at a name under CLOUDINARY_FOLDER_PREFIX
is skipped, so re-running after a partial run (or after switching prefixes)
only touches what's left.
"""

import os

import cloudinary.uploader
from django.conf import settings
from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context

from clients.models import Client
from clients.models.client_profile import ClientProfile
from tenant_accounts.models.tenant_user import TenantUser
from members.models.member import Member
from members.models.member_gaurantor import MemberGuarantor
from members.models.member_collateral import CollateralPhoto
from loans.models.loan_gaurantor import LoanGuarantor
from settings.models.organization_profile import OrganizationProfile
from expenses.models import Expense
from insights.models import FinancialAnalysis, IdentityAnalysis

# (model, [field names], resource_type) — resource_type "auto" lets Cloudinary
# detect image vs raw (pdf/doc) per file.
PUBLIC_SCHEMA_TARGETS = [
    (ClientProfile, ["logo"], "auto"),
]

TENANT_SCHEMA_TARGETS = [
    (TenantUser, ["profile_picture"], "auto"),
    (Member, ["business_licence", "kra_pin", "business_other",
              "identification_document", "financial_statement"], "auto"),
    (MemberGuarantor, ["id_document", "secondary_document", "other_document"], "auto"),
    (CollateralPhoto, ["photo"], "auto"),
    (LoanGuarantor, ["id_document", "secondary_document", "other_document"], "auto"),
    (OrganizationProfile, ["logo"], "auto"),
    (Expense, ["receipt"], "auto"),
    (FinancialAnalysis, ["document"], "auto"),
    (IdentityAnalysis, ["document"], "auto"),
]


class Command(BaseCommand):
    help = "Upload legacy local-disk media files to Cloudinary and repoint DB rows (local files are never deleted)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true",
            help="Report what would be uploaded/changed without calling Cloudinary or writing to the DB",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        prefix = settings.CLOUDINARY_FOLDER_PREFIX
        self.stdout.write(f"Folder prefix: {prefix}  (dry_run={dry_run})\n")

        migrated, skipped_already_migrated, skipped_no_local_file, failed = 0, 0, 0, 0

        self.stdout.write("== public schema ==")
        with schema_context("public"):
            for model, fields, resource_type in PUBLIC_SCHEMA_TARGETS:
                m, s1, s2, f = self._migrate_model(model, fields, resource_type, "public", prefix, dry_run)
                migrated += m
                skipped_already_migrated += s1
                skipped_no_local_file += s2
                failed += f

        for client in Client.objects.exclude(schema_name="public"):
            self.stdout.write(f"== tenant schema: {client.schema_name} ==")
            try:
                with schema_context(client.schema_name):
                    for model, fields, resource_type in TENANT_SCHEMA_TARGETS:
                        m, s1, s2, f = self._migrate_model(
                            model, fields, resource_type, client.schema_name, prefix, dry_run
                        )
                        migrated += m
                        skipped_already_migrated += s1
                        skipped_no_local_file += s2
                        failed += f
            except Exception as exc:
                self.stdout.write(self.style.ERROR(
                    f"  Skipping tenant {client.schema_name} — schema not queryable: {exc}"
                ))
                failed += 1

        self.stdout.write(self.style.SUCCESS(
            f"\n{'Would migrate' if dry_run else 'Migrated'}: {migrated}"
        ))
        self.stdout.write(f"Skipped (already on Cloudinary under this prefix): {skipped_already_migrated}")
        self.stdout.write(f"Skipped (no local file found — nothing to migrate): {skipped_no_local_file}")
        if failed:
            self.stdout.write(self.style.ERROR(f"Failed: {failed}"))

    def _migrate_model(self, model, field_names, resource_type, schema_label, prefix, dry_run):
        migrated = skipped_already_migrated = skipped_no_local_file = failed = 0

        for instance in model.objects.all():
            for field_name in field_names:
                field_file = getattr(instance, field_name)
                if not field_file:
                    continue

                name = field_file.name

                if name.startswith(f"{prefix}/"):
                    skipped_already_migrated += 1
                    continue

                local_path = os.path.join(settings.MEDIA_ROOT, name)
                if not os.path.isfile(local_path):
                    skipped_no_local_file += 1
                    continue

                public_id = f"{prefix}/{schema_label}/legacy/{os.path.splitext(os.path.basename(name))[0]}"

                self.stdout.write(
                    f"  {'[dry-run] ' if dry_run else ''}{model.__name__}(pk={instance.pk}).{field_name}: "
                    f"{name} -> {public_id}"
                )

                if dry_run:
                    migrated += 1
                    continue

                try:
                    result = cloudinary.uploader.upload(
                        local_path,
                        public_id=public_id,
                        resource_type=resource_type,
                        overwrite=False,
                        unique_filename=False,
                    )
                except Exception as exc:
                    self.stdout.write(self.style.ERROR(
                        f"    FAILED to upload {local_path}: {exc}"
                    ))
                    failed += 1
                    continue

                new_name = result.get("public_id", public_id)
                ext = os.path.splitext(name)[1]
                if ext and not new_name.endswith(ext):
                    new_name = f"{new_name}{ext}"

                field_file.name = new_name
                instance.save(update_fields=[field_name])
                migrated += 1

        return migrated, skipped_already_migrated, skipped_no_local_file, failed
