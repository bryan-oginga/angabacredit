from celery import shared_task
import logging
from django_tenants.utils import schema_context
from notifications.services.dispatcher import NotificationDispatcher

logger = logging.getLogger("members")


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 10},
    retry_backoff=True,
)
def send_member_registration_sms(self, member_id: int, schema_name: str, raw_pin: str | None = None):
    if not schema_name:
        logger.error("send_member_registration_sms called without schema_name")
        return

    from members.models.member import Member

    try:
        with schema_context(schema_name):
            # ✅ Remove .only() — first_name, phone_number etc. are properties
            # on TenantUser, not DB fields on Member. select_related handles the join.
            member = (
                Member.objects
                .select_related("tenant_user")
                .get(id=member_id)
            )

            user = member.tenant_user

            if not user:
                logger.warning(f"Member {member_id} has no linked TenantUser in '{schema_name}'")
                return

            recipient = {
                "email": user.email or None,
                "phone": user.phone_number,  # ✅ access via user, not member
            }

            if not recipient["email"] and not recipient["phone"]:
                logger.warning(f"No valid recipient for member {member_id} in '{schema_name}'")
                return

            # ussd_code is intentionally NOT fetched/required here — neither
            # the email nor SMS template for "member_registration" renders
            # it, and gating the entire notification on USSD being
            # configured meant tenants without USSD (or hitting a stale
            # cross-tenant cache value — see TenantTelecomService) silently
            # never got their registration SMS/email at all.
            from ussd.utils.org_name import member_facing_name
            org_name = member_facing_name(schema_name=schema_name)
            context = {
                "member_name":        user.first_name,          # ✅ via user
                "organization_name":  org_name,
                "membership_number":  member.membership_number,  # ✅ real DB field
                "phone_number":       user.phone_number,         # ✅ via user
                "raw_pin":            raw_pin or "****",
            }

            NotificationDispatcher().trigger(
                event="member_registration",
                context=context,
                recipient=recipient,
            )

            logger.info(f"Registration SMS sent for member={member_id} schema='{schema_name}'")

    except Member.DoesNotExist:
        logger.warning(f"Member not found: id={member_id} schema='{schema_name}'")

    except Exception as exc:
        logger.exception(f"Failed sending registration SMS (member_id={member_id}, schema='{schema_name}')")
        raise exc