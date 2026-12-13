"""
MemberDeactivationService — deactivate/reactivate an already-activated member.

Deactivate: revokes portal/USSD login (TenantUser.is_active=False) without
touching financial history. Reverses cleanly via reactivate.

Reactivate: re-enables login with a fresh temporary password and re-sends
the welcome credentials (email + SMS), same as a first-time activation.
"""
import logging
from django.utils import timezone
from django.db import transaction

from members.services.member_activation_service import _generate_temp_password

logger = logging.getLogger("members.activation")


class MemberDeactivationService:

    @classmethod
    @transaction.atomic
    def deactivate(cls, member) -> "Member":
        if not member.is_activated:
            raise ValueError("Client is already deactivated.")

        member.is_activated = False
        member.deactivated_at = timezone.now()
        member.save(update_fields=["is_activated", "deactivated_at"])

        tenant_user = member.tenant_user
        if tenant_user.is_active:
            tenant_user.is_active = False
            tenant_user.save(update_fields=["is_active"])

        logger.info(
            f"[Deactivation] Member deactivated: id={member.id} "
            f"membership={member.membership_number} name={member.full_name}"
        )
        return member

    @classmethod
    @transaction.atomic
    def reactivate(cls, member) -> dict:
        if member.is_activated:
            raise ValueError("Client is already active.")
        if member.deactivated_at is None:
            raise ValueError(
                "Client has never been activated — use the activate endpoint instead."
            )

        member.is_activated = True
        member.activated_at = timezone.now()
        member.deactivated_at = None
        member.save(update_fields=["is_activated", "activated_at", "deactivated_at"])

        tenant_user = member.tenant_user
        if not tenant_user.is_active:
            tenant_user.is_active = True
            tenant_user.save(update_fields=["is_active"])

        temp_password = None
        auth_user = tenant_user.user
        if not auth_user:
            logger.warning(
                f"[Reactivation] Member {member.id} has no linked auth user — "
                "web portal login will not work."
            )
        else:
            temp_password = _generate_temp_password()
            auth_user.set_password(temp_password)
            auth_user.is_active = True
            auth_user.save(update_fields=["password", "is_active"])

        logger.info(
            f"[Reactivation] Member reactivated: id={member.id} "
            f"membership={member.membership_number} name={member.full_name}"
        )

        return {
            "temp_password": temp_password,
            "member": member,
        }
