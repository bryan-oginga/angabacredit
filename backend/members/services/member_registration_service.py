from django.db import transaction, connection
from django.contrib.auth import get_user_model

from tenant_accounts.models.tenant_user import TenantUser
from members.services.member_pin_service import PinService
from members.utils.normalize_phone import normalize_phone
from ussd.tasks.send_member_registration_sms import send_member_registration_sms
import logging

logger = logging.getLogger("members")

User = get_user_model()


class MemberRegistrationService:

    @classmethod
    def create_from_form(cls, form, tenant):
        email        = form.cleaned_data["email"].lower().strip()
        first_name   = form.cleaned_data["first_name"].strip()
        last_name    = form.cleaned_data["last_name"].strip()
        middle_name  = form.cleaned_data.get("middle_name", "").strip()
        phone_number = form.cleaned_data["phone_number"].strip()
        schema_name  = tenant.schema_name

        city         = form.cleaned_data.get("city")
        town         = form.cleaned_data.get("town")
        landmark     = form.cleaned_data.get("landmark")
        credit_score = form.cleaned_data.get("credit_score")
        loan_limit   = form.cleaned_data.get("loan_limit")

        normalized_phone = normalize_phone(phone_number)
        if normalized_phone.startswith("Invalid"):
            raise ValueError(normalized_phone)

        with transaction.atomic():

            # ── 1. Duplicate checks (current tenant schema only) ───────
            schema = connection.schema_name
            if User.objects.filter(phone_number=normalized_phone, tenant_schema=schema).exists():
                raise ValueError(f"Phone number {phone_number} is already registered.")

            if User.objects.filter(email=email, tenant_schema=schema).exists():
                raise ValueError(f"Email {email} is already registered.")

            # ── 2. TenantUser (creates auth User in same schema internally) ──
            tenant_user = TenantUser.objects.create_member(
                first_name=first_name,
                middle_name=middle_name,
                last_name=last_name,
                phone_number=normalized_phone,
                email=email,
                is_active=True,
            )
            logger.info(f"[Registration] TenantUser created id={tenant_user.id}")

            # ── 3. PIN ─────────────────────────────────────────────────
            raw_pin = PinService.assign(tenant_user)
            logger.info(f"[Registration] PIN assigned to {tenant_user.first_name}")

            # ── 4. Member record ───────────────────────────────────────
            member = form.save(commit=False)
            member.tenant_user  = tenant_user
            member.city         = city
            member.town         = town
            member.landmark     = landmark
            member.credit_score = credit_score
            member.loan_limit   = loan_limit
            member.client       = tenant
            member.save()

            logger.info(
                f"[Registration] Member created id={member.id} "
                f"email={email} phone={normalized_phone}"
            )

        # ── 5. SMS after commit ────────────────────────────────────────
        send_member_registration_sms.delay(
            member.id,
            schema_name=schema_name,
            raw_pin=raw_pin,
        )

        return member, raw_pin