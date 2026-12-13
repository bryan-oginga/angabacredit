from django.http import HttpResponse
from django.conf import settings
from ussd.tasks.process_member_registration import member_registration_task
from clients.models import Client
import logging



logger = logging.getLogger('ussd')
platform_name = settings.PLATFORM_NAME

# ussd/ussd_handlers/registration.py

def handle_registration(request, session_id, phone_number, text, client=None):
    """
    client: pass the resolved Client object when coming from the slug-based view.
            Falls back to listing all clients for the legacy global endpoint.
    """
    from ussd.utils.registration_utils import normalize_phone
    from clients.models import Client as ClientModel

    parts = text.split("*")
    phone_number = normalize_phone(phone_number)

    if "Invalid" in phone_number:
        return HttpResponse(f"END {phone_number}", content_type="text/plain")

    # ── Single-tenant mode (slug-based) ───────────────────────────────
    # When coming via /api/integrations/ussd/session/{slug}/
    # the tenant is already known — skip the org selection step entirely.
    if client is not None:
        return _single_tenant_registration(
            request, session_id, phone_number, text, parts, client
        )

 

def _single_tenant_registration(request, session_id, phone_number, text, parts, client):
    """
    Registration when tenant is already known from slug.
    Shorter flow — no org selection step.
    
    Flow:  → First Name → Middle Name → Last Name → Email → PIN → Confirm PIN
    """
    from django_tenants.utils import schema_context
    from members.services.member_approval import self_registration_enabled
    with schema_context(client.schema_name):
        registration_open = self_registration_enabled()
    from ussd.utils.org_name import member_facing_name
    org_name = member_facing_name(client)
    if not registration_open:
        return HttpResponse(
            f"END {org_name} is not accepting self-registration right now. "
            "Please contact the administrator.",
            content_type="text/plain",
        )

    if parts == [""]:
        return HttpResponse(
            f"CON Welcome to {org_name}\n1. Register",
            content_type="text/plain"
        )

    if parts[0] != "1":
        return HttpResponse("END Invalid input.", content_type="text/plain")

    step = len(parts)  # parts[0]="1" so step 1 = just "1" entered

    if step == 1:
        return HttpResponse("CON Enter your First Name:", content_type="text/plain")
    if step == 2:
        return HttpResponse("CON Enter your Middle Name (0 to skip):", content_type="text/plain")
    if step == 3:
        return HttpResponse("CON Enter your Last Name:", content_type="text/plain")
    if step == 4:
        return HttpResponse("CON Enter your Email (0 to skip):", content_type="text/plain")
    if step == 5:
        return HttpResponse("CON Set a 4-digit PIN:", content_type="text/plain")
    if step == 6:
        return HttpResponse("CON Confirm your PIN:", content_type="text/plain")

    if step == 7:
        first_name  = parts[1].strip()
        middle_name = parts[2].strip()
        last_name   = parts[3].strip()
        email       = parts[4].strip().lower()
        pin1        = parts[5].strip()
        pin2        = parts[6].strip()

        if middle_name == "0":
            middle_name = ""
        if email in ("0", ""):
            email = ""
        else:
            from django.core.validators import validate_email
            from django.core.exceptions import ValidationError
            try:
                validate_email(email)
            except ValidationError:
                return HttpResponse("END Invalid email address. Start again, or enter 0 to skip email.",
                                    content_type="text/plain")
        if not first_name or not last_name:
            return HttpResponse("END First and last name are required. Start again.",
                                content_type="text/plain")

        if pin1 != pin2:
            return HttpResponse("END PINs don't match. Start again.",
                                content_type="text/plain")
        if len(pin1) != 4 or not pin1.isdigit():
            return HttpResponse("END PIN must be 4 digits. Start again.",
                                content_type="text/plain")

        from ussd.tasks.process_member_registration import member_registration_task
        member_registration_task.delay({
            'client_id':    client.id,
            'schema':       client.schema_name,
            'first_name':   first_name,
            'middle_name':  middle_name,
            'last_name':    last_name,
            'email':        email,
            'phone_number': phone_number,
            'raw_pin':      pin1,
        })
        return HttpResponse(
            "END Registration in progress. You will receive an SMS shortly.",
            content_type="text/plain"
        )

    return HttpResponse("END Invalid input. Please try again.",
                        content_type="text/plain")


