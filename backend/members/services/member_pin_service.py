# members/services/member_pin_service.py
import logging
from tenant_accounts.models.tenant_user import TenantUser

logger = logging.getLogger("members")


class PinService:
    """
    Utility for PIN operations.

    NOTE: PINs are no longer auto-assigned during registration.
    Admin-created members set their own PIN on first USSD dial.
    USSD self-registered members set PIN during registration flow.
    
    This service is kept for:
      - Admin PIN reset (force member to re-set on next USSD dial)
      - Future PIN management operations
    """

    @staticmethod
    def reset(user: TenantUser) -> None:
        """
        Clears the user's PIN, forcing them to set a new one
        on their next USSD session.
        """
        user.pin_hash        = None
        user.pin_salt        = None
        user.pin_attempts    = 0
        user.pin_locked_until = None
        user.pin_lockouts    = 0
        user.save(update_fields=[
            "pin_hash", "pin_salt", "pin_attempts", "pin_locked_until", "pin_lockouts"
        ])
        logger.info(f"[PinService] PIN reset for user={user.id} ({user.full_name})")

    @staticmethod
    def unlock(user: TenantUser) -> None:
        """Clears a PIN lock without resetting the PIN itself."""
        user.pin_attempts    = 0
        user.pin_locked_until = None
        user.pin_lockouts    = 0
        user.save(update_fields=["pin_attempts", "pin_locked_until", "pin_lockouts"])
        logger.info(f"[PinService] PIN unlocked for user={user.id} ({user.full_name})")

