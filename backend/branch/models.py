from django.db import models


class Branch(models.Model):
    """
    A physical/operational branch within a tenant. Only meaningful for
    plans with the 'multi_branch' feature enabled (Microfinance Plus/
    Enterprise) — base Microfinance tenants operate with a single implicit
    branch and never need to create one of these.
    """

    name = models.CharField(max_length=150)
    code = models.CharField(max_length=20, unique=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "branches"
        verbose_name = "Branch"
        verbose_name_plural = "Branches"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"
