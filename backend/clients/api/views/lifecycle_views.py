import logging

from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAdminUser

from clients.models.client import Client
from clients.services.schema_guard import ProtectedSchemaError
from publicaudit.utils import log_admin_action

logger = logging.getLogger("clients")

_SAFE_STATUSES = {Client.Status.ACTIVE, Client.Status.SUSPENDED}


class SuspendClientView(APIView):
    """
    POST /api/v1/clients/<id>/suspend/
    Body: { "reason": "non_payment|trial_expired|admin_action|policy_violation", "note": "..." }
    """
    permission_classes = [IsAdminUser]

    def post(self, request, id):
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        if client.status == Client.Status.SUSPENDED:
            return Response({"success": False, "message": "Client is already suspended."}, status=400)

        if client.status not in _SAFE_STATUSES:
            return Response(
                {"success": False, "message": f"Cannot suspend a client with status '{client.status}'."},
                status=400,
            )

        reason = request.data.get("reason", Client.SuspensionReason.ADMIN_ACTION)
        valid_reasons = [r.value for r in Client.SuspensionReason]
        if reason not in valid_reasons:
            return Response(
                {"success": False, "message": f"Invalid reason. Choose from: {valid_reasons}"},
                status=400,
            )

        note = request.data.get("note", "")
        client.suspend(reason=reason, note=note, by=request.user)

        log_admin_action(
            user=request.user, action="suspend", request=request,
            content_object=client,
            metadata={"reason": reason, "note": note, "organization_name": client.organization_name},
        )

        _push_status(client, "SUSPENDED")

        return Response({
            "success": True,
            "message": f"{client.organization_name} has been suspended.",
            "data": _lifecycle_payload(client),
        })


REACTIVATION_TERM_DAYS = {"7d": 7, "14d": 14, "30d": 30}


class ReactivateClientView(APIView):
    """
    POST /api/v1/clients/<id>/reactivate/
    Body: { "term": "7d" | "14d" | "30d" | "custom", "custom_date": "2026-08-01" }

    Restores a SUSPENDED client to ACTIVE and pushes its trial/grace-period
    deadline out to `today + term` (or the given custom date) so the daily
    auto-suspend beat tasks don't immediately re-match and re-suspend it.
    Also rolls the tenant's ClientSubscription billing dates forward to the
    same deadline, and sends the "Account Reactivated" notification.
    """
    permission_classes = [IsAdminUser]

    def post(self, request, id):
        from datetime import datetime, time as dtime, timedelta
        from django.utils.dateparse import parse_date

        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        if client.status == Client.Status.ACTIVE and client.is_active:
            return Response({"success": False, "message": "Client is already active."}, status=400)

        if client.status == Client.Status.ARCHIVED:
            return Response(
                {"success": False, "message": "Archived clients cannot be reactivated. Create a new onboarding."},
                status=400,
            )

        term = request.data.get("term", "7d")
        if term == "custom":
            raw_date = request.data.get("custom_date")
            parsed_date = parse_date(raw_date) if raw_date else None
            if not parsed_date:
                return Response(
                    {"success": False, "message": "custom_date is required (YYYY-MM-DD) when term is 'custom'."},
                    status=400,
                )
            until = timezone.make_aware(datetime.combine(parsed_date, dtime.max))
        elif term in REACTIVATION_TERM_DAYS:
            until = timezone.now() + timedelta(days=REACTIVATION_TERM_DAYS[term])
        else:
            return Response(
                {"success": False, "message": "Invalid term. Choose from: 7d, 14d, 30d, custom."},
                status=400,
            )

        client.reactivate(by=request.user, until=until)
        _sync_subscription_dates(client, until)

        log_admin_action(
            user=request.user, action="reactivate", request=request,
            content_object=client,
            metadata={
                "organization_name": client.organization_name,
                "term": term,
                "reactivated_until": until.isoformat(),
            },
        )

        _push_status(client, "ACTIVE")
        _notify_client_reactivated(client)

        return Response({
            "success": True,
            "message": f"{client.organization_name} has been reactivated until {until.date()}.",
            "data": _lifecycle_payload(client),
        })


