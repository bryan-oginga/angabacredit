from django.db import models


class CollateralType(models.Model):
    """
    A kind of collateral the lender takes — the built-in ones (vehicle, land,
    electronics…) plus any the lender adds ("Livestock", "Shares", "Motorbike").

    One list drives every collateral form: Register Client, the client profile,
    loan collateral and the product's collateral rule. Each type shows the
    standard fields (name, serial no., value when new, second-hand value,
    forced-sale value, status), its built-in fields (loans.services.custom_fields.
    COLLATERAL_CORE — vehicles get registration, logbook, chassis…) and the
    lender's own fields for it (loans.CustomField, entity=collateral,
    collateral_type=key).
    """

    # Built-in types — key, label. The keys are stored on LoanCollateral.type,
    # LoanProduct.collateral_type, members.MemberCollateral.type.
    BUILTIN = [
        ("vehicle",     "Vehicle (logbook)"),
        ("land",        "Land / title deed"),
        ("electronics", "Electronics"),
        ("household",   "Household items"),
        ("business",    "Business asset"),
        ("other",       "Other"),
    ]
    KEY_MAX = 20   # LoanCollateral.type / LoanProduct.collateral_type / CustomField.collateral_type are 20 long

    key        = models.SlugField(max_length=KEY_MAX, unique=True)
    label      = models.CharField(max_length=60)
    is_builtin = models.BooleanField(default=False)
    is_active  = models.BooleanField(default=True, help_text="Hidden types stay on old records but can't be picked.")
    order      = models.PositiveIntegerField(default=0)
    # Worked out from the second-hand value (LoanCollateral.valuation) when set:
    # forced-sale value (e.g. 30%) when staff leave it blank, and the most the lender
    # will lend against the item (e.g. 60%).
    forced_sale_pct = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    lending_pct     = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    @classmethod
    def percentages(cls):
        """{key: (forced_sale_pct, lending_pct)} for every type."""
        return {t.key: (t.forced_sale_pct, t.lending_pct)
                for t in cls.objects.only("key", "forced_sale_pct", "lending_pct")}

    def __str__(self):
        return self.label

    @classmethod
    def ensure_builtin(cls):
        """Create any missing built-in type (new tenants get them from the migration too)."""
        have = set(cls.objects.values_list("key", flat=True))
        missing = [cls(key=k, label=l, is_builtin=True, order=i)
                   for i, (k, l) in enumerate(cls.BUILTIN) if k not in have]
        if missing:
            cls.objects.bulk_create(missing, ignore_conflicts=True)

    @classmethod
    def label_for(cls, key):
        if not key:
            return ""
        row = cls.objects.filter(key=key).values_list("label", flat=True).first()
        return row or dict(cls.BUILTIN).get(key) or key.replace("_", " ").title()

    @classmethod
    def labels(cls):
        return {**dict(cls.BUILTIN), **dict(cls.objects.values_list("key", "label"))}

    @classmethod
    def valid_key(cls, key, *, allow_inactive=False):
        qs = cls.objects.filter(key=key)
        if not allow_inactive:
            qs = qs.filter(is_active=True)
        return qs.exists() or (key in dict(cls.BUILTIN) and not cls.objects.filter(key=key).exists())
