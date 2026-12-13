"""
ussd/ussd_handlers/apply_loan.py

Loan application handler — multi-tenant, schema-context-safe.

Key fixes vs the original:
  1. Member is passed in from the dispatcher (already inside schema_context).
     No second schema_context() call — that caused the original bug where
     connection.schema_name was set INSIDE a nested context, potentially
     reading stale connection state.
  2. resolve_tenant_by_phone() removed from this file — tenant resolution
     is the dispatcher's responsibility.
  3. Redundant hasattr(applicant, "check_pin") / else branch fixed.
  4. Return type bug fixed: bare string `return "END ..."` → HttpResponse.
  5. PIN lock check de-duplicated.
"""

import logging
from decimal import Decimal, InvalidOperation
from django.core.cache import cache
from django.http import HttpResponse
from django.db import connection

from loans.models.loan_product import LoanProduct
from ussd.utils.application_utils import check_pending_application, check_active_loan
from ussd.tasks.record_loan_application import record_loanapplication_task
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("ussd.apply_loan")


def apply_loan_handler(request, session_id, phone_number, text, member) -> HttpResponse:
    """
    Stateless multi-step loan application.

    Steps (text parts after "1"):
        1*         → show loan product list
        1*1        → user picked product → ask amount
        1*1*5000   → user entered amount → ask PIN
        1*1*5000*1234 → verify PIN → queue task → END

    Args:
        member: Member instance, already resolved in the caller's schema_context.
                Must have .check_pin(), .loan_limit, .id attributes.
    """
    parts = text.split("*")

    # ── Pre-flight checks (fast — already in correct schema) ──────────
    if check_pending_application(member):
        return HttpResponse(
            "END You have a pending loan application. Please wait for it to be processed.",
            content_type="text/plain"
        )

    if check_active_loan(member):
        return HttpResponse(
            "END You have an active loan. Please repay it before applying for a new one.",
            content_type="text/plain"
        )

    # ── Load active loan products (tenant-scoped via schema_context) ──
    loan_products = list(LoanProduct.objects.filter(is_active=True))
    if not loan_products:
        return HttpResponse(
            "END No loan products are available at the moment. Please check back later.",
            content_type="text/plain"
        )

    # ================================================================
    # STEP 1 — text = "1"  →  parts = ["1"]  →  show product list
    # ================================================================
    if len(parts) == 1:
        options = "\n".join(
            f"{idx + 1}. {lp.name}" for idx, lp in enumerate(loan_products)
        )
        return HttpResponse(
            f"CON Select Loan Type:\n{options}",
            content_type="text/plain"
        )

    # ================================================================
    # STEP 2 — text = "1*<choice>"  →  parts = ["1", "<choice>"]
    # ================================================================
    if len(parts) == 2:
        try:
            selected_index = int(parts[1]) - 1
            _ = loan_products[selected_index]   # validate choice exists
        except (ValueError, IndexError):
            return HttpResponse(
                "END Invalid loan type selected. Please try again.",
                content_type="text/plain"
            )
        return HttpResponse(f"CON Enter Loan Amount ({_cur()}):", content_type="text/plain")

    # ================================================================
    # STEP 3 — text = "1*<choice>*<amount>"
    # ================================================================
    if len(parts) == 3:
        try:
            loan_product = loan_products[int(parts[1]) - 1]
        except (ValueError, IndexError):
            return HttpResponse(
                "END Invalid loan type. Please start again.",
                content_type="text/plain"
            )

        try:
            requested_amount = Decimal(parts[2].strip())
        except (ValueError, InvalidOperation):
            return HttpResponse(
                "END Invalid amount. Please enter numbers only (e.g. 5000).",
                content_type="text/plain"
            )

        if requested_amount <= 0:
            return HttpResponse(
                "END Amount must be greater than zero.",
                content_type="text/plain"
            )

        # ── Product limits ─────────────────────────────────────────────
        min_amount = getattr(loan_product, "min_amount", None)
        max_amount = getattr(loan_product, "max_amount", None)

        if min_amount and requested_amount < min_amount:
            return HttpResponse(
                f"END Amount is below the minimum of {_cur()} {min_amount:,.2f}.",
                content_type="text/plain"
            )
        if max_amount and requested_amount > max_amount:
            return HttpResponse(
                f"END Amount exceeds the maximum of {_cur()} {max_amount:,.2f}.",
                content_type="text/plain"
            )

        # ── Member limit ───────────────────────────────────────────────
        member_limit = getattr(member, "loan_limit", None)

        if member_limit is not None and requested_amount > member_limit:
            return HttpResponse(
                f"END Amount of {_cur()} {requested_amount:,.2f} exceeds your loan limit of {_cur()} {member_limit:,.2f}. "
                f"Please enter an amount of {_cur()} {member_limit:,.2f} or less.",
                content_type="text/plain"
            )

        return HttpResponse("CON Enter PIN:", content_type="text/plain")

    # ================================================================
    # STEP 4 — text = "1*<choice>*<amount>*<pin>"
    # ================================================================
    if len(parts) == 4:
        try:
            loan_product     = loan_products[int(parts[1]) - 1]
            requested_amount = Decimal(parts[2].strip())
        except (ValueError, IndexError, InvalidOperation):
            return HttpResponse(
                "END Invalid loan details. Please start again.",
                content_type="text/plain"
            )

        pin = parts[3].strip()
        if not pin.isdigit() or len(pin) != 4:
            return HttpResponse(
                "END PIN must be exactly 4 digits.",
                content_type="text/plain"
            )

        # ── Re-validate amount BEFORE touching the PIN ─────────────────
        # Catches replay/tampered requests without burning a PIN attempt.
        member_limit = getattr(member, "loan_limit", None)
        if member_limit is not None and requested_amount > member_limit:
            return HttpResponse(
                f"END Amount of {_cur()} {requested_amount:,.2f} exceeds your loan limit "
                f"of {_cur()} {member_limit:,.2f}.",
                content_type="text/plain"
            )

        # ── PIN locked check (before attempting verification) ──────────
        if callable(getattr(member, "is_pin_locked", None)) and member.is_pin_locked():
            return HttpResponse(
                "END Too many failed attempts. Your PIN is locked for 30 minutes.",
                content_type="text/plain"
            )

        # ── Verify PIN ─────────────────────────────────────────────────
        pin_ok = member.check_pin(pin)

        if not pin_ok:
            if callable(getattr(member, "is_pin_locked", None)) and member.is_pin_locked():
                return HttpResponse(
                    "END Too many failed attempts. Your PIN is locked for 30 minutes.",
                    content_type="text/plain"
                )
            return HttpResponse("END Incorrect PIN. Please try again.", content_type="text/plain")

        # ── Final race-condition safety re-check ───────────────────────
        if check_pending_application(member) or check_active_loan(member):
            return HttpResponse(
                "END You already have a pending or active loan.",
                content_type="text/plain"
            )

        # ── Idempotency guard against duplicate submits ─────────────────
        # record_loanapplication_task only creates the LoanApplication row
        # after a 3s countdown, so a resent/duplicate USSD request (common
        # on gateway timeouts/retries) arriving inside that window would
        # sail past the DB check above and queue a second application.
        # cache.add() is atomic add-if-absent; on a cache outage we fail
        # open rather than block a real applicant.
        lock_key = f"ussd:apply_loan:lock:{member.id}"
        try:
            lock_acquired = cache.add(lock_key, "1", timeout=15)
        except Exception:
            logger.exception(f"[ApplyLoan] Cache lock check failed for member={member.id} — proceeding")
            lock_acquired = True
        if not lock_acquired:
            return HttpResponse(
                "END Your loan application is already being processed. Please wait.",
                content_type="text/plain"
            )

        # ── Queue the task (IDs only — never pass model instances to Celery) ──
        try:
            record_loanapplication_task.apply_async(
                kwargs={
                    "applicant_id":      member.id,
                    "loan_product_id":   loan_product.id,
                    "principal_amount":  str(requested_amount),
                    "schema_name":       connection.schema_name,
                },
                countdown=3,
            )
            logger.info(
                f"[ApplyLoan] Queued application — member={member.id} "
                f"product={loan_product.id} amount={requested_amount} "
                f"schema={connection.schema_name}"
            )
        except Exception:
            logger.exception(
                f"[ApplyLoan] Failed to enqueue task for member={member.id}"
            )
            try:
                cache.delete(lock_key)
            except Exception:
                pass
            return HttpResponse(
                "END Loan application could not be submitted. Please try again later.",
                content_type="text/plain"
            )

        return HttpResponse(
            f"END Your {loan_product.name} application of {_cur()} {requested_amount:,.2f} "
            "has been submitted. We will notify you shortly.",
            content_type="text/plain"
        )

    return HttpResponse("END Invalid option. Please start again.", content_type="text/plain")