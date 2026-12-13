import logging
from celery import shared_task
from django.db import transaction
from django.utils import timezone
from django_tenants.utils import schema_context
from clients.models import Client
from tenant_accounts.models.tenant_user import TenantUser
from onboarding.utils.ws_status import push_status

logger = logging.getLogger(__name__)


def _mark_client_failed(client_id, message):
    """
    The tenant has a schema but no usable login at this point — make that
    visible instead of leaving status stuck at PROVISIONING (or, before
    this fix, wrongly flipped to ACTIVE) with nothing telling anyone.
    """
    try:
        with schema_context("public"):
            with transaction.atomic():
                client = Client.objects.get(pk=client_id)
                client.status = Client.Status.ERROR
                client.last_error_message = f"Admin account creation failed: {message}"
                client.save(update_fields=["status", "last_error_message"])
        push_status(
            client_id, "failed",
            "Admin account could not be created. Please contact support.",
            error=message,
        )
    except Exception:
        logger.exception(f"Failed to mark client {client_id} as ERROR after admin-creation failure")


@shared_task(bind=True, max_retries=3)
def create_business_admin(self, client_id):
    """
    Create the initial tenant admin user inside the tenant schema.

    Idempotent: if a business admin with the client's phone number already
    exists (e.g. a prior attempt created the user but a later step in this
    task failed and triggered a Celery retry), reuse that user instead of
    raising on the duplicate phone number.
    """
    try:
        # Step 1: Fetch client from public schema WITH transaction
        with schema_context("public"):
            with transaction.atomic():  # 🔥 FIX: Wrap select_for_update in transaction
                client = (
                    Client.objects
                    .select_for_update()
                    .get(id=client_id)
                )
                logger.info(f"Creating tenant admin for {client.organization_name} (ID={client_id})")
                
                # Store client data we need (since we'll exit this transaction)
                client_data = {
                    'schema_name': client.schema_name,
                    'organization_name': client.organization_name,
                    'first_name': getattr(client, "first_name", "Owner"),
                    'last_name': getattr(client, "last_name", "Admin"),
                    'phone_number': getattr(client, "phone_number", ""),
                    'organization_email': getattr(client, "organization_email", None),
                }

        # Easy starting password, e.g. "7k9gnf" — same format as clients and
        # staff (lendpoint.common.easy_password). Sent in the welcome email;
        # never logged.
        from lendpoint.common.easy_password import easy_password
        raw_password = easy_password()

        # Step 2: Create TenantUser inside tenant schema (idempotent)
        with schema_context(client_data['schema_name']):
            with transaction.atomic():
                existing_admin = TenantUser.objects.filter(
                    phone_number=client_data['phone_number'],
                    role="business_admin",
                ).select_related("user").first()

                if existing_admin:
                    logger.info(
                        f"Business admin already exists in schema '{client_data['schema_name']}' "
                        f"for phone {client_data['phone_number']} (staff_id={existing_admin.staff_id}) "
                        "— skipping creation, resetting password for welcome email."
                    )
                    tenant_user = existing_admin
                    tenant_user.user.set_password(raw_password)
                    tenant_user.user.save(update_fields=["password"])
                else:
                    tenant_user = TenantUser.objects.create_business_admin(
                        first_name=client_data['first_name'],
                        last_name=client_data['last_name'],
                        phone_number=client_data['phone_number'],
                        email=client_data['organization_email'] or f"admin@{client_data['schema_name']}.local",
                        password=raw_password,
                        is_active=True,
                    )

                # Staff profile, so the founding admin appears in Staff
                # Management (and the Admins count) like any other staff.
                from staff.models.staff import Staff
                Staff.objects.get_or_create(
                    tenant_user=tenant_user, defaults={"job_title": "Business Admin"},
                )


        # Step 3: Log success
        logger.info(
            f"✅ Tenant admin created in schema '{client_data['schema_name']}':\n"
            f"  - Email: {tenant_user.email}\n"
            f"  - Role: {tenant_user.role}"
        )

        # Step 4: Send welcome email (admin path only).
        # Public signup: client.is_active=False until email is verified.
        # The verification email was already sent at signup. Do not send
        # a second email with a generated password the user will never use.
        with schema_context("public"):
            client_is_active = Client.objects.values_list("is_active", flat=True).get(pk=client_id)

        if client_is_active:
            from .client_reg_notification import send_welcome_client_async
            send_welcome_client_async.apply_async(
                kwargs={
                    "client_id": client_id,
                    "tenant_user_id": tenant_user.id,
                    "admin_email": tenant_user.email,
                    "raw_password": raw_password,
                },
                countdown=10,
            )
        else:
            logger.info(
                f"[Admin] Skipping welcome email for {client_data['schema_name']} "
                "— client is pending email verification (public signup path)"
            )

        # Step 5: Mark ACTIVE — this task, not create_client_schema, owns
        # the transition, since a schema with no usable login isn't
        # actually "live" yet.
        with schema_context("public"):
            with transaction.atomic():
                client = Client.objects.get(pk=client_id)
                client.status = Client.Status.ACTIVE
                client.onboarding_completed_at = timezone.now()
                client.last_error_message = None
                client.save(update_fields=["status", "onboarding_completed_at", "last_error_message"])

        push_status(client_id, "active", f"{client_data['organization_name']} is live and ready.")

        return {
            "success": True,
            "tenant_user_id": tenant_user.id,
            "email": tenant_user.email,
            "tenant_role": tenant_user.role,
            "schema_name": client_data['schema_name'],
        }

    except Client.DoesNotExist:
        logger.error(f"Client with ID {client_id} does not exist")
        raise
    except ValueError as e:
        # A conflicting phone/email is deterministic — retrying the same
        # input 30s later can't change the outcome, so don't burn retries
        # pretending it might. Fail the tenant immediately and visibly.
        logger.error(f"Failed to create tenant admin for client {client_id}: {e}")
        _mark_client_failed(client_id, str(e))
        raise
    except Exception as e:
        logger.error(f"Failed to create tenant admin for client {client_id}: {e}", exc_info=True)
        if self.request.retries >= self.max_retries:
            _mark_client_failed(client_id, str(e))
        raise self.retry(exc=e, countdown=30)