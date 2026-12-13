"""
Report email settings (admin only): daily, weekly and monthly reports.

    GET   /api/v1/settings/daily-summary/
    PATCH /api/v1/settings/daily-summary/        {enabled, weekly_enabled, monthly_enabled, recipients, send_hour}
    POST  /api/v1/settings/daily-summary/send/   {period: daily|weekly|monthly} — send the last one now
"""
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from settings.models.daily_summary_settings import DailySummarySettings
from tenant_accounts.permissions.staff import IsBusinessAdmin

ADMIN = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]
MAX_RECIPIENTS = 10
TOGGLES = ("enabled", "weekly_enabled", "monthly_enabled")


def _data(cfg):
    return {"enabled": cfg.enabled, "weekly_enabled": cfg.weekly_enabled, "monthly_enabled": cfg.monthly_enabled,
            "recipients": cfg.recipient_list, "send_hour": cfg.send_hour, "last_sent_on": cfg.last_sent_on,
            "last_weekly_sent_on": cfg.last_weekly_sent_on, "last_monthly_sent_on": cfg.last_monthly_sent_on}


def _truthy(v):
    return str(v).lower() in ("1", "true", "yes", "on")


class DailySummaryView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        return Response(_data(DailySummarySettings.get()))

    def patch(self, request):
        cfg = DailySummarySettings.get()
        errors = {}
        if "recipients" in request.data:
            raw = request.data["recipients"]
            text = "\n".join(raw) if isinstance(raw, (list, tuple)) else str(raw or "")
            probe = DailySummarySettings(recipients=text)
            bad = []
            for email in probe.recipient_list:
                try:
                    validate_email(email)
                except ValidationError:
                    bad.append(email)
            if bad:
                errors["recipients"] = f"Not an email address: {', '.join(bad)}"
            elif len(probe.recipient_list) > MAX_RECIPIENTS:
                errors["recipients"] = f"Up to {MAX_RECIPIENTS} addresses."
            else:
                cfg.recipients = "\n".join(probe.recipient_list)
        if "send_hour" in request.data:
            try:
                hour = int(request.data["send_hour"])
                if not 0 <= hour <= 23:
                    raise ValueError
                cfg.send_hour = hour
            except (TypeError, ValueError):
                errors["send_hour"] = "Choose an hour from 0 to 23."
        for key in TOGGLES:
            if key in request.data:
                setattr(cfg, key, _truthy(request.data[key]))
        if any(getattr(cfg, k) for k in TOGGLES) and not cfg.recipient_list and "recipients" not in errors:
            errors["recipients"] = "Add at least one email address."
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        cfg.save()
        return Response(_data(cfg))


class DailySummarySendView(APIView):
    permission_classes = ADMIN
    throttle_scope = "staff_write"

    def post(self, request):
        from reports.services.daily_summary import PERIODS, send
        period = request.data.get("period") or "daily"
        if period not in PERIODS:
            return Response({"detail": "Choose daily, weekly or monthly."}, status=status.HTTP_400_BAD_REQUEST)
        cfg = DailySummarySettings.get()
        if not cfg.recipient_list:
            return Response({"detail": "Add at least one email address first."}, status=status.HTTP_400_BAD_REQUEST)
        sent = send(period)
        if not sent:
            return Response({"detail": "The email couldn't be sent. Try again shortly."},
                            status=status.HTTP_502_BAD_GATEWAY)
        return Response({"detail": f"{PERIODS[period]} report sent to {', '.join(sent)}.", "sent_to": sent})
