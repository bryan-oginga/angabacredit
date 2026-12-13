from celery import shared_task
from django.core.cache import cache
from django_tenants.utils import schema_context
from clients.models import Client
from ussd.tasks.send_member_registration_sms import send_member_registration_sms
import logging

logger = logging.getLogger(__name__)


@shared_task(bind=True, autoretry_for=(Exception,), retry_kwargs={'max_retries': 2, 'countdown': 10})
def member_registration_task(self, data):
    import pprint
    logger.info(f"[member_registration_task] Payload:\n{pprint.pformat(data)}")

    try:
        client = Client.objects.get(id=data['client_id'])

        with schema_context(data['schema']):
            from tenant_accounts.models.tenant_user import TenantUser
            from members.models.member import Member

            # ── Concurrency guard ───────────────────────────────────────
            # A plain .exists() check has a TOCTOU gap: two near-simultaneous
            # registration submissions for the same phone (plausible under
            # USSD gateway retry behaviour) can both pass the check before
            # either has committed a row, creating two accounts for one
            # number. cache.add() is atomic across workers and closes that
            # window; released in `finally` so a genuinely failed attempt
            # doesn't block its own Celery retry.
            lock_key = f"ussd:register:lock:{data['schema']}:{data['phone_number']}"
            try:
                lock_acquired = cache.add(lock_key, "1", timeout=30)
            except Exception:
                logger.exception("[member_registration_task] Cache lock check failed — proceeding")
                lock_acquired = True

            if not lock_acquired:
                logger.warning(
                    f"[member_registration_task] Concurrent registration in progress "
                    f"for phone={data['phone_number']} — skipping duplicate"
                )
                return

            try:
                # ── Duplicate checks ──────────────────────────────────────
                if TenantUser.objects.filter(phone_number=data['phone_number']).exists():
                    logger.warning(
                        f"[member_registration_task] Phone already exists: {data['phone_number']}"
                    )
                    return

                if data.get('email') and TenantUser.objects.filter(email=data['email']).exists():
                    logger.warning(
                        f"[member_registration_task] Email already exists: {data['email']}"
                    )
                    return

                # ── Create TenantUser + auth User via manager ─────────────
                tenant_user = TenantUser.objects.create_member(
                    first_name=data['first_name'],
                    middle_name=data.get('middle_name', ''),
                    last_name=data['last_name'],
                    phone_number=data['phone_number'],
                    email=data.get('email') or None,
                    raw_pin=data.get('raw_pin') or None,  # ✅ manager calls set_pin internally
                    created_by="self-registration",        # ✅ stored via **extra_fields
                )

                # ── Create Member ─────────────────────────────────────────
                member = Member.objects.create(
                    tenant_user=tenant_user,
                    registration_source=Member.RegistrationSource.USSD_SELF,
                )

                # ── Notify ────────────────────────────────────────────────
                send_member_registration_sms.apply_async(
                    args=[member.id, data['schema']],
                    countdown=2,
                )

                logger.info(
                    f"[member_registration_task] Created TenantUser id={tenant_user.id} "
                    f"Member id={member.id} schema={data['schema']}"
                )
            finally:
                try:
                    cache.delete(lock_key)
                except Exception:
                    pass

    except Exception as e:
        logger.error(f"[member_registration_task] Failed: {e}", exc_info=True)
        raise self.retry(exc=e)