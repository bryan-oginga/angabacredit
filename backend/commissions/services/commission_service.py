"""
commissions/services/commission_service.py

Earning: when a new client is activated, or their first loan is disbursed
(GovernanceSettings.commission_trigger), the client who referred them and the
staff member who brought them in each earn the organization's commission, once:
a flat amount, or a % of the new client's first loan principal.
A staff member whose new clients that month reach the monthly target also earns
the target bonus, once per month.
With a referral target on (client_/staff_commission_target, flat amount only),
a new client earns nothing by itself: it is recorded as a 0 commission that
counts toward the target, and every full target (all-time) earns the amount once.
When a loan is fully repaid, the staff member who owns it earns the loan-cleared
commission, once per loan (a flat amount, or a % of that loan's principal).
On every repayment, the loan's staff owner earns a % of the interest that payment
collected, there and then (on_repayment); reversing the repayment cancels it
while it is still unpaid (on_repayment_reversed).

Paying: staff record what they paid an earner, anything up to what is owed, and
it is applied to that earner's unpaid commissions oldest first.

The hooks (on_member_activated / on_loan_disbursed / on_loan_cleared / on_repayment) never raise: a commission
problem must not stop an activation or a disbursement.
"""
import logging
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from commissions.models import Commission, CommissionPayout, CommissionPayoutAllocation, EarnerType
from settings.utils import tenant_currency_symbol as _sym

logger = logging.getLogger("commissions")

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
S = Commission.Status


def _governance():
    from settings.models.governance_settings import GovernanceSettings
    return GovernanceSettings.objects.first()


def current_period(dt=None):
    """First day of the tenant-local month `dt` (default now) falls in."""
    from settings.utils import tenant_localdate
    return tenant_localdate(dt).replace(day=1)


def _status_for(c) -> str:
    if c.paid_amount <= ZERO:
        return S.PENDING
    if c.paid_amount >= c.amount:
        return S.PAID
    return S.PARTIAL


def earner_filter(earner_type, earner_id) -> Q:
    """Q matching the commissions (or payouts) of one earner."""
    if earner_type == EarnerType.CLIENT:
        return Q(earner_type=EarnerType.CLIENT, member_id=earner_id)
    return Q(earner_type=EarnerType.STAFF, staff_id=earner_id)


def settings_summary(gov=None) -> dict:
    """The organization's commission settings, as the portal and app show them."""
    gov = gov if gov is not None else _governance()
    if gov is None:
        return {
            "trigger": "first_loan", "client_enabled": False, "client_amount": ZERO, "client_type": "flat",
            "staff_enabled": False, "staff_amount": ZERO, "staff_type": "flat",
            "staff_target": 0, "staff_target_bonus": ZERO,
            "client_per_target": 0, "staff_per_target": 0,
            "loan_cleared_enabled": False, "loan_cleared_amount": ZERO, "loan_cleared_type": "flat",
            "interest_enabled": False, "interest_percent": ZERO,
        }
    return {
        "trigger": gov.commission_trigger,
        "client_enabled": gov.client_commissions_enabled,
        "client_amount": gov.client_commission_amount,
        "client_type": gov.client_commission_type,
        "staff_enabled": gov.staff_commissions_enabled,
        "staff_amount": gov.staff_commission_amount,
        "staff_type": gov.staff_commission_type,
        "staff_target": gov.staff_monthly_client_target,
        "staff_target_bonus": gov.staff_target_bonus,
        # Referral target: the amount is paid once per this many new clients (0 = per client).
        "client_per_target": referral_target(gov, EarnerType.CLIENT),
        "staff_per_target": referral_target(gov, EarnerType.STAFF),
        "loan_cleared_enabled": gov.loan_cleared_commission_enabled,
        "loan_cleared_amount": gov.loan_cleared_commission_amount,
        "loan_cleared_type": gov.loan_cleared_commission_type,
        "interest_enabled": gov.interest_commission_enabled,
        "interest_percent": gov.interest_commission_percent,
    }


