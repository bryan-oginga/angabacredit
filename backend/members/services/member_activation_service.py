"""
MemberActivationService — everything that happens when admin clicks "Activate".

On activation:
  1. Set Member.is_activated = True, activated_at = now
  2. Set TenantUser.is_active = True (ensure they can authenticate)
  3. Generate a temporary password for web portal login
  4. Set password + is_active on the linked auth user (GlobalUser, same tenant schema)
  5. Queue notification (email + SMS with credentials)
"""
import secrets
import string
import logging
from django.utils import timezone
from django.db import transaction

logger = logging.getLogger("members.activation")


def _generate_temp_password(length: int = 6) -> str:
    """A client's starting password, e.g. "hd7k4m" — see lendpoint.common.easy_password."""
    from lendpoint.common.easy_password import easy_password
    return easy_password(length)


class ActivationBlocked(ValueError):
    """Why a client can't be activated yet. `code` is stable for API callers."""

    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.code = code
        self.extra = extra

    def payload(self):
        return {"code": self.code, "detail": str(self), **self.extra}


def _settings_row(model):
    # The settings screen edits row 1 (organization_view get_or_create(id=1));
    # read the same row so a switch turned off there is off here too.
    return model.objects.filter(pk=1).first() or model.objects.order_by("pk").first()


def registration_fee_due():
    """The fee a client must have paid before activation, or None when there isn't one
    (switch off in Settings → Financial, or an amount of 0)."""
    from settings.models.financial_settings import FinancialSettings
    fs = _settings_row(FinancialSettings)
    if fs is None or not fs.registration_fee_enabled:
        return None
    amount = fs.membership_registration_fee or 0
    return amount if amount > 0 else None


def kyc_required():
    """Settings → Clients: must KYC be verified before activation? (default yes)"""
    from settings.models.governance_settings import GovernanceSettings
    gov = _settings_row(GovernanceSettings)
    return gov.kyc_required_for_activation if gov else True


def activation_blockers(member):
    """Every reason `member` can't be activated now, as ActivationBlocked errors (empty = good to go)."""
    from members.services.required_fields import missing
    found = []
    if member.is_activated:
        found.append(ActivationBlocked("ALREADY_ACTIVE", "Client is already activated."))
        return found
    fee = registration_fee_due()
    from members.services.registration_fee import mode_for
    # A client paying through their first loan can be activated with the fee owing.
    if fee is not None and not member.registration_fee_paid and mode_for(member) != "loan":
        found.append(ActivationBlocked(
            "REGISTRATION_FEE_UNPAID",
            f"The registration fee of {fee:,.2f} hasn't been marked as paid. Record the payment on the "
            "client's profile, or turn the registration fee off in Settings → Financial.",
            amount=str(fee),
        ))
    if kyc_required() and not member.is_kyc_verified:
        found.append(ActivationBlocked(
            "KYC_NOT_VERIFIED",
            "KYC hasn't been verified for this client. Mark KYC verified, or turn off "
            "\"KYC before activation\" in Settings → Clients.",
        ))
    gaps = missing(member)
    if gaps:
        found.append(ActivationBlocked(
            "REQUIRED_DETAILS_MISSING",
            "Add these details before activating this client: " + ", ".join(gaps) + ".",
            missing=gaps,
        ))
    return found


class MemberActivationService:

    @classmethod
    @transaction.atomic
    def activate(cls, member) -> dict:
        """
        Activates a member and sets their web portal credentials.

        Returns:
            {
                "temp_password": "Kx7#mP2!qN",  # for notification
                "member": <Member instance>
            }
        """
        blockers = activation_blockers(member)
        if blockers:
            raise blockers[0]

        # ── 1. Activate Member record ──────────────────────────────────
        member.is_activated = True
        member.activated_at = timezone.now()
        member.save(update_fields=["is_activated", "activated_at"])

        # Commission for whoever brought them in, when the organization pays on activation.
        from commissions.services.commission_service import CommissionService
        CommissionService.on_member_activated(member)

        # ── 2. Activate TenantUser ─────────────────────────────────────
        tenant_user = member.tenant_user
        if not tenant_user.is_active:
            tenant_user.is_active = True
            tenant_user.save(update_fields=["is_active"])

        # ── 3. Set password on the linked auth user ────────────────────
        # TenantUser.user is a OneToOneField → GlobalUser (AbstractBaseUser).
        # GlobalUser lives in the same tenant schema — no schema switching needed.
        temp_password = None
        auth_user = tenant_user.user
        if not auth_user:
            logger.warning(
                f"[Activation] Member {member.id} has no linked auth user — "
                "web portal login will not work."
            )
        else:
            temp_password = _generate_temp_password()
            auth_user.set_password(temp_password)
            auth_user.is_active = True
            auth_user.save(update_fields=["password", "is_active"])

        logger.info(
            f"[Activation] Member activated: "
            f"id={member.id} membership={member.membership_number} "
            f"name={member.full_name}"
        )

        return {
            "temp_password": temp_password,
            "member": member,
        }

    @classmethod
    @transaction.atomic
    def resend_credentials(cls, member) -> dict:
        """
        Regenerate and resend login credentials for an ALREADY-active
        client — e.g. onboarded on the web before the app existed and lost
        the original SMS, or it never arrived. Never touches is_activated;
        just "give them a new password and send it" (the old one is hashed,
        it can't be re-sent). Distinct from the self-service phone-code reset
        (PasswordResetService), which the client completes themselves.
        """
        if not member.is_activated:
            raise ValueError("Client is not active — activate them instead.")

        auth_user = member.tenant_user.user
        if not auth_user:
            raise ValueError("Client has no linked login account.")

        temp_password = _generate_temp_password()
        auth_user.set_password(temp_password)
        update_fields = ["password"]
        if not auth_user.is_active:
            auth_user.is_active = True
            update_fields.append("is_active")
        auth_user.save(update_fields=update_fields)

        logger.info(f"[ResendCredentials] Member id={member.id} membership={member.membership_number}")
        return {"temp_password": temp_password, "member": member}
