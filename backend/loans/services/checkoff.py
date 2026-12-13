"""
Employer check-off for payslip loans.

  deduction_schedule(employer, month)   what each borrower's salary deduction should be this month
  incoming_payments()                   paybill / bank payments whose account reference is an employer code
  receive_payment(item, employer, month)  turn such a payment into a remittance
  record_remittance(...)                a remittance received by bank / cash / cheque
  proposal(remittance)                  suggested split across the employer's borrowers
  allocate(remittance, lines)           post each line as a repayment on that loan
  reconciliation(employer, month)       expected vs received vs allocated, per borrower

A loan is on check-off when its product has `checkoff` on and its borrower is
linked to the employer (Member.employer). Each allocation is an ordinary
repayment (schedule, ledger, books, receipt SMS); a remittance that came in by
M-Pesa or a connected bank account moves its cash out of Suspense, where the
paybill / bank callback parked it as unmatched.
"""
from datetime import date, datetime, time
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

ZERO = Decimal("0.00")
OPEN = ("Active", "Disbursed")


def _q(v):
    return Decimal(str(v or 0)).quantize(Decimal("0.01"))


def month_start(value):
    if isinstance(value, str):
        value = date.fromisoformat(value[:7] + "-01")
    return value.replace(day=1)


def checkoff_loans(employer):
    from loans.models import LoanApplication
    return (LoanApplication.objects
            .filter(applicant__employer=employer, loan_product__checkoff=True, loan_status__in=OPEN)
            .select_related("applicant__tenant_user", "loan_product").order_by("applicant__tenant_user__last_name", "id"))


def _allocated(employer, period, loan=None):
    from loans.models import CheckoffAllocation
    qs = CheckoffAllocation.objects.filter(remittance__employer=employer, remittance__period=period)
    if loan is not None:
        qs = qs.filter(loan=loan)
    return _q(qs.aggregate(t=Sum("amount"))["t"])


def deduction_schedule(employer, month):
    """One line per check-off loan: arrears from before this month + what falls due in it."""
    period = month_start(month)
    end = period + relativedelta(months=1)
    lines = []
    for loan in checkoff_loans(employer):
        arrears = this_month = ZERO
        for row in loan.repayment_schedule.filter(is_paid=False, due_date__lt=end):
            left = _q(row.total_due) - _q(row.amount_paid)
            if row.due_date < period:
                arrears += left
            else:
                this_month += left
        # What's unpaid now is after this month's remittances were split, so the
        # month's deduction = still unpaid + already allocated for it.
        paid_this_period = _allocated(employer, period, loan)
        m = loan.applicant
        lines.append({
            "loan_id": loan.pk, "loan_ref": loan.application_ref, "member_id": m.pk, "name": m.full_name,
            "payroll_number": m.payroll_number, "id_number": m.id_number or "",
            "arrears": str(arrears), "this_month": str(this_month),
            "expected": str(arrears + this_month + paid_this_period),
            "allocated": str(paid_this_period), "balance": str(_q(loan.outstanding_balance)),
        })
    return {"employer": employer.name, "code": employer.code, "month": period.isoformat(), "lines": lines,
            "total_expected": str(sum((Decimal(l["expected"]) for l in lines), ZERO))}


def incoming_payments():
    """Open unmatched paybill / bank payments whose account reference is an employer's code."""
    from finance.models.reconciliation import SuspenseItem
    from members.models import Employer
    codes = {e.code.strip().lower(): e for e in Employer.objects.filter(is_active=True)}
    out = []
    sources = (SuspenseItem.Source.MPESA, SuspenseItem.Source.BANK)
    for item in SuspenseItem.objects.filter(status=SuspenseItem.Status.OPEN, source__in=sources):
        employer = codes.get((item.account_reference or "").strip().lower())
        if employer:
            out.append((item, employer))
    return out


def _new_remittance(**kw):
    from loans.models import CheckoffRemittance
    if _q(kw["amount"]) <= 0:
        raise ValidationError("The remittance amount must be above zero.")
    return CheckoffRemittance.objects.create(**kw)


def receive_payment(item, employer, month, by=""):
    from finance.models.reconciliation import SuspenseItem
    from finance.services.reconciliation_service import _book_suspense_in
    with transaction.atomic():
        item = SuspenseItem.objects.select_for_update().get(pk=item.pk)
        if item.status != SuspenseItem.Status.OPEN:
            raise ValidationError("This payment has already been dealt with.")
        _book_suspense_in(item)           # the cash sits in Suspense until it's split
        received = timezone.localtime(item.received_at).date() if item.received_at else timezone.localdate()
        remittance = _new_remittance(employer=employer, period=month_start(month), amount=_q(item.amount),
                                     received_on=received, channel=item.source, reference=item.receipt or "",
                                     suspense_item=item, created_by=by)
        item.status = SuspenseItem.Status.ALLOCATED
        item.resolved_at = timezone.now()
        item.resolution_note = f"Check-off remittance #{remittance.pk} — {employer.name} {remittance.period:%b %Y}"
        item.save(update_fields=["status", "resolved_at", "resolution_note"])
        if item.c2b_transaction_id:
            item.c2b_transaction.status = "completed"
            item.c2b_transaction.save(update_fields=["status", "updated_at"])
    return remittance


def record_remittance(employer, month, amount, received_on, channel, reference="", notes="", by=""):
    if channel not in ("bank", "cash"):
        raise ValidationError("M-Pesa remittances come in through the paybill — receive them from the list instead.")
    return _new_remittance(employer=employer, period=month_start(month), amount=_q(amount), received_on=received_on,
                           channel=channel, reference=reference, notes=notes, created_by=by)


