import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError

from loans.models.loan_application import LoanApplication
from loans.services.disbursement_service import PAYMENT_METHODS, LoanDisbursementService
from loans.api.serializers.disburse_loan_serializer import DisburseLoanSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from tenant_accounts.permissions.loans import LoanDisbursePermission

from loans.services.manual_repayment_service import mpesa_code_required

logger = logging.getLogger("loans.disbursement")


def _validation_response(e):
    msg = e.messages[0] if e.messages else str(e)
    body = {"detail": msg}
    if msg.startswith("Processing fee not paid"):
        body["code"] = "upfront_fee_unpaid"   # the UI offers "disburse without it"
    return Response(body, status=status.HTTP_400_BAD_REQUEST)


def _money(amount):
    from lendpoint.common.table_export import currency_symbol
    return f"{currency_symbol()} {amount:,.2f}"


def _clean(value):
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, str):
        return value.strip()
    return value


def _payout_details(loan, method, data):
    """
    (what the confirmation code is bound to, who it's going to in words).
    Anything here changing after the code is sent makes the code invalid.
    """
    payee = {"type": loan.payee_type, "kind": loan.payee_kind, "name": loan.payee_name, "channel": loan.payee_channel,
             "account": loan.payee_account, "bank": loan.payee_bank, "reference": loan.payee_reference}
    borrower = loan.applicant.full_name or "the borrower"
    phone = loan.applicant.phone_number or ""
    details = {"method": method, "borrower_phone": phone, "payee": payee}
    if method == "bank":
        dest = _clean(data.get("destination") or {})
        details.update(bank_connection=str(data.get("bank_connection") or ""), destination=dest)
        if dest.get("channel") == "bank":
            to = f"{dest.get('name') or 'account'} (account {dest.get('account_number', '')})"
        else:
            to = f"{borrower} ({dest.get('phone') or phone})"
    elif method == "kopokopo":
        dest = _clean(data.get("destination") or {})
        details.update(destination=dest)
        if loan.payee_type == "third_party":
            to = loan.payee_label() or "the payee"
        else:
            to = f"{borrower} ({dest.get('phone') or phone})"
    else:
        to = f"{borrower} ({phone})"
    return details, to


class DisburseLoanAPIView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, LoanDisbursePermission, CanViewLoan]
    throttle_scope = "staff_write"

    def patch(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        # branch/officer scoping — see ApproveLoanAPIView for rationale.
        self.check_object_permissions(request, loan)

        # "auto" = M-Pesa B2C, "bank" = a bank integration (banking app),
        # "kopokopo" = Kopo Kopo Send Money, "manual" = recorded only
        disbursement_method = request.data.get("disbursement_method", "auto")
        enqueue             = disbursement_method != "manual"
        via_bank            = disbursement_method == "bank"
        via_kopokopo        = disbursement_method == "kopokopo"
        if via_bank:
            from settings.models.tenant_features import TenantFeatures
            if not TenantFeatures.for_tenant().is_enabled("bank_integrations"):
                return Response({"detail": "Bank integrations aren't included in your plan."},
                                status=status.HTTP_403_FORBIDDEN)
            if not request.data.get("bank_connection"):
                return Response({"detail": "Choose the bank account to send from."},
                                status=status.HTTP_400_BAD_REQUEST)

        payment_method = str(request.data.get("payment_method") or "").strip().lower()
        payment_account = str(request.data.get("payment_account") or "").strip()[:60]
        if payment_method and payment_method not in PAYMENT_METHODS:
            return Response({"detail": "Choose MTN Mobile Money, Airtel Money, bank or cash."}, status=status.HTTP_400_BAD_REQUEST)

        if (disbursement_method == "manual" and payment_method == "mpesa"
                and not str(request.data.get("payment_reference") or "").strip() and mpesa_code_required()):
            return Response({"detail": "Enter the mobile money transaction code."}, status=status.HTTP_400_BAD_REQUEST)

        if disbursement_method == "manual":
            from loans.services.action_approval import Kind, hold_if_required
            held = hold_if_required(
                request, Kind.MANUAL_DISBURSEMENT, loan=loan, amount=loan.principal_amount,
                payload={"disbursement_date": request.data.get("disbursement_date"),
                         "payment_reference": request.data.get("payment_reference", ""),
                         "payment_method": payment_method, "payment_account": payment_account,
                         "allow_unpaid_fee": str(request.data.get("allow_unpaid_fee", "")).lower() in ("1", "true", "yes")},
                summary=f"{loan.application_ref}: mark {loan.principal_amount:,.2f} as sent "
                        f"(ref {request.data.get('payment_reference') or '—'}).",
            )
            if held:
                return held

        allow_unpaid_fee = str(request.data.get("allow_unpaid_fee", "")).lower() in ("1", "true", "yes")

        # Money actually leaves on these paths, so the staff member confirms
        # with a code sent to their own phone (loans.services.disbursement_otp).
        # Cheap checks run first so the unpaid-fee question comes before the code.
        otp = None
        if enqueue:
            from loans.services import upfront_fee
            from loans.services.disbursement_otp import gate
            try:
                LoanDisbursementService.validate_approved(loan)
                upfront_fee.check_before_disbursement(loan, allow_unpaid=allow_unpaid_fee)
            except ValidationError as e:
                return _validation_response(e)
            details, to = _payout_details(loan, disbursement_method, request.data)
            otp = gate(request, loan, "disburse", details, summary=f"{_money(loan.disbursement_amount)} to {to}")
            if otp.response is not None:
                return otp.response

        # disbursement_date is only honoured on manual path — ignored for auto/enqueue
        disbursement_date = request.data.get("disbursement_date", None) if not enqueue else None

        try:
            disbursed_loan = LoanDisbursementService.disburse(
                loan,
                enqueue=enqueue,
                disbursement_date=disbursement_date,
                disbursed_by=request.tenant_user,
                payment_reference=request.data.get("payment_reference", "") if not enqueue else "",
                bank_connection_id=request.data.get("bank_connection") if via_bank else None,
                bank_destination=request.data.get("destination") if via_bank else None,
                via_kopokopo=via_kopokopo,
                kopokopo_destination=request.data.get("destination") if via_kopokopo else None,
                allow_unpaid_fee=allow_unpaid_fee,
                payment_method=payment_method if not enqueue else "",
                payment_account=payment_account if not enqueue else "",
            )
        except ValidationError as e:
            if otp is not None:
                otp.restore()   # fix the problem and confirm again with the same code
            return _validation_response(e)

        # Audit
        try:
            from tenantaudit.utils import log_loan_action
            log_loan_action(
                user=request.user,
                action="disburse",
                loan=disbursed_loan,
                request=request,
                metadata={
                    "loan_ref": disbursed_loan.application_ref,
                    "method": disbursement_method,
                    "principal": str(disbursed_loan.principal_amount),
                    "performed_by_role": getattr(request.tenant_user, "role", "unknown"),
                    "otp_verified": bool(otp and otp.verified),
                },
            )
        except Exception as exc:
            logger.warning("Audit log failed for loan disburse %s: %s", pk, exc)

        serializer = DisburseLoanSerializer(disbursed_loan)
        return Response(serializer.data, status=status.HTTP_200_OK)
