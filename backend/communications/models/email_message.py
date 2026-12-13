import secrets

from django.conf import settings
from django.db import models


def _reply_token():
    return secrets.token_urlsafe(12).replace("-", "x").replace("_", "y")


class EmailMessage(models.Model):
    """
    One email in an admin ↔ lead/client conversation (public schema).

    Outbound: written in the admin portal, sent through Brevo from
    CONVERSATION_FROM_EMAIL with Reply-To reply+<reply_token>@<inbound
    domain>; Brevo's event webhook moves `status` along (delivered →
    opened → clicked, or bounced/spam). Inbound: a reply caught by Brevo
    Inbound Parsing, matched back to the conversation by that token.
    See communications/services/conversation_service.py.
    """

    class Direction(models.TextChoices):
        OUT = "out", "Sent"
        IN = "in", "Received"

    class Status(models.TextChoices):
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        DELIVERED = "delivered", "Delivered"
        OPENED = "opened", "Opened"
        CLICKED = "clicked", "Clicked"
        BOUNCED = "bounced", "Bounced"
        SPAM = "spam", "Marked as spam"
        FAILED = "failed", "Failed"
        RECEIVED = "received", "Received"

    lead = models.ForeignKey("leads.Lead", on_delete=models.CASCADE, null=True, blank=True,
                             related_name="emails")
    client = models.ForeignKey("clients.Client", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="conversation_emails")
    direction = models.CharField(max_length=3, choices=Direction.choices, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, db_index=True)

    from_email = models.CharField(max_length=255)
    from_name = models.CharField(max_length=255, blank=True)
    to_email = models.CharField(max_length=255, db_index=True)
    subject = models.CharField(max_length=255, blank=True)
    body_text = models.TextField(blank=True)
    # Outbound only (we built it). Inbound HTML is never stored: it's untrusted.
    body_html = models.TextField(blank=True)

    # Outbound: Brevo's message id ("<...@smtp-relay.mailin.fr>") and the token
    # in our Reply-To. Inbound: the reply's own Message-ID.
    message_id = models.CharField(max_length=255, blank=True, db_index=True)
    reply_token = models.CharField(max_length=32, blank=True, db_index=True, default=_reply_token)
    in_reply_to = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="replies")

    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="+")
    template_key = models.CharField(max_length=40, blank=True)
    error = models.TextField(blank=True)

    delivered_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)      # first open
    last_opened_at = models.DateTimeField(null=True, blank=True)
    open_count = models.PositiveIntegerField(default=0)
    clicked_at = models.DateTimeField(null=True, blank=True)
    bounced_at = models.DateTimeField(null=True, blank=True)
    attachment_count = models.PositiveSmallIntegerField(default=0)

    # Inbound: has an admin seen it yet (drives the Inbox unread count).
    read_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["lead", "created_at"]),
            models.Index(fields=["direction", "read_at"]),
        ]

    def __str__(self):
        arrow = "→" if self.direction == self.Direction.OUT else "←"
        return f"{arrow} {self.to_email if self.direction == 'out' else self.from_email}: {self.subject}"