class ArchiveClientView(APIView):
    """
    POST /api/v1/clients/<id>/archive/
    Body (optional): { "deletion_days": 30 }

    Marks client ARCHIVED and schedules schema deletion after deletion_days.
    The actual DROP SCHEMA runs asynchronously via Celery when the date arrives.
    """
    permission_classes = [IsAdminUser]

    def post(self, request, id):
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        if client.status == Client.Status.ARCHIVED:
            return Response({"success": False, "message": "Client is already archived."}, status=400)

        deletion_days = int(request.data.get("deletion_days", 30))
        if deletion_days < 1:
            deletion_days = 30

        client.archive(deletion_days=deletion_days, by=request.user)

        log_admin_action(
            user=request.user, action="archive", request=request,
            content_object=client,
            metadata={"organization_name": client.organization_name, "deletion_days": deletion_days},
        )

        # Queue the schema drop — it will self-guard against running too early
        from clients.tasks.drop_tenant_schema import drop_tenant_schema
        drop_tenant_schema.apply_async(
            kwargs={"client_id": client.id},
            countdown=deletion_days * 86400,
        )

        _push_status(client, "ARCHIVED")

        return Response({
            "success": True,
            "message": (
                f"{client.organization_name} archived. "
                f"Schema will be permanently deleted in {deletion_days} day(s)."
            ),
            "data": _lifecycle_payload(client),
        })


class DeleteSchemaView(APIView):
    """
    DELETE /api/v1/clients/<id>/schema/

    Immediately drops the tenant schema. Superuser only.
    Client must already be ARCHIVED.
    """
    permission_classes = [IsAdminUser]

    def delete(self, request, id):
        if not request.user.is_superuser:
            return Response({"success": False, "message": "Superuser access required."}, status=403)

        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        if client.schema_deleted_at:
            return Response({"success": False, "message": "Schema has already been deleted."}, status=400)

        if client.status != Client.Status.ARCHIVED:
            return Response(
                {"success": False, "message": "Client must be ARCHIVED before the schema can be deleted."},
                status=400,
            )

        from clients.tasks.drop_tenant_schema import drop_tenant_schema
        drop_tenant_schema.apply_async(kwargs={"client_id": client.id})

        log_admin_action(
            user=request.user, action="delete", request=request,
            content_object=client,
            metadata={"organization_name": client.organization_name, "scope": "schema_only"},
        )

        return Response({
            "success": True,
            "message": f"Schema deletion for {client.organization_name} queued. This is irreversible.",
        })


class DeleteClientView(APIView):
    """
    DELETE /api/v1/clients/<id>/delete/

    Immediately and permanently removes a client: drops its Postgres schema
    (if one still exists) and deletes the Client row, which cascades to all
    related public-schema records (profile, subscription, billing, invoices,
    onboarding logs, domains, phone index). Superuser only.

    Unlike Archive → DeleteSchemaView (which schedules the drop for later),
    this is a single irreversible action with no waiting period. It is
    idempotent about the schema itself — safe to call even when the schema
    was never created or was already dropped — so a missing/partial tenant
    can still be removed cleanly from the admin panel.
    """
    permission_classes = [IsAdminUser]

    def delete(self, request, id):
        if not request.user.is_superuser:
            return Response({"success": False, "message": "Superuser access required."}, status=403)

        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        organization_name = client.organization_name
        schema_name = client.schema_name

        try:
            # Logged before the delete clears the row — object_id is kept for
            # the record even though the Client won't exist to resolve
            # content_object against afterwards.
            log_admin_action(
                user=request.user, action="delete", request=request,
                content_object=client,
                metadata={"organization_name": organization_name, "schema_name": schema_name, "scope": "full"},
            )

            # Same path as the Django admin: DROP SCHEMA first (its
            # tenant_users rows FK to public users, so the users can only go
            # once the schema is gone), then raw-delete the Client and its
            # public dependents — client.delete() would crash walking reverse
            # FKs into tenant-only tables like integrations_tenantmpesaconfig.
            from clients.services.tenant_service import ManageTenant
            ManageTenant.delete_tenant(client)

            logger.warning(
                f"[Delete] Client '{organization_name}' (id={id}) permanently deleted by {request.user.email}"
            )

            return Response({
                "success": True,
                "message": f"{organization_name} has been permanently deleted.",
            })

        except ProtectedSchemaError as exc:
            logger.error(f"[Delete] Refused to delete client {id} ({organization_name}): {exc}")
            return Response({"success": False, "message": str(exc)}, status=400)
        except Exception as exc:
            logger.error(f"[Delete] Failed to delete client {id} ({organization_name}): {exc}", exc_info=True)
            return Response(
                {"success": False, "message": "Could not delete this client. Please try again or contact support."},
                status=500,
            )


