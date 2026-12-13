from django.db import models

class EmploymentInfo(models.Model):
    member = models.OneToOneField(
        "members.Member",
        on_delete=models.CASCADE,
        related_name="employment"
    )

    employment_type = models.CharField(
        max_length=50,
        choices=[
            ("employed", "Employed"),
            ("self_employed", "Self Employed"),
            ("farmer", "Farmer"),
            ("unemployed", "Unemployed"),
        ]
    )

    employer_name = models.CharField(max_length=150, blank=True)
    monthly_income = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)