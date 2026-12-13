"""
Book migrated loans' opening principal into the accounts.

    python manage.py post_opening_balances --schema mintmine --dry-run   # preview, saves nothing
    python manage.py post_opening_balances --schema mintmine             # do it

A loan imported from another system (LoanApplication.imported_from) has no disbursement in
LendPoint, so nothing was ever posted to Loans Receivable for it. Its principal then shows as
missing from the Trial Balance and Balance Sheet, and every principal payment on it is booked as
a bad-debt recovery (5900) instead of reducing the receivable.

For each running imported loan with no opening entry yet, this posts:
    Dr 1210 Loans Receivable - Principal   (principal carried in: the schedule's principal total)
    Cr 3090 Opening Balances
dated the day the loan came in. Then it reverses and re-posts each later repayment on those loans
that went to 5900, so it reduces the receivable instead. Written-off imported loans are left as
they are: they were written off before LendPoint, so payments on them are genuine recoveries.

Idempotent (source_type "opening_balance", one per loan). One transaction; --dry-run rolls back.
"""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Sum
from django_tenants.utils import schema_context


class DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Post opening principal for migrated loans and re-post repayments booked as bad-debt recoveries."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, schema, dry_run, **options):
        with schema_context(schema):
            try:
                with transaction.atomic():
                    self._run()
                    if dry_run:
                        raise DryRun()
            except DryRun:
                self.stdout.write(self.style.WARNING("Dry run: nothing saved."))
                return
        self.stdout.write(self.style.SUCCESS("Done."))

    def _run(self):
        from finance.models.accounting import JournalEntry, JournalLine, LedgerSettings
        from finance.models.general_ledger import GeneralLedger
        from finance.services import accounting_service as acc
        from loans.models.loan_application import LoanApplication

        settings = LedgerSettings.objects.filter(pk=1).first()
        if not (settings and settings.enabled):
            self.stdout.write("Accounting is off for this tenant: nothing to do.")
            return
        acc.seed_chart_of_accounts()

        S = LoanApplication.LoanStatus
        # Running migrated loans, plus migrated loans paid off in LendPoint (never written off)
        # whose payoff went to bad-debt recovery for want of a receivable.
        from django.db.models import Q
        paid_off = JournalLine.objects.filter(account__code=acc.BAD_DEBTS, credit__gt=0,
                                              entry__source_type="repayment").values("loan_id")
        loans = (LoanApplication.objects.exclude(imported_from="")
                 .filter(Q(loan_status__in=[S.ACTIVE, S.DISBURSED])
                         | Q(loan_status=S.CLOSED, written_off_on__isnull=True, id__in=paid_off))
                 .select_related("applicant"))
        booked, total = 0, Decimal("0")
        for loan in loans:
            if JournalEntry.objects.filter(source_type="opening_balance", source_id=str(loan.pk),
                                           is_reversed=False).exists():
                continue
            if acc._account_balance(acc.PRINCIPAL, loan=loan) > 0:
                continue   # already carries a receivable (e.g. disbursed in LendPoint)
            acc.ensure_components(loan)
            principal = acc.am.q(loan.repayment_schedule.aggregate(p=Sum("principal_due"))["p"])
            if principal <= 0:
                continue
            when = acc._local_date(loan.disbursement_date) if loan.disbursement_date else acc._local_date(loan.application_date)
            acc.post(
                date=when, memo=f"Opening balance {loan.application_ref} (migrated from {loan.imported_from})",
                lines=[{"account": acc.PRINCIPAL, "debit": principal, "loan": loan, "member": loan.applicant},
                       {"account": acc.OPENING, "credit": principal, "loan": loan, "member": loan.applicant,
                        "memo": "principal brought in"}],
                source_type="opening_balance", source_id=loan.pk, reference=loan.application_ref or "",
                branch_id=acc._branch_id(loan, loan.applicant),
            )
            booked += 1
            total += principal
            self.stdout.write(f"  opening {loan.application_ref}: {principal:,.2f}")

            # Re-post repayments on this loan that went to bad-debt recovery for want of a receivable.
            lines = (JournalLine.objects.filter(account__code=acc.BAD_DEBTS, loan=loan, credit__gt=0,
                                                entry__source_type="repayment", entry__is_reversed=False,
                                                entry__reversal_of__isnull=True)
                     .select_related("entry"))
            for line in lines:
                entry = line.entry
                gl = GeneralLedger.objects.filter(pk=entry.source_id).first()
                if gl is None:
                    continue
                acc.reverse(entry, memo=f"Re-posted after opening balance: {entry.memo}")
                acc.post_repayment(gl)
                self.stdout.write(f"    re-posted repayment {gl.reference or gl.pk} ({gl.amount:,.2f})")

        self.stdout.write(f"Opening balances posted: {booked} loans, {total:,.2f} principal.")
