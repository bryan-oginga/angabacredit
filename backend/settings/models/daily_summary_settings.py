from django.db import models


class DailySummarySettings(models.Model):
    """
    Report emails (reports.services.daily_summary), one row per tenant (id=1),
    sent at send_hour (tenant local time) to every address in `recipients`:
      daily    yesterday                  every day        (enabled)
      weekly   last Monday–Sunday         every Monday     (weekly_enabled)
      monthly  last calendar month        on the 1st       (monthly_enabled)
    """
    enabled = models.BooleanField(default=False, help_text="Daily report.")
    weekly_enabled = models.BooleanField(default=False)
    monthly_enabled = models.BooleanField(default=False)
    recipients = models.TextField(blank=True, default="", help_text="Email addresses, one per line or comma-separated.")
    send_hour = models.PositiveSmallIntegerField(default=7, help_text="Local hour to send (0-23).")
    last_sent_on = models.DateField(null=True, blank=True)
    last_weekly_sent_on = models.DateField(null=True, blank=True)
    last_monthly_sent_on = models.DateField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "settings"

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def recipient_list(self):
        import re
        seen, out = set(), []
        for raw in re.split(r"[\s,;]+", self.recipients or ""):
            email = raw.strip().lower()
            if email and email not in seen:
                seen.add(email)
                out.append(email)
        return out
