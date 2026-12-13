"""
ussd/ussd_handlers/mini_statement.py

Mini-statement handler for the multi-tenant USSD platform.

Design decisions:
  - ALL heavy work (PDF generation, email, SMS) is offloaded to Celery tasks
    so the USSD session returns within Africa's Talking's 30-second timeout.
  - Member is resolved from the ALREADY-ACTIVE schema_context set by the
    dispatcher in ussd/views.py — no second schema_context call needed here.
  - QR codes removed: USSD users cannot scan QR codes; irrelevant for this channel.
  - NotificationDispatcher is used for all outbound comms (email + SMS),
    consistent with the rest of the platform.
"""

import logging
from django.http import HttpResponse
from members.models.member import Member
from ussd import constants

logger = logging.getLogger("ussd.mini_statement")

# ── Prompt copy ────────────────────────────────────────────────────────────────
STATEMENT_PERIOD_PROMPT = (
    "CON Select statement period:\n"
    "1. Last 1 month\n"
    "2. Last 3 months\n"
    "3. Last 6 months\n"
    "4. Last 12 months"
)

PERIOD_MAP = {
    "1": 1,
    "2": 3,
    "3": 6,
    "4": 12,
}


class MiniStatementHandler:
    """
    USSD flow:
        text = "4"          → show period selection menu
        text = "4*1"        → user picked 1 month → queue task → END
    """

    def __init__(self, request, session_id, phone_number, text, member: Member):
        self.request     = request
        self.session_id  = session_id
        self.phone_number = phone_number
        self.text        = text
        self.member      = member   # already resolved & active; passed from dispatcher

    # ──────────────────────────────────────────────────────────────────────────
    def handle(self) -> HttpResponse:
        text_parts = self.text.split("*")

        # text = "4"  →  show period menu
        # text_parts  = ["4"]  →  len == 1 inside the handler context
        # BUT: dispatcher already stripped the leading menu choice, so
        # check how many sub-parts we have after "4"
        # Convention used in views.py: full text is passed, so parts[0] == "4"
        sub_parts = text_parts[1:]  # everything after the "4"

        if not sub_parts or sub_parts == [""]:
            return HttpResponse(STATEMENT_PERIOD_PROMPT, content_type="text/plain")

        period_key = sub_parts[0].strip()
        months = PERIOD_MAP.get(period_key)

        if not months:
            return HttpResponse(
                "END Invalid option. Please try again.",
                content_type="text/plain"
            )

        return self._queue_and_respond(months)

    # ──────────────────────────────────────────────────────────────────────────
    def _queue_and_respond(self, months: int) -> HttpResponse:
        """
        Offload ALL heavy work to Celery.
        Return immediately so the USSD session is never blocked.
        """
        from django.db import connection
        from ussd.tasks.generate_mini_statement import generate_mini_statement_task

        try:
            generate_mini_statement_task.apply_async(
                kwargs={
                    "member_id":   self.member.id,
                    "months":      months,
                    "schema_name": connection.schema_name, 

                },
                countdown=2,   # slight delay to let the USSD END response land first
            )
            logger.info(
                f"[MiniStatement] Queued for member={self.member.id} "
                f"months={months} schema={connection.schema_name}"
            )
        except Exception:
            logger.exception(
                f"[MiniStatement] Failed to queue task for member={self.member.id}"
            )
            return HttpResponse(
                "END Could not process your request. Please try again later.",
                content_type="text/plain"
            )

        period_label = {1: "1 month", 3: "3 months", 6: "6 months", 12: "12 months"}
        return HttpResponse(
            f"END Your {period_label[months]} statement is being prepared. "
            "You will receive it via SMS and email shortly.",
            content_type="text/plain"
        )