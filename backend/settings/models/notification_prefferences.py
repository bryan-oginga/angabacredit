from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
import logging

logger = logging.getLogger(__name__)


# notifications/models/notification_preferences.py

class NotificationPreferences(models.Model):
    """
    Tenant-level toggles for event-driven notifications.
    One row per tenant. Created automatically on tenant setup.
    Lives in TENANT schema.
    """

    # ── Channels ──────────────────────────────────────────────────────
    email_enabled = models.BooleanField(
        default=True,
        help_text="Master switch — disables all email notifications for this tenant",
    )
    sms_enabled = models.BooleanField(
        default=True,
        help_text="Master switch — disables all SMS notifications for this tenant",
    )

    # ── Event-driven triggers ─────────────────────────────────────────
    # These fire immediately when the event occurs, not on a schedule

    notify_on_transaction = models.BooleanField(
        default=True,
        help_text="Send SMS/email when a deposit or withdrawal is made",
    )
    notify_on_loan_approval = models.BooleanField(
        default=True,
        help_text="Send SMS/email when a loan is approved or disbursed",
    )
    notify_on_loan_rejection = models.BooleanField(
        default=True,
        help_text="Notify client when their loan application is rejected",
    )

    # ── Client app sign-in code ───────────────────────────────────────
    # The SMS code clients enter in the app (accounts.services.pin_login_service).
    # On: asked on a new phone, and again after `client_login_code_after_days`
    # without signing in on that phone; short breaks are PIN only.
    # Off: phone number + PIN only, no code — weaker (a client's PIN can be
    # tried from any phone, limited by the 3-tries lockout). Forgot PIN always
    # needs a code.
    client_login_code_required = models.BooleanField(
        default=True,
        help_text="Ask clients for an SMS code when they sign in to the app on a new phone or after a long break",
    )
    client_login_code_after_days = models.PositiveSmallIntegerField(
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
        help_text="Days without signing in on a phone before the code is asked again",
    )

    # ── Welcome email ─────────────────────────────────────────────────
    # Intentionally NOT a simple bool toggle.
    # Welcome email always fires on approval — this controls the content mode.
    welcome_email_mode = models.CharField(
        max_length=20,
        choices=[
            ("full",    "Full onboarding email with portal link"),
            ("simple",  "Simple welcome message only"),
        ],
        default="full",
        help_text="Welcome emails always send on client approval. This controls the template used.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Notification Preferences"
        verbose_name_plural = "Notification Preferences"

    @classmethod
    def for_tenant(cls):
        """Get or create the single preferences row for the current tenant."""
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj