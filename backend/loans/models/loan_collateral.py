from django.db import models

from .loan_application import LoanApplication


class LoanCollateral(models.Model):
    """
    An asset securing a loan — a vehicle (logbook loans), land (title-deed
    loans), an electronic item — with the details a lender needs to identify
    it, what it's worth and who holds the original documents.
    Files (logbook scan, title deed) are LoanDocuments linked to it.
    (members.CollateralPhoto stays for KYC photos on the client profile.)
    """

    class Type(models.TextChoices):
        VEHICLE     = "vehicle",     "Vehicle"
        LAND        = "land",        "Land / property"
        ELECTRONICS = "electronics", "Electronics"
        HOUSEHOLD   = "household",   "Household items"
        BUSINESS    = "business",    "Business asset"
        OTHER       = "other",       "Other"

    class Custody(models.TextChoices):
        WITH_BORROWER = "with_borrower", "With the borrower"
        HELD          = "held",          "Held by us"
        RELEASED      = "released",      "Released to the borrower"
        REPOSSESSED   = "repossessed",   "Repossessed (held for sale)"
        SOLD          = "sold",          "Sold"

    loan = models.ForeignKey(LoanApplication, on_delete=models.CASCADE, related_name="collateral")
    # A loans.CollateralType key — the built-ins above or one the lender added.
    type = models.CharField(max_length=20, default=Type.OTHER)
    # The product's item type (TV, Laptop…). Blank = the loan's own (LoanApplication.product_category).
    category = models.ForeignKey("loans.LoanProductCategory", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="collateral_items")
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    condition   = models.CharField(max_length=50, blank=True, default="")

    # What it's worth: new, second-hand now (the valuation), and the forced-sale
    # value the lender lends against (often ~30% — typed in, not calculated).
    value_new      = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    valuation      = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                         help_text="Second-hand (current) value.")
    forced_sale_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    valuation_date = models.DateField(null=True, blank=True)

    custody       = models.CharField(max_length=20, choices=Custody.choices, default=Custody.HELD)
    custody_since = models.DateField(null=True, blank=True)
    released_on   = models.DateField(null=True, blank=True)

    # Identification — whichever apply to the type.
    registration_number = models.CharField(max_length=50, blank=True, default="")   # vehicle reg
    logbook_number      = models.CharField(max_length=50, blank=True, default="")
    chassis_number      = models.CharField(max_length=50, blank=True, default="")
    serial_number       = models.CharField(max_length=100, blank=True, default="")  # serial / IMEI / title no.
    make_model          = models.CharField(max_length=100, blank=True, default="")
    model_number        = models.CharField(max_length=100, blank=True, default="")
    colour              = models.CharField(max_length=30, blank=True, default="")
    year_of_manufacture = models.PositiveIntegerField(null=True, blank=True)
    mileage             = models.PositiveIntegerField(null=True, blank=True)
    engine_number       = models.CharField(max_length=50, blank=True, default="")
    location            = models.CharField(max_length=255, blank=True, default="")
    # Where the item is kept, as a map pin (see Member.home_latitude).
    latitude            = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude           = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    insurance_expiry = models.DateField(null=True, blank=True)
    tracker_expiry   = models.DateField(null=True, blank=True)
    # Values of the lender's custom collateral fields (loans.CustomField, entity=collateral), by key.
    custom_fields    = models.JSONField(default=dict, blank=True)

    # What the item would sell for now (checked at repossession), so a sale or
    # buy-back far below it is caught (loans.services.collateral_sale.FAIR_SHARE).
    market_value        = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    market_value_on     = models.DateField(null=True, blank=True)
    market_value_source = models.CharField(max_length=200, blank=True, default="",
                                           help_text="Valuer, dealer quote, online listings…")
    sale_below_market_reason = models.TextField(blank=True, default="")

    # Sold after default (loans.services.collateral_sale).
    sold_on         = models.DateField(null=True, blank=True)
    sale_price      = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    sale_costs      = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                          help_text="Auctioneer, storage, transport… taken off the price.")
    buyer_name      = models.CharField(max_length=150, blank=True, default="")
    buyer_phone     = models.CharField(max_length=30, blank=True, default="")
    sale_reference  = models.CharField(max_length=100, blank=True, default="")
    sale_applied    = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                          help_text="Proceeds applied to the loan.")
    sale_surplus    = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                          help_text="Proceeds beyond the loan balance — owed to the client.")
    sale_shortfall_written_off = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    imported_from = models.CharField(max_length=30, blank=True, default="")
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["loan", "id"]

    def __str__(self):
        return f"{self.name} — {self.loan.application_ref}"

    def get_type_display(self):
        from .collateral_type import CollateralType
        return CollateralType.label_for(self.type)

    @property
    def net_proceeds(self):
        if self.sale_price is None:
            return None
        return self.sale_price - (self.sale_costs or 0)


class CollateralBuyBack(models.Model):
    """
    A client buying back a repossessed item (loans.services.collateral_buyback):
    they pay the loan's balance to date, less an optional waiver of interest,
    fees and penalties. A waiver asked for by someone who isn't an admin waits
    for an admin's approval. The item is released when the loan closes.
    """

    class Status(models.TextChoices):
        PENDING   = "pending",   "Waiting for approval"
        APPROVED  = "approved",  "Approved — waiting for payment"
        PAID      = "paid",      "Paid — item released"
        REJECTED  = "rejected",  "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    OPEN = (Status.PENDING, Status.APPROVED)

    collateral = models.ForeignKey(LoanCollateral, on_delete=models.CASCADE, related_name="buybacks")
    loan       = models.ForeignKey(LoanApplication, on_delete=models.CASCADE, related_name="collateral_buybacks")
    quoted_on  = models.DateField()
    balance    = models.DecimalField(max_digits=14, decimal_places=2, help_text="Balance to date, before the waiver.")
    waiver_type  = models.CharField(max_length=10, default="none", help_text="none / amount / percent")
    waiver_value = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    waiver_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    amount_to_pay = models.DecimalField(max_digits=14, decimal_places=2)
    reason     = models.TextField(blank=True, default="")
    quote      = models.JSONField(default=dict)
    status     = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    settlement = models.ForeignKey("loans.LoanSettlement", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    requested_by = models.CharField(max_length=150, blank=True, default="")
    decided_by   = models.CharField(max_length=150, blank=True, default="")
    decided_at   = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True, default="")
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Buy-back of {self.collateral.name} ({self.get_status_display()})"

