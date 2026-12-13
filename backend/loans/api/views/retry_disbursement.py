from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from django.shortcuts import get_object_or_404
from django.db import connection

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from tenant_accounts.permissions.base import can
from finance.models.b2c_transactions import MpesaB2CTransaction


class RetryDisbursementAPIView(APIView):
    """
    PATCH /api/v1/loans/loan-applications/{pk}/retry-disbursement/

    Re-queues a DISBURSEMENT_FAILED loan to the critical Celery queue.

    Idempotency: returns 409 if a PROCESSING B2C transaction already exists
    for this loan, preventing double disbursement.
    """

    permission_classes = [permissions.IsAuthenticated, can("loans", "disburse")]

    def patch(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        from lendpoint.common.scoping import loan_in_scope
        if not loan_in_scope(request, self, loan):
            from rest_framework.exceptions import NotFound
            raise NotFound("Loan not found.")

        # ── 1. Must be in DISBURSEMENT_FAILED state ─────────────────────
        if loan.loan_status != LoanApplication.LoanStatus.DISBURSEMENT_FAILED:
            return Response(
                {"detail": f"Cannot retry — loan is in status '{loan.loan_status}'. Only Disbursement_Failed loans can be retried."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── 2. Idempotency guard — no active PROCESSING transaction ─────
        processing_txn = loan.mpesa_b2c_transactions.filter(
            status__in=[MpesaB2CTransaction.TransactionStatus.INITIATED,
                        MpesaB2CTransaction.TransactionStatus.PROCESSING],
        ).first()
        if processing_txn:
            return Response(
                {"detail": "A disbursement is already being processed for this loan. Please wait for it to complete."},
                status=status.HTTP_409_CONFLICT,
            )

        # A loan whose last attempt went through a bank integration is retried
        # there, to the same destination (banking.services.payouts.retry).
        last_payout = loan.bank_payouts.order_by("-created_at").first()
        last_b2c = loan.mpesa_b2c_transactions.order_by("-created_at").first()
        via_bank = bool(last_payout and (last_b2c is None or last_payout.created_at > last_b2c.created_at))
        via_k2 = not via_bank and last_b2c is not None and last_b2c.provider == "kopokopo"

        # A retry sends real money again: same confirmation code step as
        # the first send (loans.services.disbursement_otp).
        from loans.api.views.loan_disbursement import _money
        from loans.services.disbursement_otp import gate
        phone = loan.applicant.phone_number or ""
        if via_bank:
            to = (f"{last_payout.destination_name} ({last_payout.destination_phone or last_payout.destination_account})")
        elif loan.payee_type == "third_party":
            to = loan.payee_label() or "the payee"
        else:
            to = f"{loan.applicant.full_name or 'the borrower'} ({phone})"
        details = {"route": "bank" if via_bank else "kopokopo" if via_k2 else "mpesa",
                   "last_payout": getattr(last_payout, "pk", None) if via_bank else None,
                   "last_b2c": getattr(last_b2c, "pk", None), "borrower_phone": phone,
                   "payee": loan.payee_label() if loan.payee_type == "third_party" else ""}
        otp = gate(request, loan, "retry", details, summary=f"{_money(loan.disbursement_amount)} to {to}")
        if otp.response is not None:
            return otp.response

        if via_bank:
            response = self._retry_bank(request, loan)
            if response.status_code >= 400:
                otp.restore()
            return response
        if via_k2:
            response = self._retry_kopokopo(request, loan)
            if response.status_code >= 400:
                otp.restore()
            return response

        # Service-level check: refuses unless the code above was confirmed.
        from django.core.exceptions import ValidationError
        from loans.services import disbursement_otp
        try:
            disbursement_otp.consume_authorization(loan)
        except ValidationError as e:
            return Response({"detail": e.messages[0]}, status=status.HTTP_403_FORBIDDEN)
        disbursement_otp.issue_ticket(loan)

        # ── 3. Reset loan state ─────────────────────────────────────────
        loan.loan_status = LoanApplication.LoanStatus.DISBURSING
        loan.disbursement_error_message = None
        loan.disbursement_failure_code = ""
        loan.disbursement_failed_at = None
        loan.disbursement_reference = None
        loan.save(update_fields=[
            "loan_status",
            "disbursement_error_message",
            "disbursement_failure_code",
            "disbursement_failed_at",
            "disbursement_reference",
        ])

        # ── 4. Audit log ────────────────────────────────────────────────
        performed_by = None
        try:
            performed_by = request.user.tenant_profile.full_name
        except Exception:
            pass

        LoanAuditLog.record(
            loan=loan,
            event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description="Disbursement retry queued by staff.",
            performed_by=performed_by,
            metadata={"retried_by_user_id": request.user.id, "otp_verified": otp.verified},
        )

        # ── 5. Enqueue to CRITICAL queue ────────────────────────────────
        from loans.tasks.disburse_loan import loan_disbursement_task
        tenant_schema = connection.schema_name
        task = loan_disbursement_task.apply_async(
            args=[loan.id, tenant_schema],
            queue="critical",
        )

        return Response(
            {
                "detail": "Disbursement retry queued successfully.",
                "task_id": task.id,
                "loan_status": loan.loan_status,
            },
            status=status.HTTP_200_OK,
        )

    def _retry_kopokopo(self, request, loan):
        """Send it again through Kopo Kopo, to the same phone / paybill / till, as a new payout."""
        from django.db import transaction
        from integrations.models.kopokopo_config import TenantKopoKopoConfig
        from integrations.services.kopokopo_payments import retry_payout

        k2 = TenantKopoKopoConfig.active()
        if k2 is None or not k2.payouts_enabled:
            return Response({"detail": "Kopo Kopo payouts aren't switched on under Integrations → Kopo Kopo."},
                            status=status.HTTP_409_CONFLICT)
        from django.core.exceptions import ValidationError
        try:
            with transaction.atomic():
                return self._retry_kopokopo_locked(request, loan, retry_payout)
        except ValidationError as e:
            return Response({"detail": e.messages[0]}, status=status.HTTP_409_CONFLICT)

    def _retry_kopokopo_locked(self, request, loan, retry_payout):
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status != LoanApplication.LoanStatus.DISBURSEMENT_FAILED:
            return Response({"detail": "This loan is no longer waiting for a retry."},
                            status=status.HTTP_409_CONFLICT)
        txn = retry_payout(loan)
        loan.loan_status = LoanApplication.LoanStatus.DISBURSING
        loan.disbursement_error_message = None
        loan.disbursement_failure_code = ""
        loan.disbursement_failed_at = None
        loan.disbursement_reference = txn.originator_conversation_id[:50]
        loan.save(update_fields=["loan_status", "disbursement_error_message", "disbursement_failure_code",
                                 "disbursement_failed_at", "disbursement_reference"])
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=f"Disbursement retry queued by staff via Kopo Kopo (to {txn.destination_label}).",
            metadata={"retried_by_user_id": request.user.id, "lendpoint_id": txn.originator_conversation_id},
        )
        return Response({"detail": "Disbursement retry queued successfully.", "loan_status": loan.loan_status},
                        status=status.HTTP_200_OK)

    def _retry_bank(self, request, loan):
        from django.core.exceptions import ValidationError
        from django.db import transaction
        from banking.services.payouts import retry

        try:
            with transaction.atomic():
                loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
                if loan.loan_status != LoanApplication.LoanStatus.DISBURSEMENT_FAILED:
                    return Response({"detail": "This loan is no longer waiting for a retry."},
                                    status=status.HTTP_409_CONFLICT)
                payout = retry(loan, requested_by=getattr(request, "tenant_user", None))
                loan.loan_status = LoanApplication.LoanStatus.DISBURSING
                loan.disbursement_error_message = None
                loan.disbursement_failure_code = ""
                loan.disbursement_failed_at = None
                loan.disbursement_reference = payout.reference
                loan.save(update_fields=["loan_status", "disbursement_error_message", "disbursement_failure_code",
                                         "disbursement_failed_at", "disbursement_reference"])
                LoanAuditLog.record(
                    loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                    description=f"Disbursement retry queued by staff via {payout.connection.display_name} "
                                f"(reference {payout.reference}).",
                    metadata={"retried_by_user_id": request.user.id, "payout_reference": payout.reference},
                )
        except ValidationError as e:
            return Response({"detail": e.messages[0]}, status=status.HTTP_409_CONFLICT)
        return Response({"detail": "Disbursement retry queued successfully.", "loan_status": loan.loan_status},
                        status=status.HTTP_200_OK)