class SetTrialExpiryView(APIView):
    """
    PATCH /api/v1/clients/<id>/trial/
    Body: { "trial_ends_at": "2026-06-15T00:00:00Z" }

    Set or update when a trial client's access expires.
    """
    permission_classes = [IsAdminUser]

    def patch(self, request, id):
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        from django.utils.dateparse import parse_datetime
        raw = request.data.get("trial_ends_at")
        if not raw:
            return Response({"success": False, "message": "trial_ends_at is required."}, status=400)

        parsed = parse_datetime(raw)
        if not parsed:
            return Response({"success": False, "message": "Invalid datetime format. Use ISO 8601."}, status=400)

        previous = client.trial_ends_at
        client.trial_ends_at = parsed
        client.save(update_fields=["trial_ends_at"])
        _sync_trial_subscription(client)

        log_admin_action(
            user=request.user, action="update", request=request,
            content_object=client,
            metadata={
                "field": "trial_ends_at",
                "organization_name": client.organization_name,
                "previous": previous.isoformat() if previous else None,
                "new": parsed.isoformat(),
            },
        )

        return Response({
            "success": True,
            "message": f"Trial expiry set to {parsed.date()} for {client.organization_name}.",
            "data": {"trial_ends_at": parsed.isoformat()},
        })


class SetGracePeriodView(APIView):
    """
    PATCH /api/v1/clients/<id>/grace-period/
    Body: { "grace_period_ends_at": "2026-06-15T00:00:00Z" }

    Grant or extend the payment grace window before auto-suspension.
    """
    permission_classes = [IsAdminUser]

    def patch(self, request, id):
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        from django.utils.dateparse import parse_datetime
        raw = request.data.get("grace_period_ends_at")
        if not raw:
            return Response({"success": False, "message": "grace_period_ends_at is required."}, status=400)

        parsed = parse_datetime(raw)
        if not parsed:
            return Response({"success": False, "message": "Invalid datetime format. Use ISO 8601."}, status=400)

        previous = client.grace_period_ends_at
        client.grace_period_ends_at = parsed
        client.save(update_fields=["grace_period_ends_at"])

        log_admin_action(
            user=request.user, action="update", request=request,
            content_object=client,
            metadata={
                "field": "grace_period_ends_at",
                "organization_name": client.organization_name,
                "previous": previous.isoformat() if previous else None,
                "new": parsed.isoformat(),
            },
        )

        return Response({
            "success": True,
            "message": f"Grace period extended to {parsed.date()} for {client.organization_name}.",
            "data": {"grace_period_ends_at": parsed.isoformat()},
        })


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_client_or_404(id):
    try:
        return Client.objects.select_related("suspended_by").get(pk=id)
    except Client.DoesNotExist:
        return None


def _lifecycle_payload(client):
    return {
        "id": client.id,
        "status": client.status,
        "is_active": client.is_active,
        "suspended_at": client.suspended_at.isoformat() if client.suspended_at else None,
        "suspension_reason": client.suspension_reason,
        "suspension_note": client.suspension_note,
        "suspended_by": getattr(client.suspended_by, "email", None),
        "trial_ends_at": client.trial_ends_at.isoformat() if client.trial_ends_at else None,
        "grace_period_ends_at": client.grace_period_ends_at.isoformat() if client.grace_period_ends_at else None,
        "schema_deletion_scheduled_at": (
            client.schema_deletion_scheduled_at.isoformat()
            if client.schema_deletion_scheduled_at else None
        ),
    }


def _sync_trial_subscription(client):
    """
    Keep a trial ClientSubscription's end date on Client.trial_ends_at.
    Extending a trial only moved trial_ends_at, so the Clients list (which
    reads the subscription) kept saying "Trial · Expired" on the old date
    (LizaRazu, 2026-12-02). Paid subscriptions are left alone.
    """
    subscription = getattr(client, "subscription", None)
    if subscription is None or not subscription.is_trial or not client.trial_ends_at:
        return
    end = client.trial_ends_at.date()
    subscription.end_date = end
    subscription.next_billing_date = end
    if subscription.subscription_status == "expired" and not client.is_trial_expired:
        subscription.subscription_status = "active"
    subscription.save(update_fields=["end_date", "next_billing_date", "subscription_status"])


