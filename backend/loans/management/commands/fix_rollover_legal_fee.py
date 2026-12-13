from decimal import Decimal

from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context


class Command(BaseCommand):
    """
    Zero out the phantom legal_fee left on rollover loans created before the
    rollover_service.py fix.

    Root cause: for a NET-disbursement loan product, _calculate_loan_details()
    computes legal_fee assuming it will be withheld from the disbursement
    (net_disbursement = principal - processing_fee - legal_fee). A rollover has
    no real disbursement, so that fee was never actually withheld — and unlike
    processing_fee, it was never added back into total_repayment/
    outstanding_balance either. The member was never charged it, but it stayed
    on the loan's legal_fee field and got summed into the Loan Book Report's
    "Margin"/"Profit" column (loan_yield + legal_fee + processing_fee),
    overstating margin by an amount that was never collected.

    This command only zeroes legal_fee — it does NOT touch outstanding_balance
    or total_repayment, since those never included the phantom fee to begin
    with. Loans where a staff member explicitly supplied --override-legal-fee
    at rollover time are left untouched (recorded in the ROLLED_OVER audit log
    metadata).

    Dry-run by default — pass --apply to actually write changes.

    Usage:
        python manage.py fix_rollover_legal_fee --schema=sycamore
        python manage.py fix_rollover_legal_fee --schema=sycamore --loan-ref=LN26014
        # add --apply once the dry-run output looks right
    """

    help = "Zero the phantom legal_fee on NET-disbursement rollover loans (never actually charged)"

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True, help="Tenant schema_name")
        parser.add_argument(
            "--loan-ref", action="append", dest="loan_refs", default=None,
            help="Limit to specific rollover result loan application_ref(s). Repeatable. "
                 "Omit to scan every affected rollover loan in the schema.",
        )
        parser.add_argument(
            "--apply", action="store_true",
            help="Actually write changes. Without this flag, only prints what would change.",
        )

    def handle(self, *args, **options):
        from loans.models.loan_application import LoanApplication
        from loans.models.loan_audit_log import LoanAuditLog
        from loans.models.loan_product import LoanProduct

        schema = options["schema"]
        loan_refs = options["loan_refs"]
        apply_changes = options["apply"]

        with schema_context(schema):
            qs = (
                LoanApplication.objects
                .select_related("loan_product", "applicant__tenant_user")
                .filter(rolled_over_from__isnull=False, legal_fee__gt=Decimal("0.00"))
                .exclude(loan_product__disbursement_type=LoanProduct.DisbursementType.FULL)
                .order_by("application_ref")
            )
            if loan_refs:
                qs = qs.filter(application_ref__in=loan_refs)
                found_refs = set(qs.values_list("application_ref", flat=True))
                for ref in loan_refs:
                    if ref not in found_refs:
                        self.stderr.write(self.style.WARNING(
                            f"{ref}: not found, not a rollover result, legal_fee is already 0, "
                            f"or its product is FULL disbursement — skipping."
                        ))

            if not qs.exists():
                self.stdout.write("No affected rollover loans found.")
                return

            for loan in qs:
                audit = (
                    LoanAuditLog.objects
                    .filter(loan=loan, event_type=LoanAuditLog.EventType.ROLLED_OVER)
                    .order_by("-created_at")
                    .first()
                )
                override_legal_fee = (audit.metadata or {}).get("override_legal_fee") if audit else None
                if override_legal_fee:
                    self.stdout.write(
                        f"{loan.application_ref}: legal_fee={loan.legal_fee} but was explicitly "
                        f"overridden to {override_legal_fee} at rollover time — leaving untouched."
                    )
                    continue

                old_legal_fee = loan.legal_fee
                old_profit = loan.loan_yield + loan.legal_fee + (loan.processing_fee or Decimal("0.00"))
                new_profit = old_profit - old_legal_fee

                self.stdout.write(
                    f"{loan.application_ref} ({loan.applicant.full_name if loan.applicant else '?'}): "
                    f"legal_fee {old_legal_fee} -> 0.00 | "
                    f"reported margin {old_profit} -> {new_profit} | "
                    f"outstanding_balance unchanged ({loan.outstanding_balance})"
                )

                if not apply_changes:
                    continue

                loan.legal_fee = Decimal("0.00")
                loan.save(update_fields=["legal_fee"])

                LoanAuditLog.record(
                    loan=loan,
                    event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                    description=(
                        f"legal_fee corrected from {old_legal_fee} to 0.00 — this rollover's "
                        f"NET-disbursement product would normally withhold legal_fee from the "
                        f"disbursement, but a rollover has no real disbursement, so it was never "
                        f"actually charged to the member. It was left stored on the loan and "
                        f"inflated the Loan Book Report's margin figure. outstanding_balance/"
                        f"total_repayment are unaffected — they never included this fee."
                    ),
                    performed_by="system (fix_rollover_legal_fee management command)",
                )

                self.stdout.write(self.style.SUCCESS(f"{loan.application_ref}: corrected."))

        if not apply_changes:
            self.stdout.write(self.style.WARNING(
                "\nDry run only — nothing was written. Re-run with --apply to write these changes."
            ))
