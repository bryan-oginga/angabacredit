from django.conf import settings
from django.db import models
from django.utils import timezone


class Lead(models.Model):
    """
    One row per organization that ever signed up (or was added by hand) —
    the platform's sales pipeline. Contact fields are a *snapshot* kept in
    sync with the Client while it exists, so the lead survives the tenant
    being deleted (client is then NULL and tenant_deleted_at is set).
    """

    class Status(models.TextChoices):
        NEW = "new", "New"
        TRIAL = "trial", "On trial"
        CONTACTED = "contacted", "Contacted"
        QUALIFIED = "qualified", "Qualified"
        NOT_READY = "not_ready", "Not ready"
        CONVERTED = "converted", "Converted"
        LOST = "lost", "Lost"

    class Source(models.TextChoices):
        SIGNUP = "signup", "Signup"
        MANUAL = "manual", "Added manually"
        IMPORT = "import", "Imported"

    organization_name = models.CharField(max_length=255, blank=True)
    contact_name = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True, db_index=True)
    phone = models.CharField(max_length=32, blank=True)

    registered_at = models.DateTimeField(default=timezone.now, db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW, db_index=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)
    follow_up_at = models.DateTimeField(null=True, blank=True)

    # Tenant link — NULL for manual leads, and for signups whose tenant was deleted.
    client = models.OneToOneField(
        "clients.Client", on_delete=models.SET_NULL, null=True, blank=True, related_name="lead",
    )
    schema_name = models.CharField(max_length=63, blank=True)
    subdomain = models.CharField(max_length=63, blank=True)
    plan_slug = models.CharField(max_length=20, blank=True)
    tenant_deleted_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-registered_at"]

    def __str__(self):
        return self.organization_name or self.email or f"Lead {self.pk}"

    @property
    def tenant_state(self):
        if self.client_id:
            return "live"
        if self.tenant_deleted_at:
            return "deleted"
        return "none"


class LeadEvent(models.Model):
    """Timeline entry on a lead: a note, a status change, or a system event."""

    class Kind(models.TextChoices):
        NOTE = "note", "Note"
        STATUS = "status", "Status change"
        SYSTEM = "system", "System"

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.NOTE)
    body = models.TextField(blank=True)
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20, blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="lead_events",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
