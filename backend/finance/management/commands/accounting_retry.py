"""
Re-post automatic postings that failed (see PostingFailure).

    python manage.py accounting_retry --schema acme

Postings are idempotent per source, so retrying one that later succeeded
on its own is harmless.
"""
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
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
            from expenses.models import Expense
            from finance.models.accounting import PostingFailure
            from finance.models.general_ledger import GeneralLedger
            from finance.services import accounting_service as acc
            from loans.models.loan_application import LoanApplication
            from loans.models.loan_rollover import LoanRollover

            def retry(f):
                if f.source_type == "disbursement":
                    acc.post_disbursement(GeneralLedger.objects.get(pk=f.source_id))
                elif f.source_type == "repayment":
                    acc.post_repayment(GeneralLedger.objects.get(pk=f.source_id))
                elif f.source_type == "write_off":
                    acc.post_write_off(LoanApplication.objects.get(pk=f.source_id))
                elif f.source_type == "loan_close":
                    acc.post_loan_closed(LoanApplication.objects.get(pk=f.source_id))
                elif f.source_type == "rollover":
                    r = LoanRollover.objects.get(new_loan_id=f.source_id)
                    acc.post_rollover(r.original_loan, r.new_loan)
                elif f.source_type == "expense":
                    expense = Expense.objects.filter(pk=f.source_id).first()
                    acc.reverse_source("expense", f.source_id, memo="Expense re-posted")
                    if expense is not None:
                        acc.post_expense(expense)
                elif f.source_type == "payroll":
                    from payroll.models import PayrollRun
                    from payroll.services.payroll_service import post_payroll
                    post_payroll(PayrollRun.objects.get(pk=f.source_id))
                else:
                    raise ValueError(f"unknown source type {f.source_type}")

            ok = failed = 0
            for f in PostingFailure.objects.filter(resolved_at__isnull=True).order_by("created_at"):
                try:
                    from django.db import transaction
                    with transaction.atomic():
                        retry(f)
                        f.resolved_at = timezone.now()
                        f.save(update_fields=["resolved_at"])
                    ok += 1
                except Exception as exc:
                    failed += 1
                    self.stderr.write(f"{f.source_type}:{f.source_id} still failing — {exc}")
            self.stdout.write(self.style.SUCCESS(f"Retried: {ok} posted, {failed} still failing."))
