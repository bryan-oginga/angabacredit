from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
from loans.models.loan_product import LoanProduct
from portal.api.views.mixins import MemberResolveMixin

import logging
logger = logging.getLogger("portal.loan_apply")


def _applications_open():
    """Governance → Allow Online Loan Applications (on unless the lender turned it off)."""
    from settings.models.governance_settings import GovernanceSettings
    governance = GovernanceSettings.objects.first()
    return governance is None or governance.allow_online_loan_applications


CLOSED_MESSAGE = "Online loan applications aren't open. Please contact your lender to apply."


def _offered_online(product, member):
    """Products a client can apply for on their own: no collateral to capture, employer linked for check-off."""
    if product.collateral_required:
        return False
    if product.checkoff and member.employer_id is None:
        return False
    return True


class MemberLoanApplyView(MemberResolveMixin, APIView):
    """
    GET  /api/v1/portal/loans/apply/   products the client can apply for + their limit
    POST /api/v1/portal/loans/apply/   {loan_product, principal_amount, term_override?, custom_fields?}

    Web client portal only. The application lands as Pending for staff to
    review and approve — the same validation as a staff-entered application
    (AddLoanApplicationSerializer), minus every rate/fee override. Refused
    for mobile-app tokens: the Play listing is approved as account servicing
    with no loan applications (see portal/test_mobile_app.py).
    """

    permission_classes = [IsAuthenticated]

    def _web_only(self, request):
        claims = request.auth or {}
        if claims.get("channel") == "MOBILE":
            return Response(
                {"detail": "Loan applications aren't available in the app. Please contact your institution."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def get(self, request):
        member, err = self.resolve_member(request)
        if err:
            return err
        refused = self._web_only(request)
        if refused:
            return refused

        if not _applications_open():
            return Response({"applications_open": False, "can_apply": False, "detail": CLOSED_MESSAGE,
                             "loan_limit": member.loan_limit, "credit_score": member.credit_score, "products": []})

        from loans.api.views.custom_fields import product_form

        score = member.credit_score or 0
        products = []
        for p in LoanProduct.objects.filter(is_active=True).order_by("name"):
            if not _offered_online(p, member):
                continue
            products.append({
                "id":                   p.id,
                "name":                 p.name,
                "description":          p.description or "",
                "min_amount":           p.min_amount,
                "max_amount":           min(p.max_amount, member.loan_limit) if member.loan_limit else p.max_amount,
                "interest_rate":        p.interest_rate,
                "interest_rate_period": p.get_interest_rate_period_display(),
                "term_label":           p.term_label,
                "term_unit":            p.term_unit_label,
                "min_term":             p.min_term,
                "max_term":             p.max_term,
                "eligible":             score >= p.minimum_credit_score,
                "minimum_credit_score": p.minimum_credit_score,
                # Item types (TV, Laptop…): show a field when its `categories` is empty or holds the chosen one.
                "categories":           (form := product_form(p))["categories"],
                "loan_fields":          form["loan_fields"],
            })

        return Response({
            "applications_open": True,
            "can_apply":    bool(member.is_activated and member.credit_score is not None),
            "loan_limit":   member.loan_limit,
            "credit_score": member.credit_score,
            "products":     products,
        })

    def post(self, request):
        member, err = self.resolve_member(request)
        if err:
            return err
        refused = self._web_only(request)
        if refused:
            return refused

        if not _applications_open():
            return Response({"detail": CLOSED_MESSAGE}, status=status.HTTP_403_FORBIDDEN)

        try:
            product = LoanProduct.objects.filter(pk=int(request.data.get("loan_product")), is_active=True).first()
        except (TypeError, ValueError):
            product = None
        if product is None or not _offered_online(product, member):
            return Response({"detail": "This loan product isn't available to apply for online."},
                            status=status.HTTP_400_BAD_REQUEST)

        # Whitelist: the applicant is always the signed-in client, and rates,
        # fees, guarantors and overrides stay with staff.
        data = {
            "applicant":        member.pk,
            "loan_product":     product.pk,
            "principal_amount": request.data.get("principal_amount"),
            "custom_fields":    request.data.get("custom_fields") or {},
            "product_category": request.data.get("product_category") or None,
        }
        if request.data.get("term_override") not in (None, ""):
            data["term_override"] = request.data.get("term_override")

        serializer = AddLoanApplicationSerializer(data=data, context={"request": request})
        if not serializer.is_valid():
            return Response({"detail": _first_error(serializer.errors), "errors": serializer.errors},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            loan = serializer.save()
        except Exception as exc:
            detail = getattr(exc, "detail", None)
            if detail is None:
                logger.exception("Client loan application failed for member %s", member.pk)
                return Response({"detail": "We couldn't submit your application. Please try again."},
                                status=status.HTTP_500_INTERNAL_SERVER_ERROR)
            return Response({"detail": _first_error(detail)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {"application_ref": loan.application_ref, "id": loan.id, "loan_status": loan.loan_status},
            status=status.HTTP_201_CREATED,
        )


def _first_error(errors):
    """First readable message out of a DRF error structure."""
    if isinstance(errors, dict):
        for value in errors.values():
            msg = _first_error(value)
            if msg:
                return msg
        return ""
    if isinstance(errors, (list, tuple)):
        return _first_error(errors[0]) if errors else ""
    return str(errors)
