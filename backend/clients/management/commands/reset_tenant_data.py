"""
Management command: reset_tenant_data

Wipes ALL operational data for a single tenant schema so it "starts fresh":
members, loan applications/repayments/guarantors/rollovers/audit logs,
finance/ledger transactions (Mpesa B2C/C2B/STK, GeneralLedger), and member
wallet accounts/ledgers. Member-role TenantUser rows are deleted too.

Deliberately NOT touched:
  - LoanProduct rows (product configs — interest rates, fees) are kept intact.
  - Non-member TenantUser rows (business_admin/branch_manager/loan_officer/
    auditor/investor) are kept intact.
  - GlobalUser (public schema, shared login identity) is only removed by
    TenantUser.delete()'s own logic, and only if the phone number has no
    remaining membership in any other tenant — see tenant_accounts/models/
    tenant_user.py. This command never deletes GlobalUser directly.
  - notifications (InAppNotification, NotificationLog) are NOT deleted —
    they have no real FK to Member/Loan (plain IntegerField / GenericFK), so
    they'll be left referencing now-gone IDs. Clear them separately if
    needed.

Deletion order matters because of on_delete=PROTECT relations in loans:
LoanRollover -> LoanApplication (both sides), LoanRepayment.member,
LoanGuarantor.member. Those are cleared before LoanApplication/Member so the
cascade doesn't hit a ProtectedError.

Member-role TenantUser rows are deleted one at a time (not bulk .delete())
so that TenantUser.delete()'s custom cleanup (PublicMemberIndex rows,
conditional GlobalUser removal) actually runs — bulk queryset deletes bypass
Model.delete() entirely.

Safe by default: runs in dry-run mode, only counts rows.
Requires BOTH --force and --confirm=<schema_name> (exact match) to delete.

Usage:
    python manage.py reset_tenant_data --schema=sycamore
    python manage.py reset_tenant_data --schema=sycamore --force --confirm=sycamore
"""

import logging

