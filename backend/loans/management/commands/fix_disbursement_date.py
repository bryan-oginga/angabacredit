from datetime import datetime as _datetime
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone as dj_timezone
from django_tenants.utils import schema_context


class Command(BaseCommand):
    """
    Correct a loan's disbursement_date/due_date/repayment schedule/ledger
    transaction_date after a wrong date was recorded — e.g. the frontend
    todayISO() bug that used toISOString() (UTC) instead of the local
    calendar date, backdating/forward-dating a manual disbursement.

    Refuses to touch any loan that already has repayment history (a ledger
    REPAYMENT/MANUAL_REPAYMENT entry, or any schedule row with amount_paid > 0)
    — regenerating the schedule for a loan with real payments applied to it
    would silently lose that payment history.

    Dry-run by default — pass --apply to actually write changes.

    Usage:
        python manage.py fix_disbursement_date \\
            --schema=sycamore --correct-date=2026-07-10 \\
            --loan-ref=LN26001 --loan-ref=LN26002 --loan-ref=LN26003
        # add --apply once the dry-run output looks right
    """

    help = "Correct a loan's disbursement_date (and dependents) after a wrong date was recorded"

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True, help="Tenant schema_name")
        parser.add_argument(
            "--loan-ref", required=True, action="append", dest="loan_refs",
            help="Loan application_ref to fix. Repeatable, e.g. --loan-ref=LN26001 --loan-ref=LN26002",
        )
        parser.add_argument(
            "--correct-date", required=True,
            help="The correct disbursement date, YYYY-MM-DD (tenant-local calendar day)",
        )
        parser.add_argument(
            "--apply", action="store_true",
            help="Actually write changes. Without this flag, only prints what would change.",
        )

    def handle(self, *args, **options):
        from loans.models.loan_application import LoanApplication
        from loans.models.loan_audit_log import LoanAuditLog
        from loans.services.approval_service import LoanApprovalService
        from finance.models.general_ledger import GeneralLedger
        from settings.utils import get_tenant_timezone_name

        schema = options["schema"]
        loan_refs = options["loan_refs"]
        apply_changes = options["apply"]

        try:
            correct_date = _datetime.strptime(options["correct_date"], "%Y-%m-%d").date()
        except ValueError:
            raise CommandError("--correct-date must be YYYY-MM-DD")

        with schema_context(schema):
            tz = ZoneInfo(get_tenant_timezone_name())
            new_disburse_dt = dj_timezone.make_aware(
                _datetime(correct_date.year, correct_date.month, correct_date.day),
                timezone=tz,
            )

            for ref in loan_refs:
                try:
                    loan = LoanApplication.objects.get(application_ref=ref)
                except LoanApplication.DoesNotExist:
                    self.stderr.write(self.style.ERROR(f"{ref}: not found in schema {schema}"))
                    continue

                # ── Safety guard — refuse if any repayment has been made ──
                has_repayment = GeneralLedger.objects.filter(
                    loan_application=loan,
                    transaction_type__in=[
                        GeneralLedger.TransactionType.REPAYMENT,
                        GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                    ],
                ).exists()
                paid_installment = loan.repayment_schedule.filter(amount_paid__gt=0).exists()
                if has_repayment or paid_installment:
                    self.stderr.write(self.style.ERROR(
                        f"{ref}: has repayment history — refusing to touch automatically. "
                        f"Correct this one by hand."
                    ))
                    continue

                if not loan.loan_product:
                    self.stderr.write(self.style.ERROR(f"{ref}: no loan_product — cannot compute due_date"))
                    continue

                old_disbursement_date = loan.disbursement_date
                old_due_date = loan.due_date
                new_due_date = loan.calculate_due_date(correct_date)

                ledger_entry = GeneralLedger.objects.filter(
                    loan_application=loan,
                    transaction_type=GeneralLedger.TransactionType.DISBURSEMENT,
                    entry_type=GeneralLedger.EntryType.DEBIT,
                ).first()

                self.stdout.write(
                    f"{ref}: disbursement_date {old_disbursement_date} -> {new_disburse_dt} | "
                    f"due_date {old_due_date} -> {new_due_date} | "
                    f"ledger entry {'found (id=' + str(ledger_entry.id) + ')' if ledger_entry else 'MISSING — will not update a ledger entry'}"
                )

                if not apply_changes:
                    continue

                with transaction.atomic():
                    loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)

                    loan.disbursement_date = new_disburse_dt
                    loan.due_date = new_due_date
                    loan.save(update_fields=["disbursement_date", "due_date"])

                    # Regenerate schedule from the corrected date — same call the
                    # disbursement service itself makes. Safe: guard above already
                    # confirmed no installment has amount_paid > 0.
                    loan.repayment_schedule.all().delete()
                    LoanApprovalService.create_repayment_schedule(loan, start_date=correct_date)

                    if ledger_entry:
                        ledger_entry.transaction_date = new_disburse_dt
                        ledger_entry.save(update_fields=["transaction_date"])

                    LoanAuditLog.record(
                        loan=loan,
                        event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                        description=(
                            f"Disbursement date corrected from {old_disbursement_date} to "
                            f"{new_disburse_dt} (data-entry error — frontend date picker defaulted "
                            f"to the UTC calendar day instead of the local one). "
                            f"due_date corrected from {old_due_date} to {new_due_date}. "
                            f"Repayment schedule regenerated from the corrected date."
                        ),
                        performed_by="system (fix_disbursement_date management command)",
                    )

                self.stdout.write(self.style.SUCCESS(f"{ref}: corrected."))

        if not apply_changes:
            self.stdout.write(self.style.WARNING(
                "\nDry run only — nothing was written. Re-run with --apply to write these changes."
            ))
