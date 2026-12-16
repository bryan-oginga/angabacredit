# loan/models.py
from datetime import timedelta

from django.db import models
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator

from loans.services.payee import default_payee_options

# Highest interest rate (%) a product may carry. Lenders quoting annual
# rates on short loans (e.g. 329% p.a. on a one-month loan) go past 100.
MAX_INTEREST_RATE = Decimal("1000")


class LoanProduct(models.Model):
    LOAN_DURATION_CHOICES = [
        (30, '1 Month (30 days)'),   # 4 weekly installments
        (31, '1 Month (31 days)'),
        (56, '2 Months'),   # 8 weekly installments
        (84, '3 Months'),   # 12 weekly installments
        (168, '6 Months'),  # 24 weekly installments
        (14, '2 Weeks'),    # 2 weekly installments
        (7,  '1 Week'),     # 1 installment
    ]

    INSTALLMENT_FREQUENCY = [
        (1,  'Daily'),
        (7,  'Weekly'),
        (14, 'Bi-Weekly'),
        (30, 'Monthly'),
    ]

    class LoanType(models.TextChoices):
        BULLET      = "bullet",      "Bullet (lump sum)"
        INSTALLMENT = "installment", "Installment (scheduled)"

    class DurationUnit(models.TextChoices):
        DAYS           = "days",           "Fixed Days"
        CALENDAR_MONTH = "calendar_month", "Calendar Month (same date next month)"

    class DisbursementType(models.TextChoices):
        NET  = "net",  "Net of Fees"
        FULL = "full", "Full Principal"

    # ── Flexible terms (loans.services.terms_engine) ───────────────────────
    # Every default below reproduces the original behaviour, so products
    # created before these existed work exactly as they always did. A product
    # switches to the flexible rules once repayment_cycle is set.

    class InterestMethod(models.TextChoices):
        DEFAULT                    = "default",                    "Organisation default"
        FLAT                       = "flat",                       "Flat"
        REDUCING_EQUAL_PRINCIPAL   = "reducing_equal_principal",   "Reducing balance (equal principal)"
        REDUCING_EQUAL_INSTALLMENT = "reducing_equal_installment", "Reducing balance (equal installments)"
        INTEREST_ONLY              = "interest_only",              "Interest only (principal at the end)"

    class RatePeriod(models.TextChoices):
        LOAN  = "loan",  "For the whole loan"
        DAY   = "day",   "Per day"
        WEEK  = "week",  "Per week"
        MONTH = "month", "Per month"
        YEAR  = "year",  "Per year"

    class RepaymentCycle(models.TextChoices):
        LEGACY    = "",          "Every N days (installment frequency)"
        DAILY     = "daily",     "Daily"
        WEEKLY    = "weekly",    "Weekly"
        BIWEEKLY  = "biweekly",  "Every 2 weeks"
        MONTHLY   = "monthly",   "Monthly (same date)"
        BIMONTHLY = "bimonthly", "Every 2 months"
        QUARTERLY = "quarterly", "Quarterly"
        LUMP_SUM  = "lump_sum",  "Lump sum at the end"

    class TermUnit(models.TextChoices):
        LEGACY = "",       "Days (original rules)"
        DAYS   = "days",   "Days"
        WEEKS  = "weeks",  "Weeks"
        MONTHS = "months", "Months"
        YEARS  = "years",  "Years"

    # cycle → (days, months) between installments
    CYCLE_STEPS = {
        "daily": (1, 0), "weekly": (7, 0), "biweekly": (14, 0),
        "monthly": (0, 1), "bimonthly": (0, 2), "quarterly": (0, 3),
    }

    name = models.CharField(max_length=200, null=True, blank=True)
    interest_rate = models.DecimalField(
        max_digits=6, decimal_places=2,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(MAX_INTEREST_RATE)],
    )
    loan_duration = models.PositiveIntegerField(
        choices=LOAN_DURATION_CHOICES, default=28,
        help_text=(
            "DAYS unit: literal day count. CALENDAR_MONTH unit: number of calendar "
            "months. Custom values outside the preset list are accepted — the API "
            "serializers expose this as a plain integer, not a restricted choice."
        ),
    )
    duration_unit = models.CharField(
        max_length=20,
        choices=DurationUnit.choices,
        default=DurationUnit.DAYS,
        help_text=(
            "DAYS: due date = disbursement date + loan_duration days. "
            "CALENDAR_MONTH: due date lands on the same day-of-month as disbursement, "
            "loan_duration months later (clamped to the target month's last day when "
            "it's shorter, e.g. Jan 31 + 1 month -> Feb 28/29). Bullet loans only."
        ),
    )
    installment_frequency = models.PositiveIntegerField(choices=INSTALLMENT_FREQUENCY, default=7)
    installments = models.PositiveIntegerField(
        help_text="Exact number of repayment installments. Derived from duration/frequency.",
        default=4,
    )
    loan_type = models.CharField(
        max_length=20,
        choices=LoanType.choices,
        default=LoanType.INSTALLMENT,
    )
    description = models.TextField(blank=True, null=True)
    max_amount = models.DecimalField(max_digits=10, decimal_places=2)
    min_amount = models.DecimalField(max_digits=10, decimal_places=2)
    minimum_credit_score = models.IntegerField()

    # Fee rates (percentages applied to principal at approval)
    legal_fee_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=0,
        help_text="Legal fee as % of principal (e.g. 1.50 = 1.5%).",
    )

    # Flat processing fee for this product (overrides tenant FinancialSettings when set)
    processing_fee = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Flat processing fee charged per loan. Overrides the tenant-wide default when set.",
    )
    processing_fee_rate = models.DecimalField(
        max_digits=6, decimal_places=3, null=True, blank=True,
        help_text="Processing fee as % of principal (e.g. 2 for logbook loans), added to any flat fee.",
    )
    processing_fee_min = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Lowest processing fee charged, e.g. 10% but at least 500.",
    )

    # Controls how much cash the member actually receives at disbursement.
    # NET:  legal_fee + processing_fee are withheld from the payout; member still
    #       repays total_repayment (principal + yield) in full.
    # FULL: member receives the full principal_amount; fees are collected as part
    #       of repayment rather than withheld upfront.
    disbursement_type = models.CharField(
        max_length=10,
        choices=DisbursementType.choices,
        default=DisbursementType.NET,
        help_text="Whether the client receives the principal net of fees, or the full principal.",
    )
    # NET only — which charges come off the payout. Lenders differ: some
    # withhold every fee, some only processing, some take the interest upfront
    # too (KSh 10,000 at 30% → client receives 7,000, repays 10,000). A charge
    # that isn't withheld is added to what the client repays instead, as FULL
    # does. Defaults reproduce the original NET rule (both fees withheld).
    deduct_processing_fee = models.BooleanField(default=True)
    deduct_legal_fee = models.BooleanField(default=True)
    deduct_interest = models.BooleanField(default=False)

    allow_multiple_active_loans = models.BooleanField(
        default=False,
        help_text=(
            "If enabled, a client with an existing open loan can still be "
            "approved for a new loan under this product."
        ),
    )

    # Early repayment discount
    early_repayment_discount_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=0,
        help_text="Discount rate applied to outstanding balance on early full repayment (%).",
    )
    early_repayment_min_days = models.PositiveIntegerField(
        default=0,
        help_text="Minimum days before due date required to qualify for early repayment discount.",
    )
    interest_method = models.CharField(
        max_length=30, choices=InterestMethod.choices, default=InterestMethod.DEFAULT,
        help_text="'Organisation default' follows Settings → Interest calculation method.",
    )
    interest_rate_period = models.CharField(
        max_length=10, choices=RatePeriod.choices, default=RatePeriod.LOAN,
        help_text="What period interest_rate is quoted for.",
    )
    repayment_cycle = models.CharField(
        max_length=20, choices=RepaymentCycle.choices, default=RepaymentCycle.LEGACY, blank=True,
        help_text="Blank keeps the original rules (installment_frequency days, loan_duration in days).",
    )
    term_unit = models.CharField(
        max_length=10, choices=TermUnit.choices, default=TermUnit.LEGACY, blank=True,
        help_text="Unit of loan_duration when repayment_cycle is set.",
    )
    # Other repayment cycles a loan on this product may use instead of
    # repayment_cycle (flexible terms only) — e.g. daily by default, weekly if
    # the client prefers. See LoanApplication.cycle_override.
    other_cycles = models.JSONField(default=list, blank=True)
    # Limits for per-loan changes (blank = no limit). Rates in %, terms in term_unit.
    min_interest_rate = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    max_interest_rate = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    min_term = models.PositiveIntegerField(null=True, blank=True, help_text="In term_unit (original rules: days, or months for calendar-month loans).")
    max_term = models.PositiveIntegerField(null=True, blank=True, help_text="In term_unit (original rules: days, or months for calendar-month loans).")

    # The collateral this product is secured on. With collateral_required, a
    # loan can't be applied for without it (the application form shows the
    # type's fields — vehicle: registration, logbook, chassis…).
    collateral_type     = models.CharField(max_length=20, blank=True, default="",
                                           help_text="vehicle / land / electronics / household / business / other; blank = none.")
    collateral_required = models.BooleanField(default=False)
    # Refuse to approve a loan bigger than its collateral allows (loans.services.collateral_cap).
    collateral_cap      = models.BooleanField(default=False)

    # Payslip loans: repaid by the borrower's employer (loans.services.checkoff),
    # and the one-third rule at application — installment ≤ net pay − gross / 3
    # (from the application's gross_pay / net_pay fields). warn = flag the loan
    # for review; block = refuse unless someone who can approve loans overrides.
    checkoff            = models.BooleanField(default=False)
    affordability_check = models.CharField(max_length=10, default="off", help_text="off / warn / block")

    # Early settlement defaults (loans.services.settlement_service): how much
    # of the remaining interest / fees a client who settles early still pays.
    # prorata = up to the settlement date, last / next = to the last / next
    # installment date, all = no rebate. Staff can change them per quote.
    settlement_interest_mode = models.CharField(max_length=10, default="prorata")
    settlement_fee_mode      = models.CharField(max_length=10, default="all")

    # Daily interest (lump-sum loans): the client pays interest only for the
    # days they keep the money, never fewer than min_interest_days. The
    # schedule shows the full term; a payment that covers what's owed for
    # the days so far settles the loan there and then (settlement_service.
    # auto_settle). Past the due date the full term's interest is owed and
    # the product's overdue rules apply. Built for salary advances
    # (Coffers Credit: 17% a month by the day, at least 15 days).
    daily_interest    = models.BooleanField(default=False)
    min_interest_days = models.PositiveIntegerField(null=True, blank=True)

    # Where fees the client repays (not withheld at payout) sit in the schedule.
    class FeePlacement(models.TextChoices):
        SPREAD       = "spread",       "Spread over the installments"
        RELEASE_DATE = "release_date", "Due on the release date (own row)"
        FIRST        = "first",        "With the first installment"
        LAST         = "last",         "With the last installment"
        # The client pays the processing fee before the loan is disbursed
        # (e.g. to the paybill); it's never part of what they repay.
        # See loans.services.upfront_fee.
        UPFRONT      = "upfront",      "Processing fee paid before disbursement"

    fee_placement = models.CharField(
        max_length=15, choices=FeePlacement.choices, default=FeePlacement.SPREAD,
        help_text="Only for fees added to repayment; withheld fees come off the payout.",
    )

    # What happens to a loan still unpaid after its last installment
    # (loans.services.maturity_service, daily). Staff can override it per loan.
    class MaturityAction(models.TextChoices):
        NONE             = "",                 "Nothing automatic"
        FLAG             = "flag",             "Flag for review"
        PENALTY          = "penalty",          "Charge a penalty"
        ROLLOVER         = "rollover",         "Roll over"
        ROLLOVER_PENALTY = "rollover_penalty", "Charge a penalty and roll over"
        WRITE_OFF        = "write_off",        "Write off"
        # Same loan, every period (loans.services.cycle_service): principal carries forward with new interest.
        CYCLE            = "cycle",            "Roll into the next period (penalty if interest unpaid)"
        CYCLE_CARRY      = "cycle_carry",      "Roll into the next period (no penalty)"

    maturity_action = models.CharField(max_length=20, choices=MaturityAction.choices, blank=True, default="")
    maturity_grace_days = models.PositiveIntegerField(
        default=0, help_text="Days after the maturity date before the action runs.")
    maturity_penalty_basis = models.CharField(
        max_length=10, default="percent", help_text="percent = % of the unpaid balance; principal = % of the principal still owed; fixed = an amount.")
    maturity_penalty_value = models.DecimalField(
        max_digits=14, decimal_places=3, null=True, blank=True,
        help_text="The penalty for 'Charge a penalty' actions: a % or an amount, per maturity_penalty_basis.")
    # "Roll into the next period (penalty)": charge the penalty every day after the grace while
    # a past period's interest is unpaid (Mint Mine: 1% of principal daily until paid), instead
    # of once per period.
    maturity_penalty_daily = models.BooleanField(default=False)
    # Extension on request (Loandisk's "extend"): e.g. a 15-day item loan at 15% → 30 days at 30%.
    # Blank = no default offered; staff can still enter a term and rate on the loan.
    extension_days = models.PositiveIntegerField(null=True, blank=True)
    extension_rate = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    # Monthly rollover ("cycle" actions): the periods after the first term. Blank rate = the interest
    # the loan charged for its first term; cycle_monthly off = each period is one product term.
    # E.g. a 15-day item loan at 15% that rolls monthly at 30%: cycle_rate=30, cycle_monthly=True.
    cycle_rate = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True,
                                     help_text="Interest % per period after the first term (blank = same as the first term).")
    cycle_monthly = models.BooleanField(default=False, help_text="Periods after the first term are monthly.")
    # Or a fixed number of days per later period (e.g. 15-day loans that roll every 15 days at 15%).
    # Wins over cycle_monthly; a loan's own cycle_days wins over this.
    cycle_days = models.PositiveIntegerField(null=True, blank=True)
    max_auto_rollovers = models.PositiveIntegerField(
        default=1, help_text="Automatic rollovers allowed in a row before the loan is flagged instead (0 = no limit).")
    # What a rollover charges (loans.services.rollover_service). Set, the new loan carries the balance
    # rolled over plus this % of it, and nothing else: no processing/legal fee or product charges again.
    # E.g. Twins Capital: 27% of the outstanding balance. Blank = the product's normal interest and fees.
    rollover_charge_percent = models.DecimalField(
        max_digits=7, decimal_places=3, null=True, blank=True,
        help_text="Rollover charge as a % of the balance rolled over (blank = the product's interest and fees).")
    # Once a loan is this many days late it stops growing (loans.services.charge_stop): no more
    # penalties, interest, rollovers or extensions. Counted from the first loan of a rollover chain.
    stop_charges_after_days = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Days late after which no more penalties, interest or rollovers are added (blank = no limit).")

    # Cap on what a loan can build up in interest, fees and penalties (loans.services.in_duplum).
    class InDuplum(models.TextChoices):
        STATUTORY = "statutory", "Statutory (Banking Act s.44A)"
        STRICT    = "strict",    "Strict: total charges never above the principal"
        OFF       = "off",       "Off"

    in_duplum = models.CharField(
        max_length=10, choices=InDuplum.choices, default=InDuplum.STATUTORY,
        help_text="statutory = after a loan is non-performing, new interest/fees/penalties stop at the principal "
                  "owed then; strict = all charges over the loan's life stop at the principal; off = no cap.")

    # Charges every loan on this product carries — e.g. a risk-sharing fee of
    # KSh 30 a day, repaid in the installments or taken off the payout. See
    # loans.services.product_charges for the shape and how they're priced.
    charges = models.JSONField(default=list, blank=True)

    installment_rounding = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Round installments up to a multiple of this (0 = off); the last one absorbs the difference.",
    )

    # Clauses printed on this product's loan agreement, with {placeholders}
    # (loans.services.agreement). Blank = the built-in default clauses.
    agreement_terms = models.TextField(blank=True, default="")

    # Who this product's loans may be paid to: "borrower", "supplier" (school, shop,
    # garage…), "individual" (another person). The application form offers these.
    payee_options = models.JSONField(default=default_payee_options, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Loan Product"
        verbose_name_plural = "Loan Products"
        app_label = "loans"
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    def charges_upfront(self, charge) -> bool:
        """The processing fee is paid before disbursement — neither withheld nor repaid."""
        return charge == "processing_fee" and self.fee_placement == self.FeePlacement.UPFRONT

    def withholds(self, charge) -> bool:
        """Whether `charge` ("processing_fee", "legal_fee", "interest") comes off the payout."""
        if self.charges_upfront(charge):
            return False
        return self.disbursement_type == self.DisbursementType.NET and getattr(self, f"deduct_{charge}")

    # ── Flexible terms helpers ────────────────────────────────────────────

    @property
    def uses_flexible_terms(self) -> bool:
        return bool(self.repayment_cycle)

    @property
    def is_lump_sum(self) -> bool:
        if self.uses_flexible_terms:
            return self.repayment_cycle == self.RepaymentCycle.LUMP_SUM
        return self.loan_type == self.LoanType.BULLET

    def cycle(self):
        """(days, months) between installments."""
        if self.uses_flexible_terms:
            return self.CYCLE_STEPS.get(self.repayment_cycle, (0, 0))
        return (self.installment_frequency or 7, 0)

    def term(self):
        """(days, months) of the whole loan term — flexible terms only."""
        n = int(self.loan_duration or 0)
        return {
            self.TermUnit.DAYS: (n, 0), self.TermUnit.WEEKS: (n * 7, 0),
            self.TermUnit.MONTHS: (0, n), self.TermUnit.YEARS: (0, n * 12),
        }.get(self.term_unit, (n, 0))

    def derive_installments(self):
        """Number of installments the term holds. Raises ValidationError if the settings don't fit together."""
        if not self.uses_flexible_terms:
            if self.loan_type == self.LoanType.BULLET:
                return 1
            if self.loan_duration and self.installment_frequency:
                return self.loan_duration // self.installment_frequency
            return self.installments
        if self.term_unit not in (self.TermUnit.DAYS, self.TermUnit.WEEKS, self.TermUnit.MONTHS, self.TermUnit.YEARS):
            raise ValidationError("Choose the unit of the loan term (days, weeks, months or years).")
        if not self.loan_duration or self.loan_duration < 1:
            raise ValidationError("The loan term must be at least 1.")
        if self.is_lump_sum:
            return 1
        term_days, term_months = self.term()
        cycle_days, cycle_months = self.cycle()
        if cycle_months:
            n = (term_months or term_days // 30) // cycle_months
        else:
            n = (term_days or term_months * 30) // cycle_days
        if n < 1:
            raise ValidationError("The loan term is shorter than one repayment cycle.")
        return n

    def allowed_cycles(self):
        """Repayment cycles a loan on this product may use (its own first)."""
        if not self.uses_flexible_terms:
            return []
        valid = {c for c in self.RepaymentCycle.values if c}
        return [self.repayment_cycle] + [c for c in (self.other_cycles or []) if c in valid and c != self.repayment_cycle]

    # Rough days per term unit — only to compare a term given in another unit
    # with the product's min_term / max_term.
    UNIT_DAYS = {"days": 1, "weeks": 7, "months": 30, "years": 365}

    def term_unit_error(self, unit):
        """Why a loan can't count its term in `unit` (None = it can)."""
        if not unit or unit == self.term_unit:
            return None
        if not self.uses_flexible_terms:
            return None if unit == self.term_unit_label else f"{self.name} counts its term in {self.term_unit_label} only."
        if unit not in self.UNIT_DAYS:
            return "Choose days, weeks, months or years."
        return None

    def with_term(self, term=None, cycle=None, unit=None):
        """
        An unsaved copy of this product with a loan's own term, term unit
        and/or repayment cycle (LoanApplication.term_override /
        term_unit_override / cycle_override). Never saved; used only to work
        out that loan's installments and dates.
        """
        import copy
        clone = copy.copy(self)
        if term:
            clone.loan_duration = term
            if unit and self.uses_flexible_terms and not self.term_unit_error(unit):
                clone.term_unit = unit
        if cycle and cycle in self.allowed_cycles():
            clone.repayment_cycle = cycle
        clone.installments = clone.derive_installments()
        if not clone.installments:
            raise ValidationError(
                f"The loan term must be at least one repayment cycle ({self.installment_frequency} days)."
            )
        return clone

    @property
    def term_unit_label(self) -> str:
        """Unit loan_duration (and a loan's own term) is counted in."""
        if self.uses_flexible_terms:
            return self.get_term_unit_display().lower()
        return "months" if self.duration_unit == self.DurationUnit.CALENDAR_MONTH else "days"

    def per_loan_errors(self, *, rate=None, term=None, cycle=None, unit=None):
        """{field: message} for a per-loan rate / term outside this product's limits."""
        errors = {}
        if rate is not None:
            if self.min_interest_rate is not None and rate < self.min_interest_rate:
                errors["interest_rate"] = f"{self.name} allows a rate of at least {self.min_interest_rate}%."
            elif self.max_interest_rate is not None and rate > self.max_interest_rate:
                errors["interest_rate"] = f"{self.name} allows a rate of at most {self.max_interest_rate}%."
        if cycle and cycle not in self.allowed_cycles():
            errors["cycle_override"] = f"{self.name} doesn't offer {self.RepaymentCycle(cycle).label.lower() if cycle in self.RepaymentCycle.values else cycle} repayments."
        elif cycle and term is None:
            try:
                self.with_term(cycle=cycle)
            except ValidationError as exc:
                errors["cycle_override"] = " ".join(exc.messages)
        if term is not None:
            label = self.term_unit_label
            # A term in another unit is compared with the limits in days.
            other = unit and unit != self.term_unit and self.uses_flexible_terms
            scale = (self.UNIT_DAYS.get(unit, 1) if other else 1)
            limit = (self.UNIT_DAYS.get(self.term_unit, 1) if other else 1)
            if self.term_unit_error(unit):
                errors["term_override"] = self.term_unit_error(unit)
            elif self.min_term is not None and term * scale < self.min_term * limit:
                errors["term_override"] = f"{self.name} allows a term of at least {self.min_term} {label}."
            elif self.max_term is not None and term * scale > self.max_term * limit:
                errors["term_override"] = f"{self.name} allows a term of at most {self.max_term} {label}."
            else:
                try:
                    self.with_term(term, cycle, unit)
                except ValidationError as exc:
                    errors["term_override"] = " ".join(exc.messages)
        return errors

    @property
    def term_label(self) -> str:
        if not self.uses_flexible_terms:
            return self.get_loan_duration_display() if self.loan_duration in dict(self.LOAN_DURATION_CHOICES) \
                else f"{self.loan_duration} {self.term_unit_label}"
        unit = self.get_term_unit_display().lower()
        return f"{self.loan_duration} {unit[:-1] if self.loan_duration == 1 else unit}"

    def save(self, *args, **kwargs):
        if (
            not self.uses_flexible_terms
            and self.duration_unit == self.DurationUnit.CALENDAR_MONTH
            and self.loan_type != self.LoanType.BULLET
        ):
            raise ValidationError(
                "duration_unit=CALENDAR_MONTH is only valid for bullet loans."
            )

        # Original rules: bullet loans always have exactly one installment;
        # installment loans derive count from duration // frequency so they never drift.
        # Flexible terms: count from term ÷ cycle, and loan_type follows the cycle.
        if self.uses_flexible_terms:
            self.loan_type = self.LoanType.BULLET if self.is_lump_sum else self.LoanType.INSTALLMENT
        self.installments = self.derive_installments()
        super().save(*args, **kwargs)

    def calculate_due_date(self, base_date):
        """
        Compute a due date from a base (disbursement) date.

        DAYS unit: base_date + loan_duration days (the long-standing rule).
        CALENDAR_MONTH unit: due date lands on the same day-of-month as base_date,
        loan_duration calendar months later — e.g. disbursed 12 Jul with
        loan_duration=1 is due 12 Aug regardless of how many days either month
        has. Uses dateutil.relativedelta so month-end dates clamp correctly
        (31 Jan + 1 month -> 28/29 Feb) instead of raising or overflowing.

        Flexible terms: the final installment's date — the end of the term for
        a lump sum, otherwise `installments` cycles after base_date.
        """
        if self.uses_flexible_terms:
            from dateutil.relativedelta import relativedelta
            if self.is_lump_sum:
                days, months = self.term()
            else:
                days, months = self.cycle()
                days, months = days * self.installments, months * self.installments
            return base_date + relativedelta(months=months) + timedelta(days=self._day_count(days, months))
        if self.duration_unit == self.DurationUnit.CALENDAR_MONTH:
            from dateutil.relativedelta import relativedelta
            return base_date + relativedelta(months=self.loan_duration)
        return base_date + timedelta(days=self._day_count(self.loan_duration, 0))

    @staticmethod
    def _day_count(days, months):
        """Days to add for a term. With the organisation's "count the release day" on, a term purely in
        days/weeks ends one day earlier (the release day is day 1); month-based terms are unchanged."""
        days = int(days or 0)
        if days <= 0 or months:
            return days
        from settings.models.governance_settings import GovernanceSettings
        gov = GovernanceSettings.objects.only("count_release_day").first()
        return days - 1 if gov and gov.count_release_day else days
