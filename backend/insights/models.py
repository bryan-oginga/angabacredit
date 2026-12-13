import os
import uuid

from django.db import models, connection

from lendpoint.storage_paths import tenant_prefixed_path


def financial_analysis_upload_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "insights", "financial", unique_name)


def identity_analysis_upload_path(instance, filename):
    schema = connection.schema_name
    ext = os.path.splitext(filename)[1]
    unique_name = f"{uuid.uuid4()}{ext}"
    return tenant_prefixed_path(schema, "insights", "identity", unique_name)


class FinancialAnalysis(models.Model):
    """Stores M-Pesa/bank statement analysis results per tenant member."""

    # Optional link to a member (nullable — can be run ad-hoc)
    member_id    = models.IntegerField(null=True, blank=True, db_index=True)
    mobile_number = models.CharField(max_length=50, null=True, blank=True)
    period_start = models.DateField(null=True, blank=True)
    period_end   = models.DateField(null=True, blank=True)
    task_id = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    document      = models.FileField(upload_to=financial_analysis_upload_path, null=True, blank=True)
    raw_text      = models.TextField(null=True, blank=True)
    transactions  = models.JSONField(null=True, blank=True)

    # Deterministic score from CreditScoreService
    credit_score  = models.IntegerField(null=True, blank=True)
    decision      = models.CharField(max_length=50, null=True, blank=True)

    # Full Claude response stored for audit/caching
    ai_result     = models.JSONField(null=True, blank=True)

    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Financial Analysis"
        verbose_name_plural = "Financial Analyses"

    def __str__(self):
        return f"FinancialAnalysis #{self.id} — score={self.credit_score}"


class IdentityAnalysis(models.Model):
    """Stores ID document authenticity analysis results per tenant."""

    member_id     = models.IntegerField(null=True, blank=True, db_index=True)
    document      = models.FileField(upload_to=identity_analysis_upload_path, null=True, blank=True)

    # Claude response
    ai_result     = models.JSONField(null=True, blank=True)
    is_tampered   = models.BooleanField(null=True, blank=True)
    authenticity_score = models.IntegerField(null=True, blank=True)

    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Identity Analysis"
        verbose_name_plural = "Identity Analyses"

    def __str__(self):
        return f"IdentityAnalysis #{self.id} — tampered={self.is_tampered}"
