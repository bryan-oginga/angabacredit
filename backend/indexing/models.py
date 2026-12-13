from django.db import models


class PublicMemberIndex(models.Model):
    
    phone_number = models.CharField(
        max_length=15,
        db_index=True,
        help_text="Maps to one or more tenants — see Meta.constraints. "
                   "The same phone can have independent memberships in "
                   "different tenants; USSD routing disambiguates via a menu "
                   "when more than one active match exists (ussd/views.py)."
    )
    
    tenant_schema = models.CharField(
        max_length=100,
        db_index=True,
    )
    
    client = models.ForeignKey(
        'clients.Client',
        on_delete=models.CASCADE,
        related_name='phone_indices',
    )
    
    user_role = models.CharField(
        max_length=30,        # ← was 20, "branch_manager" is 14 chars, fine,
        choices=[             #   but "business_admin" is 14 — match TenantUser.ROLE_CHOICES
            ("business_admin",  "Business Admin"),
            ("credit_admin",    "Credit Admin"),
            ("branch_manager",  "Branch Manager"),
            ("loan_officer",    "Loan Officer"),
            ("agent",           "Field Agent"),
            ("auditor",         "Auditor"),
            ("investor",        "Investor"),
            ("member",          "Member"),
        ],
        default="member",
    )
    
    is_active  = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tenant_index"
        indexes = [
            models.Index(fields=["phone_number", "is_active"], name="idx_phone_active"),
            models.Index(fields=["tenant_schema"],              name="idx_tenant_schema"),
            models.Index(fields=["client"],                     name="idx_client"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["phone_number", "tenant_schema"],
                name="tenant_index_phone_per_tenant",
            ),
        ]
    

    def __str__(self):
        return f"{self.phone_number} → {self.tenant_schema}"