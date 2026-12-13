"""
ussd/ussd_handlers/repay_loan.py

Loan repayment handler — supports full and custom (partial) repayment
via M-Pesa STK Push.

USSD Flow (text parts after the root option "2"):
    2            → show outstanding balance + repayment options
    2*1          → full repayment chosen  → ask USSD app PIN
    2*1*<pin>    → PIN verified           → queue STK push → END (member gets push)
    2*2          → custom amount chosen   → ask amount
    2*2*<amount> → amount entered         → ask USSD app PIN
    2*2*<amount>*<pin> → PIN verified     → queue STK push → END

PIN verified here is the USSD/app PIN stored in member.check_pin().
After this flow, the member's phone rings with an M-Pesa STK prompt
where they enter their M-Pesa PIN to authorise the actual payment.

Background tasks:
    initiate_stk_repayment_task  — sends STK push, creates MpesaSTKTransaction
    process_stk_repayment_task   — triggered by M-Pesa callback; posts ledger entry
"""

import logging
from decimal import Decimal, InvalidOperation

from django.db import connection
from django.http import HttpResponse

from loans.models.loan_application import LoanApplication
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("ussd.repay_loan")


# ── Helpers ────────────────────────────────────────────────────────────────────

def _get_active_loan(member) -> LoanApplication | None:
    """
    Return member's single active, unpaid loan or None.
    Must be called inside the correct schema_context.
    """
    return (
        LoanApplication.objects
        .filter(
            applicant=member,
            # Only a loan that was paid out takes repayments — not an approved one waiting
            # for its payout (e.g. a top-up, while the loan it replaces is still running).
            loan_status__in=[LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE],
            payment_complete=False,
        )
        .order_by("-application_date")
        .first()
    )


def _end(msg: str) -> HttpResponse:
    return HttpResponse(f"END {msg}", content_type="text/plain")


def _con(msg: str) -> HttpResponse:
    return HttpResponse(f"CON {msg}", content_type="text/plain")


# ── Main handler ───────────────────────────────────────────────────────────────