from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import schema_context, get_tenant_model

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Wipe members/loans/finance data for one tenant schema. Dry-run unless --force --confirm=<schema> is passed."

    def add_arguments(self, parser):
        parser.add_argument(
            "--schema",
            required=True,
            metavar="SCHEMA_NAME",
            help="Tenant schema_name to wipe (e.g. sycamore). Required.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            default=False,
            help="Actually delete records. Without this flag the command only prints counts.",
        )
        parser.add_argument(
            "--confirm",
            metavar="SCHEMA_NAME",
            default=None,
            help="Must exactly match --schema. Required together with --force as a typo guard.",
        )

    def handle(self, *args, **options):
        schema = options["schema"]
        force = options["force"]
        confirm = options["confirm"]

        if schema == "public":
            raise CommandError("Refusing to run against the public schema.")

        Client = get_tenant_model()
        with schema_context("public"):
            try:
                client = Client.objects.get(schema_name=schema)
            except Client.DoesNotExist:
                raise CommandError(f"No Client found with schema_name='{schema}'.")

        self.stdout.write(
            f"\nTarget tenant: {client.organization_name}  (schema={schema}, status={getattr(client, 'status', 'n/a')})\n"
        )

        if force and confirm != schema:
            raise CommandError(
                f"--force requires --confirm={schema!r} to match --schema exactly. Got --confirm={confirm!r}."
            )

        with schema_context(schema):
            counts = self._collect_counts()
            self._print_counts(counts, kept_loan_products=self._loan_product_count())

            if not force:
                self.stdout.write(
                    self.style.WARNING(
                        "\nDry-run — nothing deleted. Re-run with --force --confirm="
                        f"{schema} to wipe this tenant's data.\n"
                    )
                )
                return

            if sum(counts.values()) == 0:
                self.stdout.write(self.style.SUCCESS("\nNothing to delete — already empty."))
                return

            self.stdout.write(self.style.WARNING(f"\nDeleting data for tenant '{schema}' now...\n"))
            self._run_deletion()

        self.stdout.write(
            self.style.SUCCESS(
                f"\nDone. Tenant '{schema}' data reset. LoanProduct configs and non-member "
                "staff accounts were left intact. notifications (InAppNotification/"
                "NotificationLog) were NOT touched — clear separately if needed.\n"
            )
        )

    # ── Counting (dry-run + sanity check) ───────────────────────────────

    def _collect_counts(self):
        from loans.models import (
            LoanApplication, LoanRepaymentSchedule, LoanGuarantor,
            LoanRepayment, LoanAuditLog, LoanRollover,
        )
        from finance.models import (
            GeneralLedger, MpesaB2CTransaction, MpesaC2BTransaction, MpesaSTKTransaction,
            MemberWalletAccount, WalletLedgerEntry,
        )
        from members.models import Member
        from tenant_accounts.models import TenantUser

        return {
            "LoanRollover": LoanRollover.objects.count(),
            "LoanRepayment": LoanRepayment.objects.count(),
            "LoanGuarantor": LoanGuarantor.objects.count(),
            "LoanAuditLog": LoanAuditLog.objects.count(),
            "LoanRepaymentSchedule": LoanRepaymentSchedule.objects.count(),
            "LoanApplication": LoanApplication.objects.count(),
            "MpesaB2CTransaction": MpesaB2CTransaction.objects.count(),
            "MpesaC2BTransaction": MpesaC2BTransaction.objects.count(),
            "MpesaSTKTransaction": MpesaSTKTransaction.objects.count(),
            "GeneralLedger": GeneralLedger.objects.count(),
            "WalletLedgerEntry": WalletLedgerEntry.objects.count(),
            "MemberWalletAccount": MemberWalletAccount.objects.count(),
            "Member": Member.objects.count(),
            "TenantUser(role=member)": TenantUser.objects.filter(role="member").count(),
        }

    def _loan_product_count(self):
        from loans.models import LoanProduct
        return LoanProduct.objects.count()

    def _print_counts(self, counts, kept_loan_products):
        self.stdout.write("Rows found (will be deleted with --force):")
        for name, n in counts.items():
            self.stdout.write(f"  {name:<28} {n}")
        self.stdout.write(f"\n  {'LoanProduct':<28} {kept_loan_products}  (kept — not deleted)")

    # ── Deletion ─────────────────────────────────────────────────────────

    def _run_deletion(self):
        from loans.models import LoanApplication, LoanGuarantor, LoanRepayment, LoanRollover
        from finance.models import MpesaC2BTransaction
        from tenant_accounts.models import TenantUser

        # 1-3: clear PROTECT relations that would block LoanApplication/Member deletion.
        self._delete_all(LoanRollover, "LoanRollover")
        self._delete_all(LoanRepayment, "LoanRepayment")
        self._delete_all(LoanGuarantor, "LoanGuarantor")

        # 4: cascades LoanAuditLog, LoanRepaymentSchedule, MpesaB2CTransaction,
        # MpesaSTKTransaction; nulls GeneralLedger.loan_application. LoanProduct
        # is untouched (PROTECT no longer blocks anything since no applications
        # reference it, but we never delete it).
        self._delete_all(LoanApplication, "LoanApplication")

        # 5: no FK to member/loan — must be cleared explicitly.
        self._delete_all(MpesaC2BTransaction, "MpesaC2BTransaction")

        # 6: one at a time so TenantUser.delete()'s PublicMemberIndex cleanup
        # and conditional GlobalUser removal actually run. Cascades Member ->
        # EmploymentInfo, MemberAccessChannel, CollateralPhoto, MemberGuarantor,
        # MemberNextOfKin, MemberWalletAccount -> WalletLedgerEntry, GeneralLedger,
        # any remaining MpesaSTKTransaction.
        member_users = list(TenantUser.objects.filter(role="member"))
        self.stdout.write(f"  Deleting {len(member_users)} TenantUser(role=member) rows (cascades Member + related)...")
        deleted = 0
        for tu in member_users:
            tu.delete()
            deleted += 1
        self.stdout.write(self.style.SUCCESS(f"    -> {deleted} deleted."))

    def _delete_all(self, model, label):
        n, _ = model.objects.all().delete()
        self.stdout.write(self.style.SUCCESS(f"  {label}: deleted {n} row(s)."))
