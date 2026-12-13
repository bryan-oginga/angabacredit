from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from decimal import Decimal
import logging

logger = logging.getLogger(__name__)


class FinancialSettings(models.Model):
    """Financial configuration for loans"""

    # Loan Settings
    default_loan_interest_rate = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal('12.00'),
        validators=[
            MinValueValidator(Decimal('0.00')),
            MaxValueValidator(Decimal('1000.00')),
        ],
    )
    loan_processing_fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('500.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Organization-wide default processing fee: a currency amount, or a % of principal "
                  "when loan_processing_fee_type is 'percent'. Used when a loan product doesn't set its own.",
    )

    class ProcessingFeeType(models.TextChoices):
        FLAT    = "flat",    "Flat amount"
        PERCENT = "percent", "% of principal"

    loan_processing_fee_type = models.CharField(
        max_length=10,
        choices=ProcessingFeeType.choices,
        default=ProcessingFeeType.FLAT,
        help_text="Whether loan_processing_fee is a flat amount or a % of the loan principal.",
    )
    membership_registration_fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="One-time fee charged to activate a new client.",
    )
    late_payment_penalty_rate = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('2.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Penalty charged once on an overdue installment: a % of the installment, or a flat "
                  "amount when late_payment_penalty_type is 'flat'. Products with their own penalty "
                  "rules use those instead.",
    )
    late_payment_penalty_type = models.CharField(
        max_length=10,
        choices=ProcessingFeeType.choices,
        default=ProcessingFeeType.PERCENT,
        help_text="Whether late_payment_penalty_rate is a % of the overdue installment or a flat amount.",
    )
    penalty_grace_period_days = models.PositiveIntegerField(
        default=3,
        validators=[MinValueValidator(0), MaxValueValidator(30)],
    )

    # Fee/policy toggles — organization-wide master switches. When disabled,
    # the corresponding fee is treated as zero (or the policy is skipped)
    # regardless of any loan-product-level configuration or the numeric
    # value configured alongside it, and must not be surfaced on the loan
    # application / member activation flow. Default False so a brand-new
    # tenant starts with every optional fee off until explicitly turned on —
    # existing tenants are unaffected since this only changes the value used
    # when a FinancialSettings row is first created, never an already-saved
    # row's stored value.
    legal_fee_enabled = models.BooleanField(
        default=False,
        help_text="Master switch for legal/chattel fee. When off, no loan product charges it.",
    )
    processing_fee_enabled = models.BooleanField(
        default=False,
        help_text="Master switch for the processing fee. When off, no loan product charges it.",
    )
    registration_fee_enabled = models.BooleanField(
        default=False,
        help_text="Master switch for the membership registration fee. When off, member activation never requires it to be paid.",
    )
    # How the registration fee can be paid — see members.services.registration_fee.
    class RegistrationFeeCollection(models.TextChoices):
        UPFRONT = "upfront", "Upfront only — paid before activation"
        LOAN    = "loan",    "Through the client's first loan"
        EITHER  = "either",  "Either — chosen per client at registration"

    class RegistrationFeeLoanRecovery(models.TextChoices):
        DEDUCT = "deduct", "Deduct from the payout (net-payout products)"
        REPAY  = "repay",  "Add to what the client repays"

    class RegistrationFeeLoanPlacement(models.TextChoices):
        FIRST  = "first",  "With the first installment"
        SPREAD = "spread", "Spread across all installments"

    registration_fee_collection = models.CharField(
        max_length=10, choices=RegistrationFeeCollection.choices, default=RegistrationFeeCollection.UPFRONT,
    )
    registration_fee_loan_recovery = models.CharField(
        max_length=10, choices=RegistrationFeeLoanRecovery.choices, default=RegistrationFeeLoanRecovery.DEDUCT,
        help_text="Through a loan on a net-payout product. Full-payout products always add it to the repayment.",
    )
    registration_fee_loan_placement = models.CharField(
        max_length=10, choices=RegistrationFeeLoanPlacement.choices, default=RegistrationFeeLoanPlacement.FIRST,
        help_text="Where the fee sits in the schedule when the client repays it.",
    )
    # Upfront fees (members.services.registration_fee): the fee can't be taken
    # until KYC is verified, and/or paying it in full activates the client.
    registration_fee_after_kyc = models.BooleanField(
        default=False,
        help_text="Refuse an upfront registration fee (by hand or by paybill) until the client's KYC is verified.",
    )
    activate_on_registration_fee = models.BooleanField(
        default=False,
        help_text="Activate the client as soon as the upfront registration fee is paid in full "
                  "(when nothing else blocks activation).",
    )
    rollover_enabled = models.BooleanField(
        default=False,
        help_text="Master switch for manual loan rollover. When off, the per-client rollover flag and the "
                  "Rollover action are hidden and staff can't roll a loan over by hand. A product's "
                  "at-maturity rollover is its own setting and isn't affected.",
    )
    grace_period_enabled = models.BooleanField(
        default=False,
        help_text="Master switch for the overdue grace period. When off, the overdue strategy applies immediately after the due date (0-day grace).",
    )
    # Guarantor recovery (loans.services.guarantor_recovery): once an installment
    # has been unpaid this many days past its due date, the daily run takes what
    # is overdue from the account of each guarantor who is a client, up to the
    # amount they guaranteed. The guarantor's consent is part of the
    # organisation's guarantor terms (and the loan agreement says so).
    guarantor_recovery_enabled = models.BooleanField(
        default=False,
        help_text="Pay overdue installments from guarantors' accounts once they are late by the days below.",
    )
    guarantor_recovery_after_days = models.PositiveIntegerField(
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
        help_text="Days an installment must be past due before its guarantors' accounts pay it.",
    )
    guarantor_recovery_account_type = models.ForeignKey(
        "finance.MemberAccountType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Which of the guarantor's accounts pays. Empty: their Client balance.",
    )
    default_legal_fee_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
        help_text="Organization-wide default legal/chattel fee (% of principal), used when a loan product doesn't set its own rate.",
    )

    class InterestCalculationMethod(models.TextChoices):
        SIMPLE           = "simple",           "Simple (Flat)"
        REDUCING_BALANCE = "reducing_balance", "Reducing Balance"

    interest_calculation_method = models.CharField(
        max_length=20,
        choices=InterestCalculationMethod.choices,
        default=InterestCalculationMethod.SIMPLE,
        help_text="How interest is calculated across all loan products for this organization.",
    )

    # Fiscal Year
    fiscal_year_start_month = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Financial Settings"
        verbose_name_plural = "Financial Settings"

    def __str__(self):
        return f"Financial Settings - {self.default_loan_interest_rate}% loan interest"