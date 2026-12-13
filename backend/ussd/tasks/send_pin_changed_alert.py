from celery import shared_task
import logging
from django_tenants.utils import schema_context
from ussd.utils.org_name import member_facing_name
from notifications.services.dispatcher import NotificationDispatcher

logger = logging.getLogger("ussd.tasks.send_pin_changed_alert")


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 10},
    retry_backoff=True,
)
def send_pin_changed_alert_task(self, member_id: int, schema_name: str, is_change: bool = False):
    if not schema_name:
        logger.error("send_pin_changed_alert_task called without schema_name")
        return

    from members.models.member import Member

    try:
        with schema_context(schema_name):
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
                "phone": user.phone_number,
            }

            if not recipient["email"] and not recipient["phone"]:
                logger.warning(f"No valid recipient for member {member_id} in '{schema_name}'")
                return

            context = {
                "member_name":       user.first_name,
                "organization_name": member_facing_name(schema_name=schema_name),
                "is_change":         is_change,
            }

            NotificationDispatcher().trigger(
                event="pin_changed",
                context=context,
                recipient=recipient,
            )

            logger.info(f"PIN-changed alert sent for member={member_id} schema='{schema_name}'")

    except Member.DoesNotExist:
        logger.warning(f"Member not found: id={member_id} schema='{schema_name}'")

    except Exception as exc:
        logger.exception(f"Failed sending PIN-changed alert (member_id={member_id}, schema='{schema_name}')")
        raise exc
