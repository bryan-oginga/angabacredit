from django.db import models


class PlatformSMSUsage(models.Model):
    """
    SMS units a client sent on LendPoint's own SMS account in one period —
    "trial" for the whole trial, "YYYY-MM" for each month once paying.
    Clients with their own SMS gateway never get a row.
    """
    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE, related_name="platform_sms_usage")
    period = models.CharField(max_length=10)
    units = models.PositiveIntegerField(default=0)
    free_units = models.PositiveIntegerField(
        default=0, help_text="Units never billed, e.g. sent before SMS billing began (billing.sms_billing).")
    warned_at = models.DateTimeField(null=True, blank=True, help_text="80% warning sent.")
    limit_reached_at = models.DateTimeField(null=True, blank=True, help_text="Limit-reached notice sent.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "clients_platform_sms_usage"
        constraints = [models.UniqueConstraint(fields=["client", "period"], name="platform_sms_usage_once_per_period")]

    def __str__(self):
        return f"{self.client_id} {self.period}: {self.units}"
