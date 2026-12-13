# loans/services/stk_prompt.py
"""
Send an M-Pesa STK prompt toward a loan. Shared by the staff loan page/app
(loans.api.views.staff_stk_push) and the partner API (a lender's website), so
both validate the same way and leave the same audit trail. Nothing is posted
until M-Pesa confirms (STK callback → process_stk_repayment_task).
"""
import logging
from decimal import Decimal, InvalidOperation

from django.db import connection

from loans.models.loan_audit_log import LoanAuditLog
from loans.services.manual_repayment_service import REPAYABLE_STATUSES
from members.utils.normalize_phone import is_valid_phone, normalize_phone

logger = logging.getLogger("loans.stk_prompt")


class StkPromptError(Exception):
    def __init__(self, detail, status_code=400, payload=None):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.payload = payload or {}


def phone_hint(phone):
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    return f"0{digits[-9]}•• ••• {digits[-3:]}" if len(digits) >= 9 else ""


def send_stk_prompt(loan, *, amount, phone="", performed_by=""):
    """Validate and send. Returns the MpesaSTKTransaction; raises StkPromptError."""
    if loan.payment_complete or loan.loan_status not in REPAYABLE_STATUSES:
        raise StkPromptError("This loan isn't open for repayment.")

    try:
        amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise StkPromptError("Enter a valid amount.")
    if amount < Decimal("1.00"):
        raise StkPromptError("Amount must be at least 1.")
    if amount != amount.to_integral_value():
        raise StkPromptError("M-Pesa prompts take whole amounts only (no cents).")

    outstanding = loan.outstanding_balance or Decimal("0")
    if amount > outstanding:
        raise StkPromptError(f"Amount is more than the outstanding balance of {outstanding:,.2f}.")

    member = loan.applicant
    registered = member.phone_number or ""
    typed = str(phone or "").strip()
    if typed:
        if not is_valid_phone(typed):
            raise StkPromptError("Enter a valid phone number.")
        phone = normalize_phone(typed)
    else:
        if not registered or not is_valid_phone(registered):
            raise StkPromptError("This client has no valid phone number on file. "
                                 "Enter the number to send the prompt to.")
        phone = normalize_phone(registered)
    other_number = bool(typed) and (not registered or normalize_phone(registered) != phone)

    from integrations.services.mpesa_stk_service import MpesaSTKService
    from integrations.services.stk_status import status_payload
    try:
        stk_tx = MpesaSTKService.initiate_stk_push(
            member_id=member.pk,
            loan_id=loan.pk,
            amount=amount,
            phone_number=phone,
            repayment_type="full" if amount == outstanding else "partial",
            schema_name=connection.schema_name,
        )
    except ValueError:
        raise StkPromptError("M-Pesa isn't set up yet. Add your paybill under Integrations → M-Pesa.")
    except Exception:
        logger.exception("[STK] initiation failed — loan=%s", loan.pk)
        raise StkPromptError("We couldn't reach M-Pesa right now. Try again shortly.", status_code=502)

    if stk_tx.status == stk_tx.TransactionStatus.FAILED:
        raise StkPromptError("M-Pesa didn't accept the request. Check the number and try again.",
                             payload=status_payload(stk_tx))

    LoanAuditLog.record(
        loan=loan,
        event_type=LoanAuditLog.EventType.STK_PUSH_SENT,
        description=(
            f"M-Pesa payment prompt of {amount:,.2f} sent to {phone_hint(phone)}"
            + (" (not the client's registered number)" if other_number else "")
            + f" by {performed_by}."
        ),
        amount=amount,
        performed_by=performed_by,
        metadata={"stk_transaction_id": str(stk_tx.pk), "phone": phone, "other_number": other_number},
    )
    from tenantaudit.activity import log_event
    log_event("loan", "stk_push", f"Sent M-Pesa prompt of {amount:,.2f} for loan {loan.application_ref}",
              object_type="loan", object_id=str(loan.pk), object_label=loan.application_ref,
              member_id=member.pk, loan_id=loan.pk)
    stk_tx._phone = phone
    return stk_tx
