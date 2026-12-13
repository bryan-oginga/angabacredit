from django.db import models

from .loan_product import LoanProduct


class CustomField(models.Model):
    """
    A field the lender adds to loans, collateral, clients or guarantors —
    "School", "Admission no.", "Logbook no.", "Employer"… (Loandisk calls
    these Custom Fields). Values live in the record's own `custom_fields`
    JSON (Member.extra_fields for clients), keyed by `key`.

    Unlike Loandisk, a loan / collateral field can be limited to some products
    (blank = every product), so school-fees fields only appear on school-fees
    loans. Collateral fields can also be limited to one collateral type.
    """

    class Entity(models.TextChoices):
        LOAN       = "loan",       "Loan"
        COLLATERAL = "collateral", "Collateral"
        CLIENT     = "client",     "Client"
        GUARANTOR  = "guarantor",  "Guarantor"

    class FieldType(models.TextChoices):
        TEXT     = "text",     "Text"
        TEXTAREA = "textarea", "Long text"
        NUMBER   = "number",   "Whole number"
        DECIMAL  = "decimal",  "Number with decimals"
        MONEY    = "money",    "Amount"
        DATE     = "date",     "Date"
        MONTH    = "month",    "Month / year"
        DROPDOWN = "dropdown", "Dropdown"
        CHECKBOX = "checkbox", "Yes / no"
        PHONE    = "phone",    "Phone number"
        LINK     = "link",     "Web link"

    entity     = models.CharField(max_length=12, choices=Entity.choices)
    key        = models.SlugField(max_length=60, help_text="Stable id the value is stored under.")
    label      = models.CharField(max_length=100)
    field_type = models.CharField(max_length=10, choices=FieldType.choices, default=FieldType.TEXT)
    options    = models.JSONField(default=list, blank=True, help_text="Dropdown choices.")
    required   = models.BooleanField(default=False)
    unique     = models.BooleanField(default=False,
                                     help_text="No two open loans may share a value (e.g. a logbook number).")
    help_text  = models.CharField(max_length=200, blank=True, default="")
    order      = models.PositiveIntegerField(default=0)
    is_active  = models.BooleanField(default=True)

    products = models.ManyToManyField(LoanProduct, blank=True, related_name="custom_fields",
                                      help_text="Loan / collateral fields: only on these products (none = all).")
    categories = models.ManyToManyField("loans.LoanProductCategory", blank=True, related_name="custom_fields",
                                        help_text="Only for these item types (none of a product's = all its types).")
    collateral_type = models.CharField(max_length=20, blank=True, default="",
                                       help_text="Collateral fields: only for this type (blank = every type).")

    imported_from = models.CharField(max_length=30, blank=True, default="")
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["entity", "order", "id"]
        constraints = [models.UniqueConstraint(fields=["entity", "key"], name="customfield_unique_key")]

    def __str__(self):
        return f"{self.get_entity_display()}: {self.label}"
