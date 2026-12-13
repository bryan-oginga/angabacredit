import logging
from django.db import connection
from django.http import HttpResponse

logger = logging.getLogger("ussd.set_pin")
PIN_LENGTH = 4


def set_pin_handler(request, session_id, phone_number, text, member) -> HttpResponse:
    """
    PIN setup flow — works for both:
      - Admin-created members (text="" on first dial)
      - Self-registered members directed here from main menu

    We normalize text so the step counting is always relative
    to the PIN setup flow itself, regardless of how the user arrived.

    Normalized steps:
      entry     → "CON Welcome. Set your 4-digit PIN:"
      text has 1 part after entry  → PIN entered
      text has 2 parts after entry → PIN confirmed → save
    """
    parts = text.split("*")

    # Strip any leading menu navigation to get just the PIN parts.
    # Admin-created: text="" → parts=[""]      → pin_parts=[]
    # From menu "1": text="1" → parts=["1"]    → pin_parts=[]  (same)
    # After entering PIN:      parts=["","1234"] or ["1","1234"] → pin_parts=["1234"]
    # After confirming:        pin_parts=["1234","1234"]

    # Find where PIN input starts — after any non-digit menu navigation
    pin_parts = []
    for part in parts:
        # Once we see a digit-only segment of length <= 4 we're in PIN territory
        if part.isdigit() and len(part) <= PIN_LENGTH:
            pin_parts.append(part)
        elif pin_parts:
            # Already collecting PIN parts — keep going
            pin_parts.append(part)

    try:
        # ── Entry: no PIN entered yet ──────────────────────────────────
        if len(pin_parts) == 0:
            member_name = member.first_name or "there"
            return HttpResponse(
                f"CON Welcome {member_name}.\n"
                "Your account is ready. Please set a 4-digit PIN to continue:",
                content_type="text/plain"
            )

        # ── Step 1: PIN entered, ask for confirmation ──────────────────
        if len(pin_parts) == 1:
            pin = pin_parts[0]
            if not pin.isdigit() or len(pin) != PIN_LENGTH:
                return HttpResponse(
                    "CON Invalid PIN. Must be exactly 4 digits.\nEnter PIN:",
                    content_type="text/plain"
                )
            return HttpResponse(
                "CON Confirm your PIN:",
                content_type="text/plain"
            )

        # ── Step 2: Confirmation — save PIN ───────────────────────────
        if len(pin_parts) >= 2:
            pin         = pin_parts[0]
            confirm_pin = pin_parts[1]

            if not pin.isdigit() or len(pin) != PIN_LENGTH:
                return HttpResponse(
                    "END Invalid PIN format. Please dial again.",
                    content_type="text/plain"
                )

            if pin != confirm_pin:
                return HttpResponse(
                    "END PINs do not match. Please dial again to retry.",
                    content_type="text/plain"
                )

            # Persist — delegate to TenantUser.set_pin() so USSD-set PINs use
            # the exact same hashing routine that check_pin() verifies against
            # (a previous inline reimplementation here hashed with a
            # different salt encoding than check_pin() expected, so PINs set
            # via USSD could never actually verify).
            tenant_user = member.tenant_user
            is_change   = tenant_user.has_pin
            tenant_user.set_pin(pin)

            logger.info(f"[USSD][SET_PIN] PIN set for member={member.id}")

            from ussd.tasks.send_pin_changed_alert import send_pin_changed_alert_task
            send_pin_changed_alert_task.apply_async(
                kwargs={
                    "member_id":   member.id,
                    "schema_name": connection.schema_name,
                    "is_change":   is_change,
                },
                countdown=2,
            )

            return HttpResponse(
                "END PIN set successfully! "
                "Dial again to access your account.",
                content_type="text/plain"
            )

    except Exception:
        logger.exception(f"[USSD][SET_PIN] Error for phone={phone_number}")
        return HttpResponse(
            "END System error. Please try again later.",
            content_type="text/plain"
        )

## Complete Flow Summary After Fix

# Admin-created member dials USSD:
#   text=""   → has_pin=False → set_pin_handler → "Welcome Jane. Set a 4-digit PIN:"
#   text="1234"               → set_pin_handler → "Confirm your PIN:"
#   text="1234*1234"          → PIN saved       → "END PIN set successfully! Dial again."

#   [Member dials again]
#   text=""   → has_pin=True, is_activated=False → "END Pending activation..."
#              (OR if already activated)          → Main menu ✅

# Self-registered member (already had PIN from USSD registration):
#   text=""   → has_pin=True → straight to activation check → main menu ✅