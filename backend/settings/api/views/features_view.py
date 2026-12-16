import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status

from settings.models.tenant_features import TenantFeatures

logger = logging.getLogger(__name__)


class TenantFeaturesView(APIView):
    """
    GET  /api/v1/settings/features/
         Returns current tenant's feature flags, labels, and plan info.
         Called by the frontend on app load (after login).
         Response is used to drive dynamic navigation and terminology.

    PATCH /api/v1/settings/features/
         Superadmin only. Updates individual feature flags or labels.
         Body: { "features": { "ai_insights": true }, "labels": { "member": "Client" } }
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        tf = TenantFeatures.for_tenant()

        # Include the tenant's plan slug and trial expiry from the public schema.
        # We read these from the tenant middleware which has already set
        # connection.tenant on this request.
        from django.conf import settings as dj_settings

        plan_slug = None
        trial_ends_at = None
        is_suspended = False
        suspension_reason = None
        account_number = None
        mobile_app = False
        try:
            from django_tenants.utils import schema_context
            with schema_context("public"):
                from clients.models import Client
                client = Client.objects.get(schema_name=request.tenant.schema_name)
                plan_slug = client.plan_slug
                trial_ends_at = client.trial_ends_at.isoformat() if client.trial_ends_at else None
                is_suspended = client.status == Client.Status.SUSPENDED or not client.is_active
                suspension_reason = client.suspension_reason
                account_number = client.account_number
                mobile_app = client.mobile_app_enabled
        except Exception as exc:
            logger.warning(f"[Features] Could not read plan info: {exc}")

        # Derived, never stored: double-entry statements are usable only when the
        # plan includes them AND this tenant's books are switched on (existing
        # tenants stay off until opted in) — drives the Accounting nav links.
        from finance.services.accounting_service import is_enabled as books_enabled
        features = {**tf.features, "books": tf.is_enabled("accounting_advanced") and books_enabled()}
        # Same idea for group lending: on the plan AND switched on by the organisation (drives the Groups nav).
        from group_lending.services import org_enabled
        features["groups"] = tf.is_enabled("group_lending") and org_enabled()
        # Per-institution switch set by the platform (admin portal) — drives the "Mobile App" nav link.
        features["mobile_app"] = mobile_app
        # CBK reports: on the plan (cbk_reporting, Professional and up) AND switched on
        # by the organisation (Settings → CBK Reports) — drives the CBK report links.
        from loans.services.loan_classification import cbk_reports_enabled
        features["cbk_reports"] = cbk_reports_enabled()
        # Commissions: the organisation's own switches (Settings → Commissions) —
        # drive the client "Commissions" page and the staff Commissions pages.
        from settings.models.governance_settings import GovernanceSettings
        gov = GovernanceSettings.objects.first()
        features["client_commissions"] = bool(gov and gov.client_commissions_enabled)
        features["staff_commissions"] = bool(gov and (
            gov.staff_commissions_enabled or gov.loan_cleared_commission_enabled or gov.interest_commission_enabled))
        features["commissions"] = features["client_commissions"] or features["staff_commissions"]

        return Response({
            "features":          features,
            "labels":            tf.labels,
            "plan_slug":         plan_slug,
            "trial_ends_at":     trial_ends_at,
            "is_suspended":      is_suspended,
            "suspension_reason": suspension_reason,
            "account_number":    account_number,
            # Platform (Lendpoint) support contact — used by the tenant-facing
            # lockout screen for suspensions the tenant can't pay their way out
            # of (admin_action / policy_violation).
            "support_email":     dj_settings.SUPPORT_EMAIL,
            "support_phone":     getattr(dj_settings, "SUPPORT_PHONE", ""),
        })

    def patch(self, request):
        if not request.user.is_staff:
            return Response(
                {"error": "Only staff can modify feature flags."},
                status=status.HTTP_403_FORBIDDEN,
            )

        tf = TenantFeatures.for_tenant()
        changed = False

        new_features = request.data.get("features")
        if isinstance(new_features, dict):
            tf.features.update(new_features)
            changed = True

        new_labels = request.data.get("labels")
        if isinstance(new_labels, dict):
            tf.labels.update(new_labels)
            changed = True

        if changed:
            tf.save(update_fields=["features", "labels", "updated_at"])

        return Response({
            "features": tf.features,
            "labels":   tf.labels,
        })
