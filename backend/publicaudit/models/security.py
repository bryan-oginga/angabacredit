from django.db import models


class SecurityAlert(models.Model):
    """
    Every SecurityAlertService.alert() call, kept so the admin portal's
    Support desk can show them (they used to exist only as an operator SMS
    and a log line). Public schema: alerts are platform-wide.

    `ip`/`username` are pulled out of the detail text so the Support desk
    can offer "unlock"/"unban" straight from an alert.
    """

    event = models.CharField(max_length=60, db_index=True)
    detail = models.TextField(blank=True, default="")
    ip = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    username = models.CharField(max_length=255, blank=True, default="", db_index=True)
    # True when the SMS was skipped because the same alert fired in the last
    # 15 minutes — still recorded, so the feed shows the real volume.
    suppressed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.event} {self.ip or ''} {self.username}".strip()


class AllowedIP(models.Model):
    """
    Addresses the auto-ban never touches (publicaudit.services.ip_ban), set
    from the Support desk — e.g. a client's office IP that keeps tripping
    lockouts. Adds to the IP_BAN_ALLOWLIST env var; doesn't replace it.
    """

    network = models.CharField(max_length=64, unique=True, help_text="IP or CIDR, e.g. 102.203.209.31 or 41.90.0.0/16")
    note = models.CharField(max_length=255, blank=True, default="")
    created_by = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.network


class DeliveryLog(models.Model):
    """
    Every email and SMS the platform hands to a provider, from any tenant —
    written by SMSService.send_raw / EmailService.send_raw (the lowest
    layer, so direct sends like staff credentials are included). Lets the
    Support desk answer "I didn't get it" without the server logs.

    Never stores the message body: credentials and codes go out this way.
    `preview` is a redacted opening (codes/passwords/digits masked).

    "accepted" means the provider took it — none of our providers send
    delivery receipts back, so it is not proof the phone got it.
    """

    class Channel(models.TextChoices):
        SMS = "sms", "SMS"
        EMAIL = "email", "Email"

    class Status(models.TextChoices):
        ACCEPTED = "accepted", "Accepted by provider"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Not sent (dev)"

    channel = models.CharField(max_length=5, choices=Channel.choices, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, db_index=True)
    schema_name = models.CharField(max_length=63, blank=True, default="", db_index=True)
    recipient = models.CharField(max_length=255, db_index=True)
    subject = models.CharField(max_length=255, blank=True, default="")
    preview = models.CharField(max_length=160, blank=True, default="")
    provider = models.CharField(max_length=40, blank=True, default="")
    sender = models.CharField(max_length=255, blank=True, default="")
    provider_ref = models.CharField(max_length=120, blank=True, default="")
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.channel} {self.status} {self.recipient}"
