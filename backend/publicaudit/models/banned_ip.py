from django.db import models


class BannedIP(models.Model):
    """
    An IP auto-banned for attacking the platform (publicaudit.services.ip_ban).
    Public schema, so a ban covers every tenant, the API and the admin.
    Enforced by lendpoint.middleware.ip_ban_middleware; lifted with
    `python manage.py unban_ip <ip>`.
    """

    class Reason(models.TextChoices):
        SCANNER = "scanner", "Probed for secrets/exploits"
        REPEATED_LOCKOUT = "repeated_lockout", "Locked out repeatedly"
        USERNAME_SPRAY = "username_spray", "Guessed many usernames"
        SIGNUP_ABUSE = "signup_abuse", "Fake sign-ups (bad emails, scripts)"
        MANUAL = "manual", "Banned by hand"

    ip_address = models.GenericIPAddressField(unique=True)
    reason = models.CharField(max_length=30, choices=Reason.choices)
    detail = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True, help_text="Empty = permanent")
    blocked_requests = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.ip_address} ({self.reason})"