def repay_loan_handler(request, session_id, phone_number, text, member) -> HttpResponse:
    """
    Stateless multi-step loan repayment via STK Push.

    Args:
        member: Member instance already resolved inside the caller's schema_context.
                Must expose .check_pin(), .is_pin_locked(), .id, .phone_number.
    """
    parts        = text.split("*")
    active_loan  = _get_active_loan(member)

    if not active_loan:
        return _end("You have no active loan to repay.")

    outstanding = active_loan.outstanding_balance

    # ==========================================================================
    # STEP 1 — "2"  →  show menu
    # ==========================================================================
    if len(parts) == 1:
        return _con(
            f"Outstanding Balance: {_cur()} {outstanding:,.2f}\n"
            "Select repayment option:\n"
            "1. Full repayment\n"
            "2. Partial repayment"
        )

    choice = parts[1]

    if choice not in ("1", "2"):
        return _end("Invalid option. Please select 1 (full) or 2 (partial).")

    # ==========================================================================
    # STEP 2a — "2*1"  →  full repayment chosen → ask app PIN
    # ==========================================================================
    if choice == "1" and len(parts) == 2:
        return _con(
            f"Full repayment: {_cur()} {outstanding:,.2f}\n"
            "Enter your 4-digit PIN to confirm:"
        )

    # ==========================================================================
    # STEP 2b — "2*2"  →  partial repayment chosen → ask amount
    # ==========================================================================
    if choice == "2" and len(parts) == 2:
        return _con(
            f"Outstanding Balance: {_cur()} {outstanding:,.2f}\n"
            f"Enter repayment amount ({_cur()}):"
        )

    # ==========================================================================
    # STEP 3 — "2*2*<amount>"  →  amount entered → ask app PIN
    # ==========================================================================
    if choice == "2" and len(parts) == 3:
        try:
            repay_amount = Decimal(parts[2].strip())
        except (ValueError, InvalidOperation):
            return _end("Invalid amount. Please enter numbers only (e.g. 5000).")

        if repay_amount <= 0:
            return _end("Amount must be greater than zero.")
        if repay_amount > outstanding:
            return _end(
                f"Amount {_cur()} {repay_amount:,.2f} exceeds your outstanding "
                f"balance of {_cur()} {outstanding:,.2f}. Please enter a lower amount."
            )

        return _con(
            f"Repayment of {_cur()} {repay_amount:,.2f}\n"
            "Enter your 4-digit PIN to confirm:"
        )

    # ==========================================================================
    # STEP 3 (full)   — "2*1*<pin>"
    # STEP 4 (partial) — "2*2*<amount>*<pin>"
    # → Verify PIN → queue STK push → END
    # ==========================================================================
    is_full    = (choice == "1" and len(parts) == 3)
    is_partial = (choice == "2" and len(parts) == 4)

    if not (is_full or is_partial):
        return _end("Invalid option. Please start again.")

    # ── Parse amount + PIN ─────────────────────────────────────────────────
    if is_full:
        repay_amount = outstanding
        pin          = parts[2].strip()
    else:
        try:
            repay_amount = Decimal(parts[2].strip())
        except (ValueError, InvalidOperation):
            return _end("Invalid loan details. Please start again.")
        pin = parts[3].strip()

    # ── Validate PIN format before touching the lock counter ──────────────
    if not pin.isdigit() or len(pin) != 4:
        return _end("PIN must be exactly 4 digits.")

    # ── Re-validate amount ─────────────────────────────────────────────────
    if repay_amount <= 0:
        return _end("Amount must be greater than zero.")

    if repay_amount > outstanding:
        return _end(
            f"Amount {_cur()} {repay_amount:,.2f} exceeds your outstanding "
            f"balance of {_cur()} {outstanding:,.2f}."
        )

    # ── PIN lock check ─────────────────────────────────────────────────────
    if callable(getattr(member, "is_pin_locked", None)) and member.is_pin_locked():
        return _end("Too many failed attempts. Your PIN is locked for 30 minutes.")

    # ── Verify PIN ─────────────────────────────────────────────────────────
    if not member.check_pin(pin):
        if callable(getattr(member, "is_pin_locked", None)) and member.is_pin_locked():
            return _end("Too many failed attempts. Your PIN is locked for 30 minutes.")
        return _end("Incorrect PIN. Please try again.")

    # ── Race-condition re-check (loan may have been repaid between steps) ──
    fresh_loan = _get_active_loan(member)
    if not fresh_loan:
        return _end("Your loan has already been fully repaid.")

    if repay_amount > fresh_loan.outstanding_balance:
        return _end(
            f"Your outstanding balance has changed to "
            f"{_cur()} {fresh_loan.outstanding_balance:,.2f}. Please start again."
        )

    # ── Resolve phone number for STK push ──────────────────────────────────
    # Prefer the phone from the USSD session (already in use); fall back to
    # member.phone_number if the session phone and member phone are the same.
    stk_phone = phone_number or getattr(member, "phone_number", phone_number)

    # ── Queue STK initiation task ──────────────────────────────────────────
    repayment_type = "full" if is_full else "partial"
    try:
        from ussd.tasks.initiate_stk_repayment import initiate_stk_repayment_task

        initiate_stk_repayment_task.apply_async(
            kwargs={
                "member_id":      member.id,
                "loan_id":        fresh_loan.id,
                "amount":         str(repay_amount),
                "phone_number":   stk_phone,
                "repayment_type": repayment_type,
                "schema_name":    connection.schema_name,
            },
            countdown=2,    # let USSD session END response reach the handset first
        )
        logger.info(
            "[RepayLoan] STK push task queued | member=%s | loan=%s | "
            "amount=KES %s | type=%s | schema=%s",
            member.id, fresh_loan.id, repay_amount,
            repayment_type, connection.schema_name,
        )
    except Exception:
        logger.exception(
            "[RepayLoan] Failed to enqueue STK task for member=%s", member.id
        )
        return _end("Payment could not be initiated. Please try again later.")

    # ── End USSD session — member's phone will ring with M-Pesa prompt ────
    label = "Full repayment" if is_full else "Repayment"
    return _end(
        f"{label} of {_cur()} {repay_amount:,.2f} initiated.\n"
        "Please check your phone for an M-Pesa prompt and enter your "
        "M-Pesa PIN to complete payment."
    )