def unallocated(remittance):
    return _q(remittance.amount) - remittance.allocated


def proposal(remittance):
    """Fill each borrower's expected deduction in turn until the money runs out."""
    left = unallocated(remittance)
    lines = []
    for line in deduction_schedule(remittance.employer, remittance.period)["lines"]:
        want = max(Decimal(line["expected"]) - Decimal(line["allocated"]), ZERO)
        take = min(want, left)
        left -= take
        lines.append({**line, "suggested": str(take)})
    return {"unallocated": str(unallocated(remittance)), "left_after": str(left), "lines": lines}


def allocate(remittance, lines, by=""):
    """lines: [{"loan": id, "amount": "..."}]. All or nothing."""
    from finance.services.reconciliation_service import ReconciliationError, _apply_to_loan, _loan_due
    from loans.models import CheckoffAllocation, CheckoffRemittance, LoanApplication

    with transaction.atomic():
        remittance = CheckoffRemittance.objects.select_for_update().get(pk=remittance.pk)
        wanted = [(int(l["loan"]), _q(l["amount"])) for l in lines if _q(l.get("amount")) > 0]
        if not wanted:
            raise ValidationError("Enter at least one amount.")
        total = sum((a for _, a in wanted), ZERO)
        if total > unallocated(remittance):
            raise ValidationError(f"That's {total:,.2f} but only {unallocated(remittance):,.2f} of the remittance "
                                  "is left to split.")
        allowed = {l.pk for l in checkoff_loans(remittance.employer)}
        when = timezone.make_aware(datetime.combine(remittance.received_on, time(12)))
        if remittance.suspense_item_id:
            origin, how = "suspense_allocation", "M-Pesa" if remittance.channel == "mpesa" else "bank"
        else:
            origin, how = "manual_repayment", "BANK" if remittance.channel == "bank" else "CASH"
        created = []
        for loan_id, amount in wanted:
            if loan_id not in allowed:
                raise ValidationError(f"Loan #{loan_id} isn't a check-off loan of {remittance.employer.name}.")
            loan = LoanApplication.objects.get(pk=loan_id)
            if amount > _loan_due(loan):
                raise ValidationError(f"{loan.application_ref} only has {_loan_due(loan):,.2f} left to pay.")
            try:
                entry = _apply_to_loan(
                    loan, amount, payment_date=remittance.received_on, ledger_origin=origin,
                    description=(f"Check-off {remittance.employer.name} {remittance.period:%b %Y} via {how}"
                                 f"{' ' + remittance.reference if remittance.reference else ''}"),
                    reference=remittance.reference or f"CHK-{remittance.pk}", when=when,
                )
            except ReconciliationError as exc:
                raise ValidationError(f"{loan.application_ref}: {exc}")
            created.append(CheckoffAllocation.objects.create(remittance=remittance, loan=loan, amount=amount,
                                                             ledger_entry=entry, created_by=by))
    return created


def reconciliation(employer, month):
    from loans.models import CheckoffRemittance
    period = month_start(month)
    sched = deduction_schedule(employer, period)
    remittances = list(CheckoffRemittance.objects.filter(employer=employer, period=period))
    received = sum((_q(r.amount) for r in remittances), ZERO)
    allocated = sum((r.allocated for r in remittances), ZERO)
    lines = []
    for l in sched["lines"]:
        short = Decimal(l["expected"]) - Decimal(l["allocated"])
        lines.append({**l, "short": str(max(short, ZERO))})
    return {
        **sched, "lines": lines, "received": str(received), "allocated": str(allocated),
        "unallocated": str(received - allocated),
        "short_total": str(sum((Decimal(l["short"]) for l in lines), ZERO)),
        "remittances": [{"id": r.pk, "amount": str(r.amount), "received_on": r.received_on.isoformat(),
                         "channel": r.channel, "reference": r.reference, "allocated": str(r.allocated),
                         "unallocated": str(unallocated(r))} for r in remittances],
    }


# ── Affordability (one-third rule) ───────────────────────────────────────────

def affordability(product, principal, interest_rate, term_override, custom_fields, member=None,
                  cycle="", unit=""):
    """
    (ok, message). Kenyan payroll practice (Employment Act s.19): deductions may
    not leave the employee less than a third of their pay, so the installment
    must be ≤ net pay − gross pay / 3.
    """
    from loans.models import LoanApplication
    from loans.services.loan_terms import loan_schedule
    from settings.utils import tenant_localdate

    gross, net = custom_fields.get("gross_pay"), custom_fields.get("net_pay")
    if gross in (None, "") or net in (None, ""):
        return False, "Enter the client's gross and net monthly pay — this product checks affordability."
    gross, net = Decimal(str(gross)), Decimal(str(net))
    loan = LoanApplication(principal_amount=principal, interest_rate=interest_rate, loan_product=product,
                           term_override=term_override, cycle_override=cycle or "",
                           term_unit_override=unit or "", applicant=member)
    loan._calculate_loan_details()
    rows = [r for r in loan_schedule(loan, tenant_localdate(), total=loan.total_repayment)
            if getattr(r, "row_type", "installment") != "fee"]
    installment = max((r.amount for r in rows), default=ZERO)
    limit = _q(net - gross / 3)
    if installment > limit:
        return False, (f"The installment of {installment:,.2f} is more than this client can afford: net pay {net:,.2f} "
                       f"less a third of gross pay ({gross / 3:,.2f}) leaves {max(limit, ZERO):,.2f}.")
    return True, ""
