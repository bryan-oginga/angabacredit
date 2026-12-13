# loans/api/views/loan_calculator.py
import logging
from decimal import Decimal, ROUND_HALF_UP

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from loans.api.views.loan_products import _CAN_SEE_PRODUCTS
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct

logger = logging.getLogger("loans.calculator")

_CENTS = Decimal("0.01")


class LoanCalculationPreviewSerializer(serializers.Serializer):
    loan_product     = serializers.PrimaryKeyRelatedField(queryset=LoanProduct.objects.all())
    principal_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    interest_rate    = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, allow_null=True)
    legal_fee_rate   = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    processing_fee   = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    term_override    = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    cycle_override   = serializers.CharField(required=False, allow_blank=True, max_length=20)
    term_unit_override = serializers.CharField(required=False, allow_blank=True, max_length=10)
    extra_fees       = serializers.JSONField(required=False)
    # When the money would go out — the Loan Calculator quotes a planned
    # disbursement date; omitted = today.
    start_date       = serializers.DateField(required=False, allow_null=True)
    # The client it's for (application form) — brings in a registration fee
    # they pay through their first loan. The Loan Calculator leaves it out.
    applicant        = serializers.IntegerField(required=False, allow_null=True)

    def validate_extra_fees(self, value):
        from loans.services.extra_fees import validate_extra_fees
        try:
            return validate_extra_fees(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))


def _build_loan(product, principal, data):
    """Unsaved loan with the approval-time math applied (_calculate_loan_details)."""
    loan = LoanApplication(
        loan_product=product,
        principal_amount=Decimal(principal),
        interest_rate=data.get("interest_rate"),
        legal_fee_rate=data.get("legal_fee_rate"),
        processing_fee=data.get("processing_fee"),
        term_override=data.get("term_override"),
        cycle_override=data.get("cycle_override") or "",
        term_unit_override=(data.get("term_unit_override") or "") if data.get("term_override") else "",
        extra_fees=data.get("extra_fees") or [],
    )
    if data.get("applicant"):
        from members.models import Member
        loan.applicant = Member.objects.filter(pk=data["applicant"]).first()
    if loan.interest_rate is None:
        loan.interest_rate = product.interest_rate
    loan._calculate_loan_details()
    return loan


def _start(data):
    from settings.utils import tenant_localdate
    return data.get("start_date") or tenant_localdate()


def _schedule(loan, start):
    from loans.services.loan_terms import loan_schedule
    return loan_schedule(loan, start, total=loan.total_repayment)


def cost_of_credit(received, total_repayment, rows, start):
    """
    (total cost of credit, APR %) for a loan paying out `received` on `start`
    and repaid by `rows`.

    Total cost of credit = everything repaid minus the cash received, so fees
    taken off the payout and interest withheld upfront count as cost.
    APR = the daily rate that discounts the installments back to the cash
    received, × 365 (nominal, not compounded). None when it can't be stated.
    """
    received = Decimal(received)
    total_cost = (Decimal(total_repayment) - received).quantize(_CENTS, ROUND_HALF_UP)
    if received <= 0 or total_cost <= 0 or not rows:
        return total_cost, None
    flows = [(float(r.amount), max((r.due_date - start).days, 0)) for r in rows]
    target = float(received)

    def present_value(rate):
        return sum(amount / (1 + rate) ** days for amount, days in flows)

    lo, hi = 0.0, 1.0                    # daily rate; 1.0 = 36,500% a year
    if present_value(hi) > target:       # everything due on day 0, or absurd cost
        return total_cost, None
    for _ in range(80):
        mid = (lo + hi) / 2
        if present_value(mid) > target:
            lo = mid
        else:
            hi = mid
    apr = Decimal(str(lo * 365 * 100)).quantize(_CENTS, ROUND_HALF_UP)
    return total_cost, apr