def _sync_subscription_dates(client, until):
    """
    Roll the tenant's ClientSubscription billing dates forward to match the
    reactivation deadline, so Next Billing/End Date shown on the tenant
    detail page reflect reality instead of a stale pre-suspension date.
    """
    subscription = getattr(client, "subscription", None)
    if subscription is None:
        return
    subscription.start_date = timezone.now().date()
    subscription.end_date = until.date()
    subscription.next_billing_date = until.date()
    subscription.subscription_status = "active"
    subscription.is_cancelled = False
    subscription.save(update_fields=[
        "start_date", "end_date", "next_billing_date",
        "subscription_status", "is_cancelled",
    ])


def _notify_client_reactivated(client):
    try:
        from notifications.services.dispatcher import NotificationDispatcher
        NotificationDispatcher().trigger(
            event="account_reactivated",
            recipient=client,
            context={
                "first_name": client.first_name,
                "contact_name": (f"{client.first_name} {client.last_name}".strip() or client.organization_name),
                "organization_name": client.organization_name,
                "subdomain": client.subdomain,
                "account_number": client.account_number,
            },
        )
    except Exception as exc:
        logger.warning(f"[Lifecycle] Reactivation notice failed for {client.account_number}: {exc}")


def _push_status(client, new_status):
    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        channel_layer = get_channel_layer()
        async_to_sync(channel_layer.group_send)(
            "admin_notifications",
            {
                "type": "notification_message",
                "event": "CLIENT_STATUS_CHANGED",
                "client_id": client.id,
                "status": new_status,
                "organization_name": client.organization_name,
            },
        )
    except Exception as exc:
        logger.warning(f"[Lifecycle] WebSocket push failed: {exc}")


class ClientResendLoginView(APIView):
    """
    GET  /api/v1/clients/<id>/resend-login/
         → the organisation's business admins, and which other organisations
           share each one's login (a reset changes the password there too).
    POST /api/v1/clients/<id>/resend-login/   Body: { "tenant_user_id": 1 }
         → new password, sent to that admin by email and SMS.
    """
    permission_classes = [IsAdminUser]

    def get(self, request, id):
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        from django_tenants.utils import schema_context
        from staff.services.credentials import other_tenants
        from tenant_accounts.models.tenant_user import TenantUser

        with schema_context(client.schema_name):
            admins = [
                {
                    "id": tu.pk,
                    "name": tu.full_name,
                    "email": tu.email or (tu.user.email if tu.user else ""),
                    "phone_number": tu.phone_number,
                    "last_login": tu.user.last_login.isoformat() if tu.user and tu.user.last_login else None,
                    "also_used_in": other_tenants(tu),
                }
                for tu in TenantUser.objects.filter(role="business_admin", is_active=True, user__isnull=False)
                                            .select_related("user").order_by("pk")
            ]
        return Response({"success": True, "data": admins})

    def post(self, request, id):
        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        from django_tenants.utils import schema_context
        from staff.services.credentials import send_new_credentials
        from tenant_accounts.models.tenant_user import TenantUser

        with schema_context(client.schema_name):
            tenant_user = (TenantUser.objects.filter(pk=request.data.get("tenant_user_id"), role="business_admin",
                                                     is_active=True, user__isnull=False)
                           .select_related("user").first())
            if tenant_user is None:
                return Response({"success": False, "message": "Admin not found in this organisation."}, status=404)
            sent = send_new_credentials(tenant_user)
            name = tenant_user.full_name
            auth_user = tenant_user.user

        # A new password is useless while they're still locked out or their
        # IP is banned for the failed attempts that got them here (Basiima).
        try:
            from publicaudit.services.support import unlock
            sent = {**sent, **unlock(auth_user)}
        except Exception:
            logger.exception("[ResendLogin] unlock failed for user %s", auth_user.pk)

        log_admin_action(
            user=request.user, action="update", request=request, content_object=client,
            metadata={"action_detail": "resend_login", "organization_name": client.organization_name,
                      "tenant_user_id": tenant_user.pk, **sent},
        )
        if not (sent["email_sent"] or sent["sms_sent"]):
            return Response({"success": False, "message": f"Password reset for {name}, but neither email nor SMS "
                                                          "could be sent. Try again.", "data": sent}, status=502)
        channels = " and ".join(c for c, ok in (("email", sent["email_sent"]), ("SMS", sent["sms_sent"])) if ok)
        return Response({"success": True, "message": f"New login sent to {name} by {channels}.", "data": sent})
