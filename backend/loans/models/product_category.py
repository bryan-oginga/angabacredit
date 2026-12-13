from django.db import models
from django.db.models.functions import Lower

from .loan_product import LoanProduct


class LoanProductCategory(models.Model):
    """
    An item type under one loan product: TV, Laptop, Tablet, Phone under
    "Electronics loan" — so a lender keeps one product instead of a TV loan,
    a laptop loan, a woofer loan…

    The applicant picks one when applying (required once the product has any),
    and each type can have its own application fields: a custom field limited
    to some types (CustomField.categories) only shows for those. A field with
    no types of this product shows for every type.

    Terms, fees and limits stay on the product; the type only labels the loan
    and decides which fields it asks for.
    """

    product    = models.ForeignKey(LoanProduct, on_delete=models.CASCADE, related_name="categories")
    name       = models.CharField(max_length=60)
    order      = models.PositiveIntegerField(default=0)
    is_active  = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product", "order", "id"]
        verbose_name = "Loan product item type"
        constraints = [
            models.UniqueConstraint("product", Lower("name"), name="loanproductcategory_unique_name"),
        ]

    def __str__(self):
        return f"{self.product.name} · {self.name}"

    def as_dict(self):
        return {"id": self.pk, "name": self.name, "order": self.order, "is_active": self.is_active}
