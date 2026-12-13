"""
Tell every other admin when someone becomes an admin, whether added as a new
admin or promoted from another role.

A compromised admin account's quickest way to keep access, or to get payout
codes on a phone it controls, is to add a second admin. The real admins hear
about it straight away and can remove it within the 24-hour window before
the new account can send payouts (loans.services.disbursement_otp.contact_hold_until).
"""
import logging

from django.db import connection, transaction

logger = logging.getLogger("staff.admin_alerts")

EVENT = "admin_added"


def notify_admin_added(new_admin, actor=None, promoted=False):
    """Queue the SMS + email to the other active admins once the change commits."""
    new_id = new_admin.pk
    actor_name = getattr(actor, "full_name", None) or "Someone"
    transaction.on_commit(lambda: _send(new_id, actor_name, promoted))


def _send(new_id, actor_name, promoted):
    from notifications.services.dispatcher import NotificationDispatcher
    from tenant_accounts.models.tenant_user import TenantUser

    new_admin = TenantUser.objects.filter(pk=new_id).first()
    if new_admin is None:
        return
    org = getattr(getattr(connection, "tenant", None), "name", "") or "your organisation"
    others = (TenantUser.objects.filter(role="business_admin", is_active=True)
              .exclude(pk=new_id).exclude(staff_profile__is_suspended=True))
    context = {
        "new_admin_name": new_admin.full_name, "new_admin_phone": new_admin.phone_number or "no phone",
        "new_admin_email": new_admin.email or "no email", "actor_name": actor_name,
        "org_name": org, "how": "made" if promoted else "added",
    }
    for admin in others:
        try:
            NotificationDispatcher().trigger(
                event=EVENT, push=False,
                recipient={"email": admin.email, "phone_number": admin.phone_number, "name": admin.first_name},
                context={**context, "first_name": admin.first_name or "there"},
            )
        except Exception as exc:
            logger.warning("[AdminAdded] alert to admin %s failed: %s", admin.pk, exc)
    logger.info("[AdminAdded] new admin %s, alerted %s other admin(s)", new_id, others.count())