class LoanCalculationPreviewView(APIView):
    """
    Read-only loan math preview — no DB writes.

    Builds an unsaved LoanApplication and calls _calculate_loan_details(), the
    exact method LoanApprovalService.approve() calls at approval time. This
    endpoint exists so the frontend never re-implements the fee/interest math
    itself — the application-form preview, the approved totals, and the
    generated repayment schedule all flow from this one function and can
    never drift from each other.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = LoanCalculationPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload, error = quote_payload(request, serializer.validated_data)
        if error:
            return error
        payload["available_funds"] = _available_funds_for(request)
        return Response(payload, status=status.HTTP_200_OK)


def _available_funds_for(request):
    """
    Money there is to lend, when "Only lend available funds" is on — so the
    application form can warn while the amount is typed, not only when the
    disbursement is refused (LoanDisbursementService._check_available_funds).
    Staff only: a client applying from the portal never sees the lender's cash.
    None when the rule is off, Accounting is off, or the caller isn't staff.
    """
    try:
        role = request.user.tenant_profile.role
    except Exception:
        role = None
    if not role or role in ("member", "investor"):
        return None
    from finance.services.accounting_service import is_enabled as accounting_on
    from loans.services.available_funds import available_funds
    from settings.models.governance_settings import GovernanceSettings

    governance = GovernanceSettings.objects.first()
    if not getattr(governance, "limit_disbursement_to_funds", False) or not accounting_on():
        return None
    return str(max(available_funds()["available"], Decimal("0")))


def quote_payload(request, data):
    """
    (payload, None) — the full quote for validated preview fields — or
    (None, error Response). Shared by the preview and the quote email, so an
    emailed quote is exactly what the calculator showed.
    """
    loan_product = data["loan_product"]

    limit_errors = loan_product.per_loan_errors(rate=data.get("interest_rate"), term=data.get("term_override"),
                                                  cycle=data.get("cycle_override") or None,
                                                  unit=(data.get("term_unit_override") or None) if data.get("term_override") else None)
    if limit_errors:
        return None, Response(limit_errors, status=status.HTTP_400_BAD_REQUEST)

    try:
        loan = _build_loan(loan_product, data["principal_amount"], data)
    except Exception as exc:
        return None, Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    effective_legal_fee_rate = loan._get_legal_fee_rate()

    # The exact schedule the loan would get if disbursed on `start` — same
    # engine as LoanApprovalService.create_repayment_schedule().
    from loans.services.agreement import currency_symbol, organisation
    from loans.services.loan_terms import resolve_method
    method = resolve_method(loan_product)
    start = _start(data)
    rows = _schedule(loan, start)
    total_cost, apr = cost_of_credit(loan.disbursement_amount, loan.total_repayment, rows, start)
    installments = [
        {
            "number":              r.number,
            "due_date":            r.due_date.isoformat(),
            "amount":              str(r.amount),
            "principal_component": str(r.principal),
            "interest_component":  str(r.interest),
            "fee_component":       str(r.fee),
        }
        for r in rows
    ]

    return {
        "product_name":                loan_product.name,
        "start_date":                  start.isoformat(),
        "currency":                    currency_symbol(),
        # Letterhead for the printable quote (Loan Calculator page).
        "organisation":                organisation(request),
        "principal":                   str(loan.principal_amount),
        "interest_rate":               str(loan.interest_rate),
        "interest":                    str(loan.loan_yield),
        "legal_fee":                   str(loan.legal_fee),
        "legal_fee_rate":              str(effective_legal_fee_rate),
        "processing_fee":              str(loan.processing_fee),
        "extra_fees":                  loan.extra_fees,
        "total_repayment":             str(loan.total_repayment),
        "net_disbursement":            str(loan.net_disbursement),
        "interest_withheld":           str(loan.interest_withheld),
        # Which charges come off the payout (the rest are in total_repayment).
        "withholds": {c: loan_product.withholds(c) for c in ("processing_fee", "legal_fee", "interest")},
        "disbursement_amount":         str(loan.disbursement_amount),
        "disbursement_type":           loan_product.disbursement_type,
        # Everything the client pays beyond the cash they receive, and that
        # cost as a yearly rate (see cost_of_credit). apr is null when it
        # can't be expressed (nothing received, or no cost).
        "total_cost_of_credit":        str(total_cost),
        "apr":                         None if apr is None else str(apr),
        "interest_calculation_method": method,
        "interest_rate_period":        loan_product.interest_rate_period,
        "term":                        loan.term_label,
        "installments":                installments,
    }, None


class LoanSolveAmountSerializer(LoanCalculationPreviewSerializer):
    principal_amount = None    # that's what we're solving for
    target           = serializers.ChoiceField(choices=["installment", "receive"])
    target_amount    = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("1"))


# Search ceiling when the product has no maximum amount.
_SOLVE_CEILING = 100_000_000


class LoanSolveAmountView(APIView):
    """
    POST /api/v1/loans/loan-applications/solve-amount/

    Work a loan backwards for the Loan Calculator:
      target=installment — the largest whole amount whose biggest installment
                           is at most target_amount ("I can pay 3,000 a week");
      target=receive     — the smallest whole amount that pays out at least
                           target_amount after deductions ("I need 20,000 in hand").
    Binary-searches the principal through the same math as the preview, so the
    answer is exact for the product, adjusted terms and charges. No DB writes.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = LoanSolveAmountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        product = data["loan_product"]

        limit_errors = product.per_loan_errors(rate=data.get("interest_rate"), term=data.get("term_override"),
                                                  cycle=data.get("cycle_override") or None,
                                                  unit=(data.get("term_unit_override") or None) if data.get("term_override") else None)
        if limit_errors:
            return Response(limit_errors, status=status.HTTP_400_BAD_REQUEST)

        mode, target = data["target"], data["target_amount"]
        start = _start(data)

        def measure(principal):
            loan = _build_loan(product, principal, data)
            if mode == "receive":
                return loan.disbursement_amount
            return max((r.amount for r in _schedule(loan, start)), default=Decimal("0"))

        max_amount = int(product.max_amount) if product.max_amount and product.max_amount > 0 else None
        ceiling = max_amount or _SOLVE_CEILING
        try:
            if mode == "installment":
                if measure(1) > target:
                    return Response({"detail": "That repayment is too small for any loan on this product."},
                                    status=status.HTTP_400_BAD_REQUEST)
                if measure(ceiling) <= target:
                    answer = ceiling
                else:
                    lo, hi = 1, ceiling          # measure(lo) <= target < measure(hi)
                    while hi - lo > 1:
                        mid = (lo + hi) // 2
                        if measure(mid) <= target:
                            lo = mid
                        else:
                            hi = mid
                    answer = lo
            else:
                if measure(ceiling) < target:
                    msg = (f"The product's maximum of {max_amount:,} doesn't pay out that much."
                           if max_amount else "No loan on this product pays out that much.")
                    return Response({"detail": msg}, status=status.HTTP_400_BAD_REQUEST)
                lo, hi = 0, ceiling              # measure(lo) < target <= measure(hi)
                while hi - lo > 1:
                    mid = (lo + hi) // 2
                    if measure(mid) >= target:
                        hi = mid
                    else:
                        lo = mid
                answer = hi
        except Exception as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        min_amount = product.min_amount or Decimal("0")
        return Response({
            "principal_amount": str(Decimal(answer).quantize(_CENTS)),
            # Hit the product maximum before reaching the target installment.
            "capped":           mode == "installment" and answer == max_amount,
            "below_minimum":    Decimal(answer) < min_amount,
        })