def commission_amount(amount, commission_type, loan=None) -> Decimal:
    """
    What one side earns: the flat amount, or `amount`% of the loan's principal.
    A % with no loan to take it from (activation trigger) earns nothing.
    """
    from settings.models.governance_settings import GovernanceSettings
    if commission_type != GovernanceSettings.CommissionType.PERCENT:
        return amount
    if loan is None or not loan.principal_amount:
        return ZERO
    return (Decimal(loan.principal_amount) * amount / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)


def referral_target(gov, earner_type) -> int:
    """New clients per payout under a referral target; 0 = paid per client. Flat amounts only."""
    from settings.models.governance_settings import GovernanceSettings
    side = "client" if earner_type == EarnerType.CLIENT else "staff"
    if gov is None or getattr(gov, f"{side}_commission_type") != GovernanceSettings.CommissionType.FLAT:
        return 0
    return getattr(gov, f"{side}_commission_target") or 0


def counted_toward_target(qs) -> int:
    """New clients recorded toward a referral target (0 commissions, not cancelled)."""
    return qs.filter(kind=Commission.Kind.REFERRAL, amount=ZERO).exclude(status=S.REVERSED).count()


def loan_owner(loan):
    """
    The staff member credited with a loan — the same rule as staff targets
    (staff.services.collection_performance.staff_loans_q): the assignee; on an
    unassigned loan the client's account manager, else whoever registered the client.
    """
    if loan.assigned_officer_id:
        return loan.assigned_officer
    member = loan.applicant
    return member.account_manager or member.registered_by


def interest_paid_to_date(loan, *, less=ZERO) -> Decimal:
    """
    The interest the loan's repayments have covered so far, by the schedule's
    own split. `less`: as if that much had not been paid (taken back off the
    newest installments, as a reversal does), to see what one payment covered.
    """
    from finance.services import accounting_math as am
    from finance.services.accounting_service import _row_state, ensure_components
    rows = ensure_components(loan)
    if not rows:
        return ZERO
    state = _row_state(rows)
    left = am.q(less)
    for r in reversed(state):
        if left <= ZERO:
            break
        take = min(am.q(r["paid"]), left)
        r["paid"] = am.q(r["paid"]) - take
        left -= take
    return am.paid_components(state)["interest"]


