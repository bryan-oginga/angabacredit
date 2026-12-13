"""
ussd/ussd_handlers/check_limit.py

Loan limit check handler.

Design decisions:
  - Member is passed in from the dispatcher — no redundant DB lookup.
  - Reads loan_limit directly from the Member model (already set by your
    credit-scoring / admin workflow).
  - No member.save() here — the limit is READ-ONLY from USSD. Updates to the
    limit belong in the admin or a background scoring task.
  - Fast, synchronous: no async needed — single DB field read.
"""

import logging
from django.http import HttpResponse
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("ussd.check_limit")


def check_limit_handler(request, session_id, phone_number, text, member) -> HttpResponse:
    """
    Immediate single-step response — no sub-menu needed.

    Args:
        member: Member instance, already resolved in the active schema_context.
    """
    try:
        # ── Guard: outstanding balance blocks new loans ────────────────
        account_balance = getattr(member, "account_balance", None) or 0

        if account_balance > 0:
            return HttpResponse(
                f"END You have an outstanding balance of {account_balance:,.2f}. "
                "Please clear it before checking your limit.",
                content_type="text/plain"
            )

        # ── Credit score gate (optional — remove if not on your Member model) ─
        credit_score = getattr(member, "credit_score", None)
        if credit_score is not None and credit_score < 50:
            return HttpResponse(
                "END Your credit score does not qualify you for a loan at this time. "
                "Please contact your admin.",
                content_type="text/plain"
            )

        # ── Return the limit ───────────────────────────────────────────
        loan_limit = getattr(member, "loan_limit", None)

        if not loan_limit or loan_limit <= 0:
            return HttpResponse(
                "END Your loan limit has not been set yet. "
                "Please contact your organization admin.",
                content_type="text/plain"
            )

        return HttpResponse(
            f"END Your current loan limit is {_cur()} {loan_limit:,.2f}. "
            "Dial again to apply for a loan.",
            content_type="text/plain"
        )

    except Exception:
        logger.exception(
            f"[CheckLimit] Unexpected error for phone={phone_number}"
        )
        return HttpResponse(
            "END Could not retrieve your limit. Please try again later.",
            content_type="text/plain"
        )