class LoanQuoteEmailSerializer(LoanCalculationPreviewSerializer):
    email       = serializers.EmailField()
    client_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    show_apr    = serializers.BooleanField(required=False, default=True)


_RATE_PERIOD = {"loan": "for the whole loan", "day": "per day", "week": "per week",
                "month": "per month", "year": "per year"}


def _quote_email_context(payload, client_name, show_apr, prepared_by):
    """Display-ready strings for tenants/emails/loan_quote.html."""
    from datetime import date
    cur = payload["currency"]

    def money(v):
        return f"{cur} {Decimal(v):,.2f}"

    def day(iso):
        return date.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")

    rows = payload["installments"]
    fee_only = [r for r in rows if Decimal(r["principal_component"]) == 0
                and Decimal(r["interest_component"]) == 0 and Decimal(r["fee_component"]) > 0]
    regular = [r for r in rows if r not in fee_only]
    amounts = {Decimal(r["amount"]) for r in regular}
    if not regular:
        installment_label, installment_value = "Repayment", money(payload["total_repayment"])
    elif len(regular) == 1:
        installment_label, installment_value = f"Single repayment, {day(regular[0]['due_date'])}", money(regular[0]["amount"])
    elif max(amounts) - min(amounts) < Decimal("0.01"):
        installment_label, installment_value = f"{len(regular)} installments of", money(regular[0]["amount"])
    else:
        installment_label, installment_value = f"First of {len(regular)} installments", money(regular[0]["amount"])

    w = payload["withholds"]
    charges = []
    if Decimal(payload["processing_fee"]) > 0:
        charges.append(("Processing fee", payload["processing_fee"], w.get("processing_fee")))
    if Decimal(payload["legal_fee"]) > 0:
        charges.append((f"Chattel fee ({Decimal(payload['legal_fee_rate']).normalize():f}%)", payload["legal_fee"], w.get("legal_fee")))
    for f in payload["extra_fees"] or []:
        if Decimal(str(f.get("amount") or 0)) <= 0:
            continue   # a product charge waived for this loan
        charges.append((f.get("name", "Charge"), f.get("amount", 0), f.get("deduct")))

    has_fees = any(Decimal(r["fee_component"]) > 0 for r in rows)
    return {
        "client_name":       client_name,
        "prepared_by":       prepared_by,
        "product_name":      payload["product_name"],
        "term":              payload["term"],
        "rate":              f"{Decimal(payload['interest_rate']).normalize():f}% {_RATE_PERIOD.get(payload['interest_rate_period'], '')}".strip(),
        "start_date":        day(payload["start_date"]),
        "receives":          money(payload["disbursement_amount"]),
        "installment_label": installment_label,
        "installment_value": installment_value,
        "total_repayment":   money(payload["total_repayment"]),
        "principal":         money(payload["principal"]),
        "interest":          money(payload["interest"]),
        "charges":           [{"name": n, "amount": money(a), "deducted": bool(d)} for n, a, d in charges],
        "interest_withheld": money(payload["interest_withheld"]) if w.get("interest") and Decimal(payload["interest_withheld"]) > 0 else None,
        "total_cost":        money(payload["total_cost_of_credit"]),
        "apr":               f"{Decimal(payload['apr']):.2f}%" if show_apr and payload["apr"] is not None else None,
        "has_fees":          has_fees,
        "rows": [
            {"number": r["number"], "due": day(r["due_date"]), "principal": money(r["principal_component"]),
             "interest": money(r["interest_component"]), "fee": money(r["fee_component"]), "amount": money(r["amount"])}
            for r in rows
        ],
    }


