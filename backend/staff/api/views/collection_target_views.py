# staff/api/views/collection_target_views.py
from django.conf import settings
from decimal import Decimal, InvalidOperation

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can
from settings.utils import tenant_localdate
from staff.models.collection_target import MonthlyCollectionTarget
from staff.models.officer_target import OfficerTarget
from staff.services.collection_performance import (
    get_active_loan_officer_count,
    get_individual_target,
    get_org_target_for_month,
    get_target_method,
    get_target_plan,
    is_portfolio,
    parse_month_param,
)


class CollectionTargetView(APIView):
    """
    GET  /api/v1/staff/collection-target/?month=YYYY-MM
        Current (or specified) month's org-wide target, plus the computed
        even split across active loan officers. No month param = current
        tenant-local month.

    POST /api/v1/staff/collection-target/
        Body: {"month": "YYYY-MM" (optional, defaults to current month),
               "target_amount": "100000.00"}
        Sets/updates that month's org-wide target. business_admin only.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("targets", GET="view", POST="change", PUT="change", PATCH="change", DELETE="change")]

    def get(self, request):
        month_date = parse_month_param(request.query_params.get("month"), tenant_localdate())
        officer_count = get_active_loan_officer_count()
        plan = get_target_plan(month_date)
        return Response({
            "month": month_date.strftime("%Y-%m"),
            "org_target_amount": get_org_target_for_month(month_date),
            "active_loan_officer_count": officer_count,
            "individual_target_amount": plan["split_amount"],
            "personal_total": plan["personal_total"],
            "over_allocated": plan["over_allocated"],
            "target_method": get_target_method(),
        })

    def post(self, request):
        if is_portfolio():
            return Response(
                {"detail": "Targets come from each officer's loans. Switch the target method to "
                           "Fixed amount to set an organisation target."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        month_date = parse_month_param(request.data.get("month"), tenant_localdate())

        raw_amount = request.data.get("target_amount")
        try:
            amount = Decimal(str(raw_amount))
        except (InvalidOperation, TypeError):
            return Response(
                {"target_amount": "A valid non-negative amount is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if amount < 0:
            return Response(
                {"target_amount": "A valid non-negative amount is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        tenant_user = getattr(request.user, "tenant_profile", None)
        existing = MonthlyCollectionTarget.objects.filter(month=month_date).first()
        previous_amount = existing.target_amount if existing else None

        target, created = MonthlyCollectionTarget.objects.update_or_create(
            month=month_date,
            defaults={"target_amount": amount, "set_by": tenant_user},
        )

        # Audit trail — every other admin action of this weight (staff
        # creation, password resets, loan approvals) gets logged; setting an
        # org-wide financial target should too, especially so a later
        # "why did the target change mid-month" question has an answer.
        try:
            from tenantaudit.utils import log_audit
            log_audit(
                category="staff",
                action="create" if created else "update",
                user=request.user,
                request=request,
                content_object=target,
                metadata={
                    "month": target.month.strftime("%Y-%m"),
                    "previous_target_amount": str(previous_amount) if previous_amount is not None else None,
                    "new_target_amount": str(amount),
                    "set_by": getattr(request.user, "email", "?"),
                },
            )
        except Exception:
            pass  # audit logging must never block the actual target update

        officer_count = get_active_loan_officer_count()
        individual_target = get_individual_target(month_date)

        # Notify every active loan officer of their new/updated target —
        # best-effort, non-blocking, mirrors staff_credentials' pattern.
        try:
            _notify_officers_of_new_target(month_date, amount, officer_count, individual_target)
        except Exception:
            pass

        return Response({
            "month": target.month.strftime("%Y-%m"),
            "org_target_amount": target.target_amount,
            "active_loan_officer_count": officer_count,
            "individual_target_amount": individual_target,
        }, status=status.HTTP_200_OK)


def _notify_officers_of_new_target(month_date, org_target_amount, officer_count, individual_target_amount, only=None):
    from tenant_accounts.models.tenant_user import TenantUser
    from notifications.services.dispatcher import NotificationDispatcher
    from notifications.services.sms_signature import get_brand_signature
    from settings.models.organization_profile import OrganizationProfile

    profile = OrganizationProfile.objects.filter(id=1).first()
    organization_name = (profile.trading_name or profile.organization_name) if profile else settings.PLATFORM_NAME
    month_label = month_date.strftime("%B %Y")
    brand_signature = get_brand_signature()

    plan = get_target_plan(month_date)
    officers = (TenantUser.objects.filter(id=only.id) if only is not None
                else TenantUser.objects.filter(role="loan_officer", is_active=True))
    for officer in officers:
        amount, source = plan["targets"].get(officer.id, (individual_target_amount, "split"))
        if only is None and source == "personal":
            continue  # the org target doesn't change an officer's own target
        recipient = {
            "email": officer.email or None,
            "phone_number": officer.phone_number or None,
            "name": officer.full_name,
        }
        if not recipient["email"] and not recipient["phone_number"]:
            continue
        try:
            NotificationDispatcher().trigger(
                event="collection_target_set",
                recipient=recipient,
                context={
                    "officer_name": officer.first_name,
                    "organization_name": organization_name,
                    "month_label": month_label,
                    "org_target_amount": f"{org_target_amount:,.2f}",
                    "active_loan_officer_count": officer_count,
                    "individual_target_amount": f"{amount:,.2f}",
                    "personal": source == "personal",
                    "brand_signature": brand_signature,
                },
            )
        except Exception:
            continue  # one officer's failed send must never block the rest


def _parse_optional(raw, cast):
    """'' / None -> None; otherwise cast, raising ValueError on junk or negatives."""
    if raw in (None, "", "null"):
        return None
    value = cast(str(raw).replace(",", ""))
    if value < 0:
        raise ValueError
    return value


class OfficerTargetView(APIView):
    """
    GET  /api/v1/staff/officer-target/?officer_id=<tenant user id>&month=YYYY-MM
        The officer's own targets in force that month (blank = on the org split).

    POST /api/v1/staff/officer-target/
        Body: {"officer_id", "month" (YYYY-MM, default this month),
               "collection_target" ("" = use the org split), "new_clients_target" ("" = none)}
        Sets the officer's own targets from that month on (they carry forward
        until changed). Earlier months keep the targets that applied then.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("targets", GET="view", POST="change")]

    def _officer(self, raw):
        from tenant_accounts.models.tenant_user import TenantUser
        if not str(raw or "").isdigit():
            return None
        return TenantUser.objects.filter(id=int(raw)).exclude(role="member").first()

    def get(self, request):
        from staff.services.collection_performance import effective_officer_targets
        officer = self._officer(request.query_params.get("officer_id"))
        if officer is None:
            return Response({"officer_id": "Pick a staff member."}, status=status.HTTP_400_BAD_REQUEST)
        month_date = parse_month_param(request.query_params.get("month"), tenant_localdate())
        row = effective_officer_targets(month_date, [officer.id]).get(officer.id)
        return Response({
            "officer_id": officer.id,
            "month": month_date.strftime("%Y-%m"),
            "collection_target": row.collection_target if row else None,
            "new_clients_target": row.new_clients_target if row else None,
            "from_month": row.month.strftime("%Y-%m") if row else None,
            "target_amount": get_individual_target(month_date, officer),
        })

    def post(self, request):
        officer = self._officer(request.data.get("officer_id"))
        if officer is None:
            return Response({"officer_id": "Pick a staff member."}, status=status.HTTP_400_BAD_REQUEST)
        month_date = parse_month_param(request.data.get("month"), tenant_localdate())
        if "collection_target" not in request.data:
            # Not sent (the Loan portfolio method hides it): keep what's stored.
            from staff.services.collection_performance import effective_officer_targets
            row = effective_officer_targets(month_date, [officer.id]).get(officer.id)
            data = {**request.data, "collection_target": row.collection_target if row else None}
        else:
            data = request.data
        try:
            collection = _parse_optional(data.get("collection_target"), Decimal)
        except (InvalidOperation, ValueError, TypeError):
            return Response({"collection_target": "Enter an amount of 0 or more, or leave it blank."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            new_clients = _parse_optional(request.data.get("new_clients_target"), int)
        except (ValueError, TypeError):
            return Response({"new_clients_target": "Enter a whole number, or leave it blank."},
                            status=status.HTTP_400_BAD_REQUEST)

        before = get_individual_target(month_date, officer)
        target, created = OfficerTarget.objects.update_or_create(
            officer=officer, month=month_date,
            defaults={"collection_target": collection, "new_clients_target": new_clients,
                      "set_by": getattr(request.user, "tenant_profile", None)},
        )
        after = get_individual_target(month_date, officer)

        try:
            from tenantaudit.utils import log_audit
            log_audit(
                category="staff", action="create" if created else "update", user=request.user,
                request=request, content_object=target,
                metadata={
                    "officer": officer.full_name, "from_month": month_date.strftime("%Y-%m"),
                    "collection_target": str(collection) if collection is not None else "org split",
                    "new_clients_target": new_clients, "previous_target_amount": str(before),
                    "new_target_amount": str(after),
                },
            )
        except Exception:
            pass  # audit logging must never block the target update

        if after != before:
            try:
                _notify_officers_of_new_target(month_date, get_org_target_for_month(month_date),
                                               get_active_loan_officer_count(), after, only=officer)
            except Exception:
                pass

        plan = get_target_plan(month_date)
        return Response({
            "officer_id": officer.id,
            "month": month_date.strftime("%Y-%m"),
            "collection_target": target.collection_target,
            "new_clients_target": target.new_clients_target,
            "target_amount": after,
            "split_amount": plan["split_amount"],
            "over_allocated": plan["over_allocated"],
        })


class TargetMethodView(APIView):
    """
    GET  /api/v1/staff/target-method/   -> {"target_method": "fixed" | "portfolio", "choices": [...]}
    POST /api/v1/staff/target-method/   {"target_method": "fixed" | "portfolio"}

    How this organisation sets targets (staff.models.TargetSettings). Switching
    deletes nothing: the stored fixed targets come back on switching back.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("targets", GET="view", POST="change")]

    def get(self, request):
        from staff.models.target_settings import TargetSettings
        return Response({
            "target_method": get_target_method(),
            "choices": [{"value": v, "label": l} for v, l in TargetSettings.Method.choices],
        })

    def post(self, request):
        from staff.models.target_settings import TargetSettings
        method = request.data.get("target_method")
        if method not in TargetSettings.Method.values:
            return Response({"target_method": "Choose fixed or portfolio."}, status=status.HTTP_400_BAD_REQUEST)
        previous = get_target_method()
        TargetSettings.objects.update_or_create(
            pk=1, defaults={"target_method": method, "updated_by": getattr(request.user, "tenant_profile", None)},
        )
        if method != previous:
            try:
                from tenantaudit.activity import log_event
                log_event("staff", "update", f"Target method changed from {previous} to {method}")
            except Exception:
                pass  # audit logging must never block the change
        return Response({"target_method": method})
