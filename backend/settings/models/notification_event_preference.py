from django.db import models


class NotificationEventPreference(models.Model):
    """
    Per-tenant, per-event Email/SMS preference and optional custom template.
    One row per event_key (unlike the singleton NotificationPreferences) —
    created lazily via for_event() the first time a tenant touches that
    event's settings, or the first time the dispatcher checks it.

    email_enabled/sms_enabled are ANDed with the tenant-wide master switches
    on NotificationPreferences by NotificationDispatcher._channel_flags() —
    either one being off suppresses that channel for this event.

    use_custom_email/use_custom_sms opt into the custom_* fields below
    instead of the file-based template in notifications/template_map.py.
    Each channel is independent — a tenant can customize just the SMS
    wording for an event and keep the default email, or vice versa.

    Lives in TENANT schema (settings app is a tenant app).
    """

    event_key = models.SlugField(max_length=64, unique=True)

    email_enabled = models.BooleanField(default=True)
    sms_enabled = models.BooleanField(default=True)

    use_custom_email = models.BooleanField(default=False)
    custom_email_subject = models.CharField(max_length=200, blank=True)
    custom_email_body = models.TextField(
        blank=True,
        help_text="Django template syntax, e.g. {{ first_name }}. Rendered as the email body.",
    )

    use_custom_sms = models.BooleanField(default=False)
    custom_sms_body = models.CharField(max_length=480, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Notification Event Preference"
        verbose_name_plural = "Notification Event Preferences"

    def __str__(self):
        return self.event_key

    # An event split off from an older one starts with that one's switches, so
    # an organization that turned the older message off isn't surprised by the new one.
    STARTS_AS = {"loan_topup": "loan_disbursement"}

    @classmethod
    def for_event(cls, event_key):
        """Get or create the single preference row for this event key."""
        defaults = {}
        if event_key in cls.STARTS_AS and not cls.objects.filter(event_key=event_key).exists():
            source = cls.objects.filter(event_key=cls.STARTS_AS[event_key]).first()
            if source:
                defaults = {"email_enabled": source.email_enabled, "sms_enabled": source.sms_enabled}
        obj, _ = cls.objects.get_or_create(event_key=event_key, defaults=defaults)
        return obj
