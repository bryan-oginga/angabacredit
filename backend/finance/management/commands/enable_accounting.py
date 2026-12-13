"""
Opt an existing tenant into double-entry accounting.

    python manage.py enable_accounting --schema acme --dry-run   # preview, saves nothing
    python manage.py enable_accounting --schema acme             # do it

Seeds the chart of accounts, replays the tenant's history (disbursements,
repayments, rollovers, approved expenses) into journal entries in date
order, prints a reconciliation, and only then switches posting on. All in
one transaction — a dry run, or any error, leaves the tenant untouched.

Replay notes
  - Repayment splits are re-derived by simulating the allocation in date
    order with each loan's current schedule; penalties are treated as present
    from the start, so an early payment on a later-penalised loan may be
    attributed to penalty a little early. Totals per loan are exact.
  - Loans disbursed with no ledger entry (or imported as fully paid) have no
    disbursement to replay; they're listed in the reconciliation.

Protected tenants (Sycamore) are refused unless --allow-protected is given.
"""
from collections import defaultdict
from datetime import datetime, time
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django_tenants.utils import schema_context

from notifications.services.sms_signature import SYCAMORE_SCHEMA

# Production tenants whose records must not change without an explicit override.
PROTECTED_SCHEMAS = {SYCAMORE_SCHEMA}


class DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Enable double-entry accounting for one existing tenant, replaying its history."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True, help="Tenant schema name.")
        parser.add_argument("--dry-run", action="store_true", help="Replay and report, then roll everything back.")
        parser.add_argument("--allow-protected", action="store_true",
                            help=f"Required to run against a protected tenant ({', '.join(sorted(PROTECTED_SCHEMAS))}).")

    def handle(self, *args, schema, dry_run, allow_protected, **options):
        if schema in PROTECTED_SCHEMAS and not allow_protected:
            raise CommandError(f"'{schema}' is a protected tenant. Re-run with --allow-protected if you really mean it.")
        from clients.models import Client
        if not Client.objects.filter(schema_name=schema).exists():
            raise CommandError(f"No tenant with schema '{schema}'.")

        with schema_context(schema):
            try:
                with transaction.atomic():
                    report = self._run(schema)
                    self._print(report)
                    if dry_run:
                        raise DryRun
                    from finance.models.accounting import LedgerSettings
                    from settings.utils import tenant_localdate
                    LedgerSettings.objects.update_or_create(
                        pk=1, defaults={"enabled": True, "enabled_on": tenant_localdate()},
                    )
            except DryRun:
                self.stdout.write(self.style.WARNING("\nDRY RUN — nothing was saved."))
                return
        self.stdout.write(self.style.SUCCESS(f"\nAccounting enabled for '{schema}'."))

    # ── Replay ───────────────────────────────────────────────────────────────

    def _run(self, schema):
        from expenses.models import Expense
        from finance.models.accounting import JournalEntry, JournalLine, LedgerSettings
        from finance.models.general_ledger import GeneralLedger
        from finance.services import accounting_math as am
        from finance.services import accounting_service as acc
        from loans.models.loan_application import LoanApplication
        from loans.models.loan_rollover import LoanRollover

        settings = LedgerSettings.objects.filter(pk=1).first()
        if settings and settings.enabled:
            raise CommandError(f"Accounting is already enabled for '{schema}'.")
        if JournalEntry.objects.exists():
            raise CommandError("Journal entries already exist for this tenant — refusing to replay over them.")

        acc.seed_chart_of_accounts()
        tz = timezone.get_current_timezone()

        events = []  # (when, order, kind, payload)
        gl = GeneralLedger.objects.select_related("loan_application", "member").filter(
            transaction_type__in=[
                GeneralLedger.TransactionType.DISBURSEMENT,
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
        )
        for e in gl:
            kind = "disbursement" if e.transaction_type == GeneralLedger.TransactionType.DISBURSEMENT else "repayment"
            events.append((e.transaction_date, e.pk, kind, e))
        for r in LoanRollover.objects.select_related("original_loan", "new_loan"):
            events.append((r.rollover_date, 0, "rollover", r))
        for loan in LoanApplication.objects.filter(written_off_on__isnull=False).select_related("applicant"):
            events.append((timezone.make_aware(datetime.combine(loan.written_off_on, time(23, 59)), tz), loan.pk,
                           "write_off", loan))
        for x in Expense.objects.filter(approved=True).select_related("category"):
            events.append((timezone.make_aware(datetime.combine(x.incurred_on, time(23, 59)), tz), x.pk, "expense", x))
        # Group savings in and out (savings applied to a loan replay as that loan's repayment).
        from group_lending.models import GroupSavingsTransaction
        for x in GroupSavingsTransaction.objects.exclude(kind="applied").select_related("member__tenant_user"):
            events.append((timezone.make_aware(datetime.combine(x.date, time.min), tz), x.pk, "group_savings", x))
        events.sort(key=lambda ev: (ev[0], ev[1]))

        counts, errors = defaultdict(int), []
        sim = {}  # loan id → (row_totals, simulated paid list)
        rolled_over = set(LoanRollover.objects.values_list("original_loan_id", flat=True))

        def run(label, fn, *args):
            try:
                with transaction.atomic():
                    if fn(*args) is not None:
                        counts[label] += 1
            except Exception as exc:
                errors.append(f"{label} {getattr(args[0], 'pk', args[0])}: {exc}")

        for when, _, kind, obj in events:
            if kind == "disbursement":
                run("disbursement", acc.post_disbursement, obj)
            elif kind == "repayment":
                loan = obj.loan_application
                if loan is None:
                    run("repayment", acc.post_repayment, obj)
                    continue
                if loan.pk not in sim:
                    rows = acc.ensure_components(loan)
                    sim[loan.pk] = ([am.q(r.amount_due) + am.q(r.penalty_amount) for r in rows], [am.ZERO] * len(rows))
                totals, paid = sim[loan.pk]
                paid, _over = am.allocate(totals, paid, obj.amount)
                sim[loan.pk] = (totals, paid)
                run("repayment", acc.post_repayment, obj, paid)
                if sum(paid, am.ZERO) >= sum(totals, am.ZERO) and loan.pk not in rolled_over:
                    loan.refresh_from_db(fields=["loan_status"])
                    if loan.loan_status == LoanApplication.LoanStatus.CLOSED:
                        run("loan_close", acc.post_loan_closed, loan, acc._local_date(when))
            elif kind == "rollover":
                run("rollover", acc.post_rollover, obj.original_loan, obj.new_loan, acc._local_date(when))
            elif kind == "write_off":
                run("write_off", acc.post_write_off, obj)
            elif kind == "expense":
                run("expense", acc.post_expense, obj)
            elif kind == "group_savings":
                run("group_savings", acc.post_group_savings, obj)

        return self._reconcile(counts, errors, sim)

    def _reconcile(self, counts, errors, sim):
        from finance.models.accounting import Account, JournalLine
        from finance.services import accounting_math as am
        from finance.services import accounting_service as acc
        from loans.models.loan_application import LoanApplication

        principal_gaps = []
        open_loans = LoanApplication.objects.filter(
            loan_status__in=[LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED],
        )
        for loan in open_loans:
            rows = acc.ensure_components(loan)
            if not rows:
                continue
            due = sum((am.normalized_dues(r.amount_due, r.penalty_amount,
                                          {"principal": r.principal_due, "interest": r.interest_due, "fee": r.fee_due})
                       ["principal"] for r in rows), am.ZERO)
            paid = am.paid_components(acc._row_state(rows))["principal"]
            schedule_left = due - paid
            books_left = acc._account_balance(acc.PRINCIPAL, loan=loan)
            if schedule_left != books_left:
                principal_gaps.append((loan.application_ref, schedule_left, books_left))

        replay_gaps = []
        for loan_id, (_totals, sim_paid) in sim.items():
            real = LoanApplication.objects.get(pk=loan_id).repayment_schedule.aggregate(s=Sum("amount_paid"))["s"]
            if am.q(real) != sum(sim_paid, am.ZERO):
                replay_gaps.append((loan_id, sum(sim_paid, am.ZERO), am.q(real)))

        balances = []
        for a in Account.objects.order_by("code"):
            agg = JournalLine.objects.filter(account=a).aggregate(d=Sum("debit"), c=Sum("credit"))
            d, c = am.q(agg["d"]), am.q(agg["c"])
            if d or c:
                balances.append((a.code, a.name, d, c))
        return {"counts": dict(counts), "errors": errors, "principal_gaps": principal_gaps,
                "replay_gaps": replay_gaps, "balances": balances}

    def _print(self, r):
        w = self.stdout.write
        w(self.style.MIGRATE_HEADING("Journal entries posted"))
        for k, v in sorted(r["counts"].items()):
            w(f"  {k:<14} {v}")
        w(self.style.MIGRATE_HEADING("\nTrial balance"))
        total_d = total_c = Decimal("0.00")
        for code, name, d, c in r["balances"]:
            total_d += d
            total_c += c
            w(f"  {code} {name:<32} Dr {d:>14,.2f}  Cr {c:>14,.2f}")
        w(f"  {'TOTAL':<37} Dr {total_d:>14,.2f}  Cr {total_c:>14,.2f}")
        if total_d != total_c:
            w(self.style.ERROR("  !! Trial balance does not balance"))

        w(self.style.MIGRATE_HEADING(f"\nOpen loans where books ≠ schedule principal ({len(r['principal_gaps'])})"))
        for ref, sched, books in r["principal_gaps"][:200]:
            w(f"  {ref}: schedule {sched:,.2f} vs books {books:,.2f}")
        w(self.style.MIGRATE_HEADING(f"\nLoans where replayed payments ≠ recorded payments ({len(r['replay_gaps'])})"))
        for loan_id, simulated, real in r["replay_gaps"][:200]:
            w(f"  loan #{loan_id}: replayed {simulated:,.2f} vs schedule {real:,.2f}")
        if r["errors"]:
            w(self.style.ERROR(f"\nErrors ({len(r['errors'])})"))
            for e in r["errors"][:200]:
                w(f"  {e}")