class CommissionService:

    # ── Hooks ─────────────────────────────────────────────────────────

    @classmethod
    def on_member_activated(cls, member):
        gov = _governance()
        if gov and gov.commission_trigger == gov.CommissionTrigger.ACTIVATION:
            cls._safe_accrue(member, gov=gov)

    @classmethod
    def on_loan_disbursed(cls, loan):
        """Called for every disbursement; earns only on the client's first loan."""
        gov = _governance()
        if not gov or gov.commission_trigger != gov.CommissionTrigger.FIRST_LOAN:
            return
        from loans.models.loan_application import LoanApplication
        member = loan.applicant
        earlier = (
            LoanApplication.objects.filter(applicant=member, disbursement_date__isnull=False)
            .exclude(pk=loan.pk).exists()
        )
        if earlier:
            return
        cls._safe_accrue(member, gov=gov, loan=loan)

    @classmethod
    def on_loan_cleared(cls, loan):
        """
        Called when a loan becomes fully repaid (LoanApplication.update_completion_status).
        The loan's staff owner earns the loan-cleared commission, once per loan.
        """
        gov = _governance()
        if not gov or not gov.loan_cleared_commission_enabled:
            return
        try:
            with transaction.atomic():
                c = cls.accrue_loan_cleared(loan, gov=gov)
        except Exception:
            logger.exception("[Commission] could not accrue loan-cleared commission for loan %s", loan.pk)
            return
        if c:
            transaction.on_commit(lambda: cls._notify(c))

    @classmethod
    def accrue_loan_cleared(cls, loan, *, gov):
        """Create the loan-cleared commission for `loan`, or None if nothing is due or it was already earned."""
        staff = loan_owner(loan)
        if staff is None or staff.role == "member":
            return None
        amount = commission_amount(gov.loan_cleared_commission_amount, gov.loan_cleared_commission_type, loan)
        if amount <= 0:
            return None
        if Commission.objects.filter(kind=Commission.Kind.LOAN_CLEARED, loan=loan).exists():
            return None
        try:
            with transaction.atomic():
                c = Commission.objects.create(
                    kind=Commission.Kind.LOAN_CLEARED, earner_type=EarnerType.STAFF, staff=staff,
                    referred_member=loan.applicant, loan=loan, amount=amount, period=current_period(),
                )
        except IntegrityError:
            return None   # raced with another close of the same loan
        logger.info("[Commission] staff %s earned KES %s for loan %s cleared", staff.pk, amount, loan.pk)
        return c

    # Repayments that aren't new money in: loans brought over with their history.
    NO_INTEREST_COMMISSION_ORIGINS = ("bulk_import",)

    @classmethod
    def on_repayment(cls, entry):
        """
        Called for every repayment (GeneralLedgerService.record_repayment), after
        the schedule has taken it. The loan's staff owner earns the organization's
        % of the interest this payment collected, straight away.
        """
        gov = _governance()
        if not gov or not gov.interest_commission_enabled or gov.interest_commission_percent <= 0:
            return
        if entry.loan_application_id is None or entry.ledger_origin in cls.NO_INTEREST_COMMISSION_ORIGINS:
            return
        try:
            with transaction.atomic():
                c = cls.accrue_interest(entry, gov=gov)
        except Exception:
            logger.exception("[Commission] could not accrue interest commission for repayment %s", entry.pk)
            return
        if c:
            transaction.on_commit(lambda: cls._notify(c))

    @classmethod
    def accrue_interest(cls, entry, *, gov):
        """
        The interest commission for repayment `entry`, or None. The interest it
        collected is the loan's interest paid to date (from the schedule) less the
        interest earlier commissions were already worked out on, so a payment
        that was reversed and paid again never earns twice.
        """
        loan = entry.loan_application
        staff = loan_owner(loan)
        if staff is None or staff.role == "member":
            return None
        if Commission.objects.filter(kind=Commission.Kind.INTEREST, ledger_entry=entry).exists():
            return None
        # Lock the loan's commissions so two payments at once can't count the same interest.
        earlier = Commission.objects.select_for_update().filter(kind=Commission.Kind.INTEREST, loan=loan)
        counted = sum((c.base_amount or ZERO for c in earlier if c.status != S.REVERSED), ZERO)
        now = interest_paid_to_date(loan)
        # What this payment itself covered: caps it when commissions were switched
        # on mid-loan, so interest collected before then doesn't count.
        this_payment = now - interest_paid_to_date(loan, less=entry.amount)
        interest = min(now - counted, this_payment)
        if interest <= ZERO:
            return None
        amount = (interest * gov.interest_commission_percent / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
        if amount <= ZERO:
            return None
        try:
            with transaction.atomic():
                c = Commission.objects.create(
                    kind=Commission.Kind.INTEREST, earner_type=EarnerType.STAFF, staff=staff,
                    referred_member=loan.applicant, loan=loan, ledger_entry=entry,
                    base_amount=interest, amount=amount, period=current_period(entry.transaction_date),
                    note=f"{gov.interest_commission_percent.normalize():f}% of {_sym()} {interest:,.2f} interest",
                )
        except IntegrityError:
            return None
        logger.info("[Commission] staff %s earned %s on %s interest (repayment %s, loan %s)",
                    staff.pk, amount, interest, entry.pk, loan.pk)
        return c

    @staticmethod
    def on_repayment_reversed(entry):
        """A repayment was taken off its loan: cancel its interest commission if none of it is paid yet."""
        try:
            with transaction.atomic():
                for c in Commission.objects.select_for_update().filter(
                    kind=Commission.Kind.INTEREST, ledger_entry=entry,
                ).exclude(status=S.REVERSED):
                    if c.paid_amount > ZERO:
                        # Already paid out: it stays, and it still counts, so the
                        # same interest paid again earns nothing more.
                        logger.warning("[Commission] repayment %s reversed but commission %s is already paid",
                                       entry.pk, c.pk)
                        continue
                    c.status = S.REVERSED
                    c.reversed_at = timezone.now()
                    c.note = (c.note + " · repayment reversed")[:255]
                    c.save(update_fields=["status", "reversed_at", "note"])
        except Exception:
            logger.exception("[Commission] could not cancel interest commission for repayment %s", entry.pk)

    @classmethod
    def _safe_accrue(cls, member, *, gov, loan=None):
        if not (gov.client_commissions_enabled or gov.staff_commissions_enabled):
            return
        if not (member.referred_by_id or member.referred_by_staff_id):
            return
        try:
            # Savepoint: a failure here rolls back only the commission, never
            # the activation or disbursement this runs inside.
            with transaction.atomic():
                earned = cls.accrue_for(member, gov=gov, loan=loan)
        except Exception:
            logger.exception("[Commission] could not accrue for member %s", member.pk)
            return
        for c in earned:
            transaction.on_commit(lambda c=c: cls._notify(c))

    # ── Earning ───────────────────────────────────────────────────────

    @classmethod
    def accrue_for(cls, member, *, gov, loan=None) -> list:
        """
        Create the commissions `member` earns for whoever brought them in.
        Returns the newly created commissions (empty if nothing was due or it
        was already earned).
        """
        period = current_period()
        created = []

        referrer = member.referred_by
        client_amount = commission_amount(gov.client_commission_amount, gov.client_commission_type, loan)
        if (
            gov.client_commissions_enabled and client_amount > 0
            and referrer is not None and referrer.pk != member.pk
        ):
            created += cls._earn(
                EarnerType.CLIENT, dict(member=referrer), referred_member=member,
                amount=client_amount, period=period, loan=loan, gov=gov,
            )

        staff = member.referred_by_staff
        staff_amount = commission_amount(gov.staff_commission_amount, gov.staff_commission_type, loan)
        if (
            gov.staff_commissions_enabled and staff_amount > 0
            and staff is not None and staff.role != "member"
        ):
            earned = cls._earn(
                EarnerType.STAFF, dict(staff=staff), referred_member=member,
                amount=staff_amount, period=period, loan=loan, gov=gov,
            )
            if earned:
                created += earned
                bonus = cls._maybe_target_bonus(staff, period, gov)
                if bonus:
                    created.append(bonus)

        for c in created:
            logger.info(
                "[Commission] %s %s earned KES %s (%s) for client %s",
                c.earner_type, c.member_id or c.staff_id, c.amount, c.kind, member.pk,
            )
        return created

    @classmethod
    def _earn(cls, earner_type, earner, *, referred_member, amount, period, loan, gov) -> list:
        """
        The commissions one side earns for one new client: the amount itself, or,
        with a referral target, a 0 that counts toward it plus the amount once
        every full target.
        """
        target = referral_target(gov, earner_type)
        if not target:
            c = cls._create(earner_type=earner_type, referred_member=referred_member,
                            amount=amount, period=period, loan=loan, **earner)
            return [c] if c else []

        # Lock the earner so two new clients at once can't both earn the same target.
        model = type(next(iter(earner.values())))
        model.objects.select_for_update().filter(pk=next(iter(earner.values())).pk).first()
        mine = Commission.objects.filter(earner_type=earner_type, **earner)
        done = counted_toward_target(mine)
        counted = cls._create(
            earner_type=earner_type, referred_member=referred_member, amount=ZERO, period=period, loan=loan,
            status=S.PAID,   # nothing is owed for the client itself
            note=f"Counts toward the target: {done % target + 1} of {target}", **earner,
        )
        if counted is None:
            return []
        created = [counted]
        due = (done + 1) // target
        reached = mine.filter(kind=Commission.Kind.REFERRAL_TARGET).count()
        if due > reached:
            created.append(Commission.objects.create(
                kind=Commission.Kind.REFERRAL_TARGET, earner_type=earner_type, referred_member=referred_member,
                amount=amount, period=period, note=f"Target reached: {target} new clients", **earner,
            ))
        return created

    @staticmethod
    def _create(**fields):
        """Create one referral commission, or None if this client already earned that side one."""
        if Commission.objects.filter(
            kind=Commission.Kind.REFERRAL, earner_type=fields["earner_type"],
            referred_member=fields["referred_member"],
        ).exists():
            return None
        try:
            with transaction.atomic():
                return Commission.objects.create(kind=Commission.Kind.REFERRAL, **fields)
        except IntegrityError:
            return None   # raced with another accrual for the same client

    @staticmethod
    def _maybe_target_bonus(staff, period, gov):
        target = gov.staff_monthly_client_target
        if not target or gov.staff_target_bonus <= 0:
            return None
        count = Commission.objects.filter(
            kind=Commission.Kind.REFERRAL, earner_type=EarnerType.STAFF, staff=staff, period=period,
        ).exclude(status=S.REVERSED).count()
        if count < target:
            return None
        if Commission.objects.filter(kind=Commission.Kind.TARGET_BONUS, staff=staff, period=period).exists():
            return None
        try:
            with transaction.atomic():
                return Commission.objects.create(
                    kind=Commission.Kind.TARGET_BONUS, earner_type=EarnerType.STAFF, staff=staff,
                    period=period, amount=gov.staff_target_bonus,
                    note=f"Brought in {target} new clients in {period:%B %Y}",
                )
        except IntegrityError:
            return None

    @staticmethod
    def _notify(c):
        """In-app + push alert to the earner. Best-effort."""
        try:
            from notifications.models.in_app import InAppNotification
            from notifications.services.push_service import push_notification
            earner = c.earner
            tenant_user = earner.tenant_user if c.earner_type == EarnerType.CLIENT else earner
            if tenant_user is None or not tenant_user.user_id:
                return
            if c.kind == Commission.Kind.REFERRAL and c.amount == ZERO:
                title, message = "New client counted", f"{c.referred_member.full_name} joined. {c.note}."
            elif c.kind == Commission.Kind.REFERRAL_TARGET:
                title, message = "Target reached", f"You earned {_sym()} {c.amount:,.2f}. {c.note}."
            elif c.kind == Commission.Kind.TARGET_BONUS:
                title, message = "Target met", f"You earned a bonus of {_sym()} {c.amount:,.2f}. {c.note}."
            elif c.kind == Commission.Kind.INTEREST:
                title = "Commission earned"
                ref = f" ({c.loan.application_ref})" if c.loan and c.loan.application_ref else ""
                message = (f"You earned {_sym()} {c.amount:,.2f}: "
                           f"{c.referred_member.full_name} paid {_sym()} {c.base_amount:,.2f} interest{ref}.")
            elif c.kind == Commission.Kind.LOAN_CLEARED:
                title = "Commission earned"
                ref = f" ({c.loan.application_ref})" if c.loan and c.loan.application_ref else ""
                message = (f"You earned {_sym()} {c.amount:,.2f}: "
                           f"{c.referred_member.full_name} cleared their loan{ref}.")
            else:
                title = "Commission earned"
                message = f"You earned {_sym()} {c.amount:,.2f} for bringing in {c.referred_member.full_name}."
            push_notification(
                event_type=InAppNotification.EventType.COMMISSION_EARNED,
                user_id=tenant_user.user_id, title=title, message=message,
                data={"commission_id": c.pk}, priority="normal",
            )
        except Exception:
            logger.exception("[Commission] could not notify earner of commission %s", c.pk)

    # ── Cancelling ────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def cancel(*, commission_id, user) -> Commission:
        """Cancel an unpaid commission (e.g. a referral that wasn't genuine). Final."""
        c = Commission.objects.select_for_update().get(pk=commission_id)
        if c.status == S.REVERSED:
            raise ValueError("This commission is already cancelled.")
        if c.paid_amount > ZERO:
            raise ValueError("Part of this commission has been paid. Void that payment first.")
        c.status = S.REVERSED
        c.reversed_at = timezone.now()
        c.reversed_by = user
        c.save(update_fields=["status", "reversed_at", "reversed_by"])
        return c

    # ── Paying ────────────────────────────────────────────────────────

    @staticmethod
    @transaction.atomic
    def pay_out(
        *, earner_type, earner_id, paid_by, method, reference="", note="",
        amount=None, period_to=None,
    ) -> CommissionPayout:
        """
        Record a payment to one earner. `amount` (default: everything owed) is
        applied to their unpaid commissions oldest first; the one it runs out on
        is left partly paid. `period_to` limits it to commissions earned up to
        the end of that month (a month-end pay run).
        """
        qs = (
            Commission.objects.select_for_update()
            .filter(earner_filter(earner_type, earner_id), status__in=[S.PENDING, S.PARTIAL])
            .order_by("created_at", "id")
        )
        if period_to is not None:
            qs = qs.filter(period__lte=period_to)
        rows = list(qs)
        owed = sum((r.amount - r.paid_amount for r in rows), ZERO)
        if not rows or owed <= ZERO:
            raise ValueError("Nothing is owed to this person.")

        amount = owed if amount in (None, "") else Decimal(str(amount)).quantize(CENT, rounding=ROUND_HALF_UP)
        if amount <= ZERO:
            raise ValueError("Enter an amount greater than zero.")
        if amount > owed:
            raise ValueError(f"That is more than is owed. The most you can pay is {_sym()} {owed:,.2f}.")

        payout = CommissionPayout.objects.create(
            earner_type=earner_type,
            member_id=earner_id if earner_type == EarnerType.CLIENT else None,
            staff_id=earner_id if earner_type == EarnerType.STAFF else None,
            amount=amount, method=method, reference=reference, note=note, paid_by=paid_by,
        )
        remaining = amount
        for c in rows:
            if remaining <= ZERO:
                break
            portion = min(c.amount - c.paid_amount, remaining)
            remaining -= portion
            c.paid_amount += portion
            c.status = _status_for(c)
            c.paid_at = payout.paid_at if c.status == S.PAID else None
            c.payout = payout
            c.save(update_fields=["paid_amount", "status", "paid_at", "payout"])
            CommissionPayoutAllocation.objects.create(payout=payout, commission=c, amount=portion)

        logger.info("[Commission] Paid %s %s KSh %s of %s owed (%s %s)",
                    earner_type, earner_id, amount, owed, method, reference)
        return payout

    @staticmethod
    @transaction.atomic
    def void_payout(*, payout_id) -> CommissionPayout:
        """Undo a payment recorded in error: what it covered is owed again."""
        payout = CommissionPayout.objects.select_for_update().get(pk=payout_id)
        for alloc in list(payout.allocations.all()):
            c = Commission.objects.select_for_update().get(pk=alloc.commission_id)
            c.paid_amount = max(c.paid_amount - alloc.amount, ZERO)
            c.status = _status_for(c)
            alloc.delete()
            latest = c.allocations.select_related("payout").order_by("-payout__paid_at", "-id").first()
            c.payout = latest.payout if latest else None
            c.paid_at = latest.payout.paid_at if (latest and c.status == S.PAID) else None
            c.save(update_fields=["paid_amount", "status", "paid_at", "payout"])
        snapshot = CommissionPayout(
            pk=payout.pk, earner_type=payout.earner_type, member_id=payout.member_id,
            staff_id=payout.staff_id, amount=payout.amount, method=payout.method,
            reference=payout.reference, paid_at=payout.paid_at,
        )
        payout.delete()
        return snapshot

    # ── Totals ────────────────────────────────────────────────────────

    @staticmethod
    def totals(qs) -> dict:
        """Earned / paid / owed over a commission queryset. Cancelled ones count for nothing."""
        agg = qs.exclude(status=S.REVERSED).aggregate(
            earned=Sum("amount"), paid=Sum("paid_amount"),
            count=Count("id", filter=Q(kind=Commission.Kind.REFERRAL)),
            cleared=Count("id", filter=Q(kind=Commission.Kind.LOAN_CLEARED)),
            bonuses=Sum("amount", filter=Q(kind=Commission.Kind.TARGET_BONUS)),
            interest=Sum("amount", filter=Q(kind=Commission.Kind.INTEREST)),
        )
        earned = agg["earned"] or ZERO
        paid = agg["paid"] or ZERO
        return {
            "earned": earned,
            "paid": paid,
            "pending": earned - paid,
            "clients": agg["count"] or 0,
            "loans_cleared": agg["cleared"] or 0,
            "bonuses": agg["bonuses"] or ZERO,
            "interest": agg["interest"] or ZERO,
        }