class LoanQuoteEmailView(APIView):
    """
    POST /api/v1/loans/loan-applications/quote-email/

    Email the Loan Calculator quote to a client. Takes the preview fields plus
    email / client_name / show_apr; the quote is recalculated here (never taken
    from the browser) and sent from the organisation's own address through the
    notification dispatcher (event "loan_quote", email only). Staff only.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, _CAN_SEE_PRODUCTS]

    def post(self, request):
        serializer = LoanQuoteEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        payload, error = quote_payload(request, data)
        if error:
            return error

        tu = getattr(request, "tenant_user", None)
        prepared_by = " ".join(x for x in (getattr(tu, "first_name", ""), getattr(tu, "last_name", "")) if x).strip()
        context = _quote_email_context(payload, data["client_name"].strip(), data["show_apr"], prepared_by)

        from notifications.services.dispatcher import NotificationDispatcher
        try:
            sent = NotificationDispatcher().trigger(
                "loan_quote", {"email": data["email"], "name": context["client_name"] or data["email"]}, context,
                push=False, send_sms=False, sent_by=request.user,
                log_metadata={"product": payload["product_name"], "principal": payload["principal"]},
            )
        except Exception:
            logger.exception("Loan quote email failed")
            return Response({"detail": "The email couldn't be sent. Please try again."},
                            status=status.HTTP_502_BAD_GATEWAY)
        if not (sent or {}).get("email"):
            return Response({"detail": "Email wasn't sent — email notifications are switched off in Organization settings."},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": f"Quote sent to {data['email']}."})


class ProductSchedulePreviewSerializer(serializers.Serializer):
    """Unsaved product settings, as the product form holds them."""
    interest_rate         = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal("0"))
    principal             = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("1"),
                                                     required=False, default=Decimal("10000"))
    loan_duration         = serializers.IntegerField(min_value=1)
    loan_type             = serializers.ChoiceField(choices=LoanProduct.LoanType.choices, required=False,
                                                    default=LoanProduct.LoanType.INSTALLMENT)
    duration_unit         = serializers.ChoiceField(choices=LoanProduct.DurationUnit.choices, required=False,
                                                    default=LoanProduct.DurationUnit.DAYS)
    installment_frequency = serializers.IntegerField(min_value=1, required=False, default=7)
    interest_method       = serializers.ChoiceField(choices=LoanProduct.InterestMethod.choices, required=False,
                                                    default=LoanProduct.InterestMethod.DEFAULT)
    interest_rate_period  = serializers.ChoiceField(choices=LoanProduct.RatePeriod.choices, required=False,
                                                    default=LoanProduct.RatePeriod.LOAN)
    repayment_cycle       = serializers.ChoiceField(choices=LoanProduct.RepaymentCycle.choices, required=False,
                                                    allow_blank=True, default="")
    term_unit             = serializers.ChoiceField(choices=LoanProduct.TermUnit.choices, required=False,
                                                    allow_blank=True, default="")
    installment_rounding  = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"),
                                                     required=False, default=Decimal("0"))


class ProductSchedulePreviewView(APIView):
    """
    POST /api/v1/loans/loan-products/preview-schedule/

    The schedule a product would give a sample loan disbursed today — for the
    product form, before the product is saved. Interest only (no fees).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from loans.services.loan_terms import loan_interest, loan_schedule, resolve_method
        from settings.utils import tenant_localdate

        serializer = ProductSchedulePreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        principal = data.pop("principal")

        product = LoanProduct(**data)
        if product.uses_flexible_terms:
            product.loan_type = LoanProduct.LoanType.BULLET if product.is_lump_sum else LoanProduct.LoanType.INSTALLMENT
        try:
            product.installments = product.derive_installments()
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        if not product.installments:
            return Response({"detail": "The loan term is shorter than one repayment cycle."},
                            status=status.HTTP_400_BAD_REQUEST)

        loan = LoanApplication(loan_product=product, principal_amount=principal, interest_rate=data["interest_rate"])
        interest = loan_interest(loan)
        rows = loan_schedule(loan, tenant_localdate(), total=principal + interest)
        return Response({
            "installments":    len(rows),
            "term":            product.term_label,
            "method":          resolve_method(product),
            "principal":       str(principal),
            "total_interest":  str(interest),
            "total_repayment": str(principal + interest),
            "rows": [
                {"number": r.number, "due_date": r.due_date.isoformat(), "amount": str(r.amount),
                 "principal": str(r.principal), "interest": str(r.interest)}
                for r in rows
            ],
        })
