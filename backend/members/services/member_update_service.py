from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model

from tenant_accounts.models.tenant_user import TenantUser
import logging

logger = logging.getLogger("members")

User = get_user_model()


class MemberUpdateService:

    @classmethod
    def update_from_form(cls, form, tenant):
        email        = form.cleaned_data["email"].lower().strip()
        first_name   = form.cleaned_data["first_name"].strip()
        last_name    = form.cleaned_data["last_name"].strip()
        middle_name  = form.cleaned_data.get("middle_name", "").strip()
        phone_number = form.cleaned_data["phone_number"].strip()

        try:
            with transaction.atomic():

                # ── Fetch existing member ──────────────────────────────
                member = form.instance
                if not member or not member.pk:
                    raise ValidationError("No existing member to update.")

                tenant_user = member.tenant_user
                if not tenant_user:
                    raise ValidationError("Client has no linked user profile.")

                # ── Update auth user (same schema — plain FK access) ───
                auth_user = tenant_user.user
                changed_auth = []

                if auth_user.email != email:
                    auth_user.email = email
                    changed_auth.append("email")

                if auth_user.phone_number != phone_number:
                    auth_user.phone_number = phone_number
                    changed_auth.append("phone_number")

                if changed_auth:
                    auth_user.save(update_fields=changed_auth)
                    logger.info(
                        f"[Update] Auth user updated fields={changed_auth} "
                        f"for TenantUser id={tenant_user.id}"
                    )

                # ── Update TenantUser profile ──────────────────────────
                tenant_user.first_name   = first_name
                tenant_user.middle_name  = middle_name
                tenant_user.last_name    = last_name
                tenant_user.phone_number = phone_number
                tenant_user.email        = email
                tenant_user.save(update_fields=[
                    "first_name", "middle_name", "last_name",
                    "phone_number", "email", "updated_at",
                ])
                logger.info(f"[Update] TenantUser updated id={tenant_user.id}")

                # ── Update Member record ───────────────────────────────
                member = form.save(commit=False)
                member.tenant_user = tenant_user
                member.client      = tenant
                member.save()
                logger.info(f"[Update] Member updated id={member.id}")

                return member

        except IntegrityError:
            raise ValidationError(
                "A member with this phone number or email already exists."
            )