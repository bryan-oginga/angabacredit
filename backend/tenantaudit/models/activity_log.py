"""
ActivityLog — the plain-language "who did what, when" trail a business admin
or auditor reads (Audit Trail → Activity Log, and the History card on a
client or loan).

Rows are written by tenantaudit.activity (model signals with before/after
values, plus explicit events: logins, loan events, reconciliation, exports)
and are append-only: no edits, no deletes, not even from the admin.

Unlike TenantAuditLog (one technical row per HTTP request), every row here
is a business event a person would recognise.
"""
from django.db import models


class ImmutableQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("Activity log entries can't be changed.")

    def delete(self):
        raise PermissionError("Activity log entries can't be deleted.")


class ActivityLog(models.Model):
    class Area(models.TextChoices):
        CLIENT = "client", "Clients"
        LOAN = "loan", "Loans"
        PRODUCT = "product", "Loan products"
        STAFF = "staff", "Staff"
        BRANCH = "branch", "Branches"
        SETTINGS = "settings", "Settings"
        INTEGRATION = "integration", "Integrations"
        ACCOUNTING = "accounting", "Accounting"
        RECONCILIATION = "reconciliation", "Reconciliation"
        ACCESS = "access", "Logins"
        EXPORT = "export", "Exports"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    # Who — stored as a snapshot (not a foreign key) so the trail survives
    # the person being renamed or removed, and can never cascade away.
    actor_id = models.IntegerField(null=True, blank=True, db_index=True, help_text="TenantUser id; empty = system")
    actor_name = models.CharField(max_length=150)
    actor_role = models.CharField(max_length=50, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    # What
    area = models.CharField(max_length=20, choices=Area.choices, db_index=True)
    action = models.CharField(max_length=40)
    summary = models.TextField()
    changes = models.JSONField(default=list, blank=True, help_text="[{field, label, old, new}]")

    # On which record — for "everything that happened to this client / loan".
    object_type = models.CharField(max_length=60, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    object_label = models.CharField(max_length=255, blank=True)
    member_id = models.IntegerField(null=True, blank=True, db_index=True)
    loan_id = models.IntegerField(null=True, blank=True, db_index=True)

    objects = ImmutableQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["area", "-created_at"])]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError("Activity log entries can't be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Activity log entries can't be deleted.")

    def __str__(self):
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {self.actor_name}: {self.summary}"
