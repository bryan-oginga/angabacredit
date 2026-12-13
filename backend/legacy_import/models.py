"""
Bookkeeping for migrations from another lending system (Loandisk first).

ImportBatch          one run of a migration (dry run or live), with the files it read
SourceRecord         the verbatim source row behind every imported object — the
                     "original record" staff can always fall back to, and the
                     key that makes re-running a migration safe
ImportedAuditEntry   the old system's activity log, kept read-only and apart
                     from our own audit trail
"""
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class ImportBatch(models.Model):

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        DONE    = "done",    "Done"
        FAILED  = "failed",  "Failed"

    source       = models.CharField(max_length=30)                 # "loandisk"
    dry_run      = models.BooleanField(default=True)
    status       = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    performed_by = models.CharField(max_length=150, blank=True, default="")
    # [{"name": ..., "sha256": ..., "rows": ...}] — what was read, for the sign-off trail.
    files        = models.JSONField(default=list, blank=True)
    summary      = models.JSONField(default=dict, blank=True)
    # [{"level", "entity", "ref", "message"}] — every problem found, for the report.
    issues       = models.JSONField(default=list, blank=True)
    # Reconciliation result: {"checks": n, "mismatches": [...], ...}
    reconciliation = models.JSONField(default=dict, blank=True)
    error        = models.TextField(blank=True, default="")
    started_at   = models.DateTimeField(auto_now_add=True)
    finished_at  = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.source} {'dry run' if self.dry_run else 'import'} #{self.pk}"


class SourceRecord(models.Model):

    class Entity(models.TextChoices):
        BORROWER     = "borrower",     "Borrower"
        LOAN         = "loan",         "Loan"
        SCHEDULE_ROW = "schedule_row", "Schedule row"
        REPAYMENT    = "repayment",    "Repayment"
        GUARANTOR    = "guarantor",    "Guarantor"
        COLLATERAL   = "collateral",   "Collateral"
        COMMENT      = "comment",      "Comment"

    batch        = models.ForeignKey(ImportBatch, on_delete=models.SET_NULL, null=True, related_name="records")
    source       = models.CharField(max_length=30)
    entity       = models.CharField(max_length=20, choices=Entity.choices)
    # The source system's id, or a composite key where it exports none
    # (e.g. repayment "1000001|2026-09-24|43403.49|1").
    external_ref = models.CharField(max_length=200)

    content_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True, blank=True)
    object_id    = models.CharField(max_length=50, blank=True, default="")
    target       = GenericForeignKey("content_type", "object_id")

    source_file = models.CharField(max_length=255, blank=True, default="")
    source_row  = models.PositiveIntegerField(null=True, blank=True)
    # Every column exactly as exported (text), keyed by the source header.
    data        = models.JSONField(default=dict)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "entity", "external_ref"], name="sourcerecord_unique_ref"),
        ]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return f"{self.source} {self.entity} {self.external_ref}"


class ImportedAuditEntry(models.Model):
    batch       = models.ForeignKey(ImportBatch, on_delete=models.SET_NULL, null=True, related_name="audit_entries")
    source      = models.CharField(max_length=30)
    occurred_at = models.DateTimeField(db_index=True)
    branch_name = models.CharField(max_length=150, blank=True, default="")
    staff_name  = models.CharField(max_length=150, blank=True, default="")
    category    = models.CharField(max_length=100, blank=True, default="")
    message     = models.TextField()
    action      = models.CharField(max_length=100, blank=True, default="")
    ip          = models.CharField(max_length=64, blank=True, default="")
    loan        = models.ForeignKey(
        "loans.LoanApplication", on_delete=models.SET_NULL, null=True, blank=True, related_name="imported_audit",
    )
    member      = models.ForeignKey(
        "members.Member", on_delete=models.SET_NULL, null=True, blank=True, related_name="imported_audit",
    )
    # sha256 of (source, time, staff, category, message): re-imports skip what's already here.
    fingerprint = models.CharField(max_length=64, unique=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]

    def __str__(self):
        return f"{self.occurred_at:%Y-%m-%d %H:%M} {self.category}: {self.message[:60]}"
