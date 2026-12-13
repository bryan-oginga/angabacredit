"""
Re-run a tenant's automatic rollovers under corrected product rules.

    python manage.py repair_rollovers --schema twinscapital --grace 30 --charge 27 --stop-after 90          # dry run
    python manage.py repair_rollovers --schema twinscapital --grace 30 --charge 27 --stop-after 90 --apply

Sets every product that rolls over at maturity to the given grace / rollover charge / stop-charges
limit, then for each open loan made by an automatic rollover ("system (at maturity)"):

  - undoes the rollover (loans.services.rollover_undo: old loan reopened, payments moved, journals reversed);
  - rolls it again, at the new charge, only if on the day it rolled it was past the new grace and
    not past the stop-charges limit. Otherwise it stays undone: it rolls when its grace ends, or,
    if too late, stays at what it owed and is flagged for staff at the next maturity run.

No client SMS: rollover and repayment notifications are switched off while it runs.
A dry run does everything, prints it, then rolls back.
"""
from decimal import Decimal
from unittest import mock

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import schema_context

SYSTEM = "system (at maturity)"


class _DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Undo and redo automatic rollovers under corrected product rules (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)
        parser.add_argument("--grace", type=int, required=True, help="Days after maturity before it rolls.")
        parser.add_argument("--charge", type=Decimal, required=True, help="Rollover charge, % of the balance.")
        parser.add_argument("--stop-after", type=int, required=True, help="Days late after which charges stop.")
        parser.add_argument("--refs", nargs="*", help="Only these new-loan refs.")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **o):
        with schema_context(o["schema"]):
            try:
                with transaction.atomic(), \
                        mock.patch("loans.services.rollover_service.LoanRolloverService._notify_member"), \
                        mock.patch("finance.services.reconciliation_service._notify_repayment_after_commit"):
                    self._run(o)
                    if not o["apply"]:
                        raise _DryRun
            except _DryRun:
                self.stdout.write(self.style.WARNING("\nDry run: nothing saved. Add --apply to do it."))
                return
        self.stdout.write(self.style.SUCCESS("\nApplied."))

    def _run(self, o):
        from loans.models.loan_application import LoanApplication
        from loans.models.loan_product import LoanProduct
        from loans.models.loan_rollover import LoanRollover
        from loans.services import charge_stop, maturity_service, rollover_undo
        from loans.services.rollover_service import LoanRolloverService
        from settings.utils import tenant_localdate

        rolling = ("rollover", "rollover_penalty")
        for p in LoanProduct.objects.filter(maturity_action__in=rolling):
            self.stdout.write(f"Product {p.name}: grace {p.maturity_grace_days}→{o['grace']}, "
                              f"charge {p.rollover_charge_percent}→{o['charge']}, stop {p.stop_charges_after_days}→{o['stop_after']}")
            p.maturity_grace_days, p.rollover_charge_percent, p.stop_charges_after_days = \
                o["grace"], o["charge"], o["stop_after"]
            p.save(update_fields=["maturity_grace_days", "rollover_charge_percent", "stop_charges_after_days"])

        qs = (LoanRollover.objects.filter(created_by=SYSTEM, new_loan__loan_status__in=rollover_undo.OPEN)
              .select_related("original_loan__applicant__tenant_user", "new_loan").order_by("rollover_date", "pk"))
        if o.get("refs"):
            qs = qs.filter(new_loan__application_ref__in=o["refs"])
        reason = (f"rolled under the old rules; now {o['grace']}-day grace, {o['charge']:g}% charge, "
                  f"no charges after {o['stop_after']} days late")
        tally = {}
        self.stdout.write("")
        for r in list(qs):
            old, new = r.original_loan, r.new_loan
            was_total, on = new.total_repayment, tenant_localdate(r.rollover_date)
            name = old.applicant.full_name
            try:
                with transaction.atomic():
                    old = rollover_undo.undo(r, reason=reason, performed_by="LendPoint support (rollover repair)")
                    late = charge_stop.days_late(old, on)
                    rolls_on = maturity_service.action_date(old)
                    if charge_stop.stopped(old, on):
                        outcome, detail = "undone, frozen", f"{late} days late on {on}: stays at {old.outstanding_balance:,.2f}"
                    elif rolls_on and rolls_on > on:
                        outcome, detail = "undone, rolls later", f"back to {old.outstanding_balance:,.2f}; rolls on {rolls_on}"
                    else:
                        again = LoanRolloverService.rollover(
                            LoanApplication.objects.get(pk=old.pk), performed_by=SYSTEM, check_eligibility=False,
                            check_charge_stop=False, notes=f"Automatic at maturity, repriced at {o['charge']:g}%.")
                        outcome = "repriced"
                        detail = f"{again.application_ref} {again.total_repayment:,.2f} (was {was_total:,.2f})"
            except Exception as e:      # noqa: BLE001 — report and carry on with the others
                outcome, detail = "FAILED", str(e)
            tally[outcome] = tally.get(outcome, 0) + 1
            self.stdout.write(f"{old.application_ref:10} {new.application_ref:9} {name[:24]:24} was {was_total:>10,.2f}  "
                              f"{outcome:20} {detail}")
        self.stdout.write(f"\n{tally}")
        if tally.get("FAILED"):
            raise CommandError("Some rollovers failed; nothing saved. Fix those first.")
