# loans/api/views/loan_review_reject.py
import logging
from django.shortcuts import get_object_or_404
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from tenant_accounts.permissions.loans import LoanRejectPermission

logger = logging.getLogger("loans.review_reject")


class RejectLoanAPIView(APIView):
    """
    PATCH /loan-applications/<pk>/reject/

    Rejects a Pending or Approved loan with a reason.
    Sends SMS + email to member with the reason.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, LoanRejectPermission, CanViewLoan]

    def patch(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        # branch/officer scoping — see ApproveLoanAPIView for rationale.
        self.check_object_permissions(request, loan)

        if loan.loan_status not in (
            LoanApplication.LoanStatus.PENDING,
            LoanApplication.LoanStatus.APPROVED,
        ):
            return Response(
                {"detail": f"Cannot reject a loan with status '{loan.loan_status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reason = (request.data.get("reason") or "").strip()
        if not reason:
            return Response(
                {"detail": "A rejection reason is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        performed_by = getattr(request.user, "email", None) or str(request.user)

        with transaction.atomic():
            loan.loan_status = LoanApplication.LoanStatus.REJECTED
            loan.save(update_fields=["loan_status"])

            LoanAuditLog.record(
                loan=loan,
                event_type=LoanAuditLog.EventType.REJECTED,
                description=f"Loan rejected. Reason: {reason}",
                performed_by=performed_by,
                metadata={"reason": reason},
            )

        logger.info("[REJECT] Loan %s rejected by %s | reason: %s", loan.application_ref, performed_by, reason)

        # Unified audit trail
        try:
            from tenantaudit.utils import log_loan_action
            log_loan_action(
                user=request.user, action="reject", loan=loan, request=request,
                metadata={"loan_ref": loan.application_ref, "reason": reason,
                          "performed_by_role": getattr(request.tenant_user, "role", "unknown")},
            )
        except Exception as exc:
            logger.warning("Audit log failed for loan reject %s: %s", loan.application_ref, exc)

        # Send SMS/email notification (outside atomic — failure must not roll back the rejection)
        try:
            _notify_member(loan, event="loan_rejected", reason=reason)
        except Exception:
            logger.exception("[REJECT] Notification failed for loan %s — rejection still saved.", loan.application_ref)

        loan.refresh_from_db()
        from loans.api.serializers.loan_list_serializer import LoanApplicationsListSerializer
        return Response(LoanApplicationsListSerializer(loan, context={"request": request}).data)


class FlagLoanForReviewAPIView(APIView):
    """
    PATCH /loan-applications/<pk>/flag-review/

    Flags a Pending or Approved loan for manual review (e.g. missing documents).
    Sends SMS + email to member with the review reason.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, LoanRejectPermission, CanViewLoan]

    def patch(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        # branch/officer scoping — see ApproveLoanAPIView for rationale.
        self.check_object_permissions(request, loan)

        if loan.loan_status not in (
            LoanApplication.LoanStatus.PENDING,
            LoanApplication.LoanStatus.APPROVED,
        ):
            return Response(
                {"detail": f"Cannot flag a loan with status '{loan.loan_status}' for review."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reason = (request.data.get("reason") or "").strip()
        if not reason:
            return Response(
                {"detail": "A review reason is required (e.g. 'Missing guarantor', 'Document not clear')."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        performed_by = getattr(request.user, "email", None) or str(request.user)

        with transaction.atomic():
            loan.needs_review = True
            loan.save(update_fields=["needs_review"])

            LoanAuditLog.record(
                loan=loan,
                event_type="flagged_for_review",
                description=f"Loan flagged for review. Reason: {reason}",
                performed_by=performed_by,
                metadata={"reason": reason},
            )

        logger.info("[REVIEW] Loan %s flagged for review by %s | reason: %s", loan.application_ref, performed_by, reason)

        try:
            _notify_member(loan, event="loan_flagged_for_review", reason=reason)
        except Exception:
            logger.exception("[REVIEW] Notification failed for loan %s.", loan.application_ref)

        loan.refresh_from_db()
        from loans.api.serializers.loan_list_serializer import LoanApplicationsListSerializer
        return Response(LoanApplicationsListSerializer(loan, context={"request": request}).data)


def _notify_member(loan, event: str, reason: str):
    """Send SMS + email to the loan's applicant with the given reason."""
    from notifications.services.dispatcher import NotificationDispatcher

    member = loan.applicant
    tenant_user = getattr(member, "tenant_user", None)
    if not tenant_user:
        return

    email = getattr(tenant_user, "email", None)
    phone = getattr(tenant_user, "phone_number", None)
    name  = getattr(tenant_user, "first_name", None) or "Client"

    if not email and not phone:
        return

    recipient = {"email": email, "phone_number": phone, "name": name}
    context   = {
        "member_name":    name,
        "loan_ref":       loan.application_ref,
        "reason":         reason,
        "principal":      str(loan.principal_amount),
    }

    NotificationDispatcher().trigger(event=event, recipient=recipient, context=context)
