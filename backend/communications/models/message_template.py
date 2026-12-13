from django.conf import settings
from django.db import models


class MessageTemplate(models.Model):
    """
    Admin-editable platform → tenant communication template. Lives in the
    public schema (shared app) since it's edited from the platform admin
    portal and applies across all tenants.

    `event_key` doubles as the NotificationDispatcher event name for
    system-triggered templates (e.g. "trial_expiring_soon", matching
    notifications.template_map). The dispatcher's template loader checks
    here FIRST and falls back to the file-based template in template_map.py
    when no active row exists for that key — so editing a row here takes
    effect immediately, with no deploy required.

    Ad-hoc templates created purely for manual/campaign sends (not tied to
    an automated trigger) use a free-form event_key and is_automated=False.
    """

    event_key = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)

    default_subject = models.CharField(max_length=200, blank=True)
    email_body = models.TextField(
        blank=True,
        help_text="Django template syntax, e.g. {{ contact_name }}. Rendered as the email body.",
    )
    sms_body = models.CharField(max_length=480, blank=True)

    merge_fields = models.JSONField(
        default=list, blank=True,
        help_text="Merge fields available to this template, e.g. ['tenant_name', 'contact_name'].",
    )

    is_automated = models.BooleanField(
        default=False,
        help_text="True for templates wired to a system trigger (trial expiring, reactivation, etc). "
                   "False for ad-hoc templates only ever used via manual/campaign send.",
    )
    is_active = models.BooleanField(default=True)

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.event_key})"
