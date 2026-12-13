"""
AccountDeletionService — self-service "delete my account" from the mobile app.

Deliberately NOT the same as ChamaPoint's version, which erases the
member's name, phone and ID. A LendPoint tenant is a lending institution:
it must keep a borrower's identity/KYC and loan records for years after
the relationship ends (AML/KYC record-keeping, credit reporting), and
erasing a borrower's identity would let anyone with an unpaid loan wipe
themselves off the books with one tap. Google Play allows keeping data
for "legal obligations, fraud prevention or security" as long as the
policy discloses it — see the privacy policy's account-deletion section
and the /delete-account/ page, which must stay in sync with this.

So "delete my account" deletes the APP ACCOUNT and data that only exists
because of it:
  1. Login disabled everywhere: the GlobalUser is deactivated with an
     unusable password, every outstanding JWT in this schema is
     blacklisted, and the member's MOBILE and WEB access channels are
     switched off.
  2. App-only data erased: push-notification device tokens, profile
     photo, USSD PIN (the app account's other credential).
  3. Member.is_activated=False / TenantUser.is_active=False, the same
     state an admin deactivation leaves.

The institution's client record — name, phone, ID/KYC documents, next of
kin, loans, repayments, ledger — stays with the institution, which is
the controller of that data. A member who wants it erased asks the
institution, which decides subject to its legal obligations.
"""
import logging
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger("accounts.deletion")


class AccountDeletionService:

    @classmethod
    @transaction.atomic
    def delete_own_account(cls, tenant_user) -> None:
        member = getattr(tenant_user, "member_profile", None)
        if member is not None:
            if member.is_activated:
                member.is_activated = False
                member.deactivated_at = timezone.now()
                member.save(update_fields=["is_activated", "deactivated_at"])
            member.access_channels.filter(channel__in=["MOBILE", "WEB"]).update(is_enabled=False)

        tenant_user.pin_hash = None
        tenant_user.pin_salt = None
        cls._remove_file(tenant_user, "profile_picture")
        tenant_user.is_active = False
        tenant_user.save()

        auth_user = tenant_user.user
        if auth_user:
            auth_user.is_active = False
            auth_user.set_unusable_password()
            auth_user.save()

            from notifications.models.device_token import DeviceToken
            DeviceToken.objects.filter(user_id=auth_user.pk).delete()
            # PIN sign-in: no phone stays trusted for a deleted account.
            from accounts.models import TrustedDevice
            TrustedDevice.revoke_all_for(auth_user)

            cls._blacklist_all_tokens(auth_user)

        logger.info(f"[AccountDeletion] App account deleted — tenant_user={tenant_user.pk}")

    @staticmethod
    def _remove_file(instance, field_name):
        file = getattr(instance, field_name, None)
        if not file:
            return
        try:
            file.delete(save=False)
        except Exception:
            # Storage hiccup (e.g. Cloudinary unreachable): still unlink the
            # file from the record — deletion must never fail half-way.
            logger.warning(
                "[AccountDeletion] could not remove %s from storage for %s pk=%s",
                field_name, type(instance).__name__, instance.pk,
            )
        setattr(instance, field_name, None)

    @staticmethod
    def _blacklist_all_tokens(auth_user):
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken

        for token in OutstandingToken.objects.filter(user_id=auth_user.pk):
            BlacklistedToken.objects.get_or_create(token=token)
