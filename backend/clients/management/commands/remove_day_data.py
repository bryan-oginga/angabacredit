"""
Remove test data recorded on one day: the clients registered that day, every
loan created, approved or paid out that day (and all loans of those clients),
the payments, fees, expenses and other income dated that day, and the book
entries dated that day or posted for any of those records.

Preview by default; nothing is deleted without --apply --confirm=<the same date>.
One transaction: if anything can't be deleted, nothing is.

    python manage.py remove_day_data --date 2026-12-15                 # preview
    python manage.py remove_day_data --date 2026-12-15 --apply --confirm 2026-12-15

Kept: staff accounts, loan products, settings, chart of accounts, and anything
dated another day that doesn't belong to a removed client or loan. A client's
running balance is recalculated from what's left.
"""
from datetime import date as _date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q, Sum
from django_tenants.utils import schema_context


class Command(BaseCommand):
    help = "Remove test data recorded on one day (preview unless --apply --confirm=<date>)."

    def add_arguments(self, parser):
        parser.add_argument("--date", required=True, help="YYYY-MM-DD, the organisation's local calendar day")
        parser.add_argument("--schema", default=getattr(settings, "SINGLE_TENANT_SCHEMA", None))
        parser.add_argument("--apply", action="store_true", help="Actually delete.")
        parser.add_argument("--confirm", default=None, help="Must repeat --date when --apply is given.")

    def handle(self, *args, **o):
        try:
            day = _date.fromisoformat(o["date"])
        except ValueError:
            raise CommandError("--date must be YYYY-MM-DD")
        if o["apply"] and o["confirm"] != o["date"]:
            raise CommandError(f"--apply needs --confirm {o['date']} (the same date), as a typo guard.")
        if not o["schema"] or o["schema"] == "public":
            raise CommandError("Give --schema (the workspace's schema).")

        with schema_context(o["schema"]):
            from settings.utils import get_tenant_timezone_name
            tz = ZoneInfo(get_tenant_timezone_name())
            start = datetime(day.year, day.month, day.day, tzinfo=tz)
            end = start + timedelta(days=1)
            with transaction.atomic():
                plan = self._collect(day, start, end)
                self._print(plan, day)
                if not o["apply"]:
                    self.stdout.write(self.style.WARNING(
                        f"\nPreview only, nothing deleted. To delete: --apply --confirm {o['date']}"))
                    return
                self._delete(plan)
            self.stdout.write(self.style.SUCCESS("\nDone. Everything listed above was removed."))

    # ── What goes ──────────────────────────────────────────────────────────

    def _collect(self, day, start, end):
        from commissions.models import Commission
        from expenses.models import Expense, OtherIncome
        from finance.models.accounting import JournalEntry
        from finance.models.general_ledger import GeneralLedger
        from loans.models.loan_application import LoanApplication
        from members.models import Member

        in_day = lambda f: Q(**{f"{f}__gte": start, f"{f}__lt": end})  # noqa: E731

        members = list(Member.objects.filter(in_day("created_at")).select_related("tenant_user"))
        member_ids = {m.pk for m in members}
        loans = list(LoanApplication.objects.filter(
            in_day("application_date") | in_day("approval_date") | in_day("disbursement_date")
            | Q(applicant_id__in=member_ids)).select_related("applicant"))
        loan_ids = {l.pk for l in loans}
        ledger = list(GeneralLedger.objects.filter(
            in_day("transaction_date") | Q(loan_application_id__in=loan_ids) | Q(member_id__in=member_ids)))
        ledger_ids = {str(g.pk) for g in ledger}
        incomes = list(OtherIncome.objects.filter(Q(received_on=day) | Q(member_id__in=member_ids)))
        expenses = list(Expense.objects.filter(incurred_on=day))
        commissions = list(Commission.objects.filter(
            Q(loan_id__in=loan_ids) | Q(referred_member_id__in=member_ids) | Q(member_id__in=member_ids)))

        sources = (Q(date=day)
                   | Q(source_type__in=("disbursement", "repayment"), source_id__in=ledger_ids)
                   | Q(source_type__in=("loan_close", "write_off", "rollover"), source_id__in=[str(i) for i in loan_ids])
                   | Q(source_type="expense", source_id__in=[str(e.pk) for e in expenses])
                   | Q(source_type__startswith="upfront_fee", source_id__regex=r"^fee-(%s)-" % "|".join(
                       str(i) for i in loan_ids) if loan_ids else Q(pk__in=[]))
                   | Q(source_type="other_income", source_id__in=[str(i.pk) for i in incomes])
                   | Q(source_type="opening_balance", source_id__in=[str(i) for i in loan_ids]))
        journal = set(JournalEntry.objects.filter(sources).values_list("pk", flat=True))
        while True:   # an entry and its reversals go together, whichever side was picked
            more = set(JournalEntry.objects.filter(Q(reversal_of_id__in=journal) | Q(reversals__id__in=journal))
                       .values_list("pk", flat=True)) - journal
            if not more:
                break
            journal |= more
        journal = list(JournalEntry.objects.filter(pk__in=journal).prefetch_related("lines__account").order_by("date", "pk"))
        survivors = (set(GeneralLedger.objects.filter(pk__in=[g.pk for g in ledger]).values_list("member_id", flat=True))
                     - member_ids)
        return dict(members=members, loans=loans, ledger=ledger, incomes=incomes, expenses=expenses,
                    commissions=commissions, journal=journal, recalc_members=survivors)

    def _print(self, p, day):
        w = self.stdout.write
        w(f"\nRecords for {day:%d %B %Y} that will be removed:\n")
        w(f"Clients registered that day ({len(p['members'])}):")
        for m in p["members"]:
            w(f"  - {m.full_name} {m.membership_number or ''} {getattr(m.tenant_user, 'phone_number', '')}")
        w(f"\nLoans ({len(p['loans'])}):")
        for l in p["loans"]:
            w(f"  - {l.application_ref} {l.applicant.full_name}: {l.principal_amount} ({l.loan_status})")
        w(f"\nClient money movements ({len(p['ledger'])}):")
        for g in p["ledger"]:
            w(f"  - {g.transaction_date:%d/%m/%Y} {g.get_transaction_type_display()} {g.amount} "
              f"{g.member.full_name if g.member_id else ''} {g.description or ''}"[:160])
        w(f"\nOther income incl. registration fees ({len(p['incomes'])}):")
        for i in p["incomes"]:
            w(f"  - {i.received_on:%d/%m/%Y} {i.amount} {i.description}"[:160])
        w(f"\nExpenses ({len(p['expenses'])}):")
        for e in p["expenses"]:
            w(f"  - {e.incurred_on:%d/%m/%Y} {e.amount} {e.category.name} {e.description or ''}"[:160])
        w(f"\nCommissions ({len(p['commissions'])})")
        w(f"\nBook entries ({len(p['journal'])}):")
        for j in p["journal"]:
            lines = ", ".join(f"{'Dr' if l.debit else 'Cr'} {l.account.code} {l.debit or l.credit}" for l in j.lines.all())
            w(f"  - JE{j.pk} {j.date:%d/%m/%Y} [{j.source_type}] {j.memo}: {lines}"[:220])

    # ── Delete ─────────────────────────────────────────────────────────────

    def _delete(self, p):
        from finance.models.accounting import JournalEntry
        from finance.models.general_ledger import GeneralLedger
        from loans.models import LoanGuarantor, LoanRepayment, LoanRollover
        from loans.models.loan_application import LoanApplication
        from members.models import Member

        loan_ids = [l.pk for l in p["loans"]]
        # Reversals first: they PROTECT the entry they reverse.
        JournalEntry.objects.filter(pk__in=[j.pk for j in p["journal"]], reversal_of__isnull=False).delete()
        JournalEntry.objects.filter(pk__in=[j.pk for j in p["journal"]]).delete()
        for c in p["commissions"]:
            c.delete()
        for i in p["incomes"]:
            i.delete()
        for e in p["expenses"]:
            e.delete()
        GeneralLedger.objects.filter(pk__in=[g.pk for g in p["ledger"]]).delete()
        LoanRollover.objects.filter(Q(original_loan_id__in=loan_ids) | Q(new_loan_id__in=loan_ids)).delete()
        member_ids = [m.pk for m in p["members"]]
        LoanRepayment.objects.filter(Q(loan_id__in=loan_ids) | Q(member_id__in=member_ids)).delete()
        LoanGuarantor.objects.filter(Q(loan_application_id__in=loan_ids) | Q(member_id__in=member_ids)).delete()
        Member.objects.filter(registration_fee_loan_id__in=loan_ids).update(registration_fee_loan=None)
        LoanApplication.objects.filter(topup_of_id__in=loan_ids).update(topup_of=None)
        LoanApplication.objects.filter(pk__in=loan_ids).delete()
        for m in p["members"]:
            m.tenant_user.delete()   # one by one: TenantUser.delete() cleans up the login too

        # Clients who keep other records: rebuild the cached loan balance from what's left.
        wallet = (GeneralLedger.TransactionType.WALLET_CREDIT, GeneralLedger.TransactionType.WALLET_DEBIT)
        for member in Member.objects.filter(pk__in=p["recalc_members"]):
            rows = GeneralLedger.objects.filter(member=member).exclude(transaction_type__in=wallet)
            cr = rows.filter(entry_type="CREDIT").aggregate(s=Sum("amount"))["s"] or 0
            dr = rows.filter(entry_type="DEBIT").aggregate(s=Sum("amount"))["s"] or 0
            member.account_balance = cr - dr
            member.save(update_fields=["account_balance"])
