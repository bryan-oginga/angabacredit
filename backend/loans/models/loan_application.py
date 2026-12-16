# loans/models/loan_application.py
from __future__ import annotations

import logging
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Sum, F, ExpressionWrapper
from django.db.models import DecimalField as DjDecimalField
from django.utils import timezone

from members.models import Member
from .loan_product import LoanProduct

logger = logging.getLogger("loans.loan_application")

# ── Shared ORM expression — reused across all files that need balance_remaining ─
# balance_remaining is a @property on LoanRepaymentSchedule, not a DB column.
# Use this expression anywhere you'd otherwise write Sum("balance_remaining").
# Formula: (amount_due + penalty_amount) - amount_paid
BALANCE_REMAINING_EXPR = ExpressionWrapper(
    F("amount_due") + F("penalty_amount") - F("amount_paid"),
    output_field=DjDecimalField(max_digits=14, decimal_places=2),
)


class LoanApplication(models.Model):

    class LoanStatus(models.TextChoices):
        PENDING             = "Pending",            "Pending"
        APPROVED            = "Approved",           "Approved"
        DISBURSING          = "Disbursing",          "Disbursing"
        DISBURSED           = "Disbursed",           "Disbursed"
        ACTIVE              = "Active",              "Active"
        REJECTED            = "Rejected",            "Rejected"
        CLOSED              = "Closed",              "Closed"
        DISBURSEMENT_FAILED = "Disbursement_Failed", "Disbursement Failed"
        # Unrecoverable: out of the open portfolio (arrears, PAR, reminders,
        # penalties); later payments are recorded as recoveries.
        WRITTEN_OFF         = "Written_Off",         "Written Off"

    ACTIVE_STATUSES = [
        LoanStatus.PENDING,
        LoanStatus.APPROVED,
        LoanStatus.DISBURSING,
        LoanStatus.DISBURSED,
        LoanStatus.ACTIVE,
    ]

    application_ref = models.CharField(max_length=15, unique=True, null=True, blank=True)
    # PROTECT, not CASCADE — deleting a Member must never silently wipe their loan history.
    applicant       = models.ForeignKey(Member,      on_delete=models.PROTECT,  related_name="loans")
    loan_product    = models.ForeignKey(LoanProduct, on_delete=models.PROTECT,  related_name="loans")

    # Denormalized from applicant.branch at creation time (see save()) so
    # branch-scoped report/list queries don't need to traverse
    # applicant__tenant_user__branch on every row, and so the branch of
    # record survives if the member is later reassigned to a different one.
    branch = models.ForeignKey(
        "branch.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loan_applications",
    )

    # The loan officer who owns/handles this application — drives
    # officer-filtered reports. Gated by the 'officer_assignment' plan
    # feature; null means unassigned (visible only to branch_manager/admin).
    assigned_officer = models.ForeignKey(
        "tenant_accounts.TenantUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_loan_applications",
    )

    principal_amount    = models.DecimalField(max_digits=14, decimal_places=2)
    interest_rate       = models.DecimalField(max_digits=6,  decimal_places=2, null=True, blank=True)
    outstanding_balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    loan_yield          = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    total_repayment     = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    loan_penalty        = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"), null=True, blank=True)
    processing_fee      = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, default=None)
    # Officer-supplied override for this loan only — null means "use loan_product.legal_fee_rate".
    legal_fee_rate      = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, default=None)
    legal_fee           = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    # principal_amount - processing_fee - legal_fee, floored at 0. Set once during
    # approval by _calculate_loan_details() — see disbursement_amount for the value
    # that is actually paid out, which depends on loan_product.disbursement_type.
    net_disbursement    = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    # Interest taken out of the payout (product deducts interest upfront) —
    # already collected, so the schedule charges none of it.
    interest_withheld   = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    loan_status       = models.CharField(max_length=30, choices=LoanStatus.choices, default=LoanStatus.PENDING, db_index=True)
    application_date  = models.DateTimeField(auto_now_add=True)
    approval_date     = models.DateTimeField(null=True, blank=True)
    due_date          = models.DateField(null=True, blank=True)
    disbursement_date = models.DateTimeField(null=True, blank=True)

    # Rollover: if this loan was rolled over from an earlier loan, point to it
    rolled_over_from = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rollovers",
    )

    # Top-up (loans.services.topup_service): this loan clears topup_of's balance
    # and pays the borrower the rest. topup_payoff is the old balance taken off
    # the payout — fixed when the payout lands; until then it's the old loan's
    # live balance, so repayments made meanwhile come back to the borrower in cash.
    topup_of = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="topups",
    )
    topup_payoff = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    # What the top-up clears: "principal" = its unpaid principal, "arrears" = that plus
    # overdue interest and charges, "full" = everything it still owes. The rest is waived.
    topup_payoff_mode = models.CharField(max_length=10, blank=True, default="principal")

    # At maturity (loans.services.maturity_service): blank = the product's
    # setting; "none" = nothing automatic for this loan.
    maturity_action = models.CharField(max_length=20, blank=True, default="")
    maturity_actioned_on = models.DateField(
        null=True, blank=True, help_text="When the at-maturity action ran (it runs once per loan).")
    # Monthly rollover on the same loan (loans.services.cycle_service): interest % per period and the
    # period length in days. Blank = one product term at the loan's first-term interest.
    cycle_rate = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    # Grace days for this loan's at-maturity action, overriding the product's (blank = product's).
    # 0 for a loan long past its grace (e.g. Mint Mine's Simon): the period's interest is added on
    # the due date itself and the daily penalty never pauses.
    maturity_grace_days = models.PositiveIntegerField(null=True, blank=True)
    cycle_days = models.PositiveIntegerField(null=True, blank=True)

    is_overdue       = models.BooleanField(default=False)
    payment_complete = models.BooleanField(default=False)
    penalty_waived   = models.BooleanField(default=False)
    needs_review     = models.BooleanField(
        default=False,
        help_text=(
            "Set when the organization's overdue strategy is 'per_member' and "
            "this loan's member has no override configured — staff must decide "
            "the outcome manually instead of a penalty/rollover being chosen automatically."
        ),
    )

    # Maker-checker: who approved this loan. Compared against the acting
    # tenant_user at disbursement time — the same staff member must not be
    # able to both approve and disburse a loan alone. SET_NULL (not PROTECT)
    # since losing this audit trail on staff deletion is acceptable; the
    # approve action itself is separately recorded in LoanAuditLog.
    approved_by = models.ForeignKey(
        "tenant_accounts.TenantUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_loans",
    )

    # Set on loans brought in by the bulk loan import (e.g. migrating off
    # Loandisk). Their figures come from the source system, not our interest
    # engine, and installments already overdue on imported_on are exempt from
    # the automatic penalty — the source system already charged (or waived) them.
    # This loan's own term, in the product's term_unit — set by the officer
    # within the product's min_term/max_term (flexible-terms products only).
    # Blank = the product's term.
    term_override = models.PositiveIntegerField(null=True, blank=True)
    # This loan's own repayment cycle, one of the product's allowed_cycles()
    # (e.g. weekly on a product that defaults to daily). Blank = the product's.
    cycle_override = models.CharField(max_length=20, blank=True, default="")
    # The unit term_override is counted in, when it isn't the product's own —
    # e.g. "4 months" on a weekly product switched to monthly repayments.
    # Flexible-terms products only. Blank = the product's term_unit.
    term_unit_override = models.CharField(max_length=10, blank=True, default="")
    # Custom charges for this loan only, set at application — see loans.services.extra_fees.
    extra_fees = models.JSONField(default=list, blank=True)

    imported_from = models.CharField(max_length=30, blank=True, default="")
    imported_on   = models.DateField(null=True, blank=True)
    # Migrated loans: the source system's own id and status wording (e.g.
    # Loandisk Loan Id 12053392, "Write-Off" / "Legal" sub-statuses we fold
    # into our statuses), and any figures the source contradicted itself on —
    # e.g. {"total_due": {"header": "120210.48", "schedule": "119210.48"}}.
    external_ref         = models.CharField(max_length=50, blank=True, default="", db_index=True)
    source_status        = models.CharField(max_length=60, blank=True, default="")
    import_discrepancies = models.JSONField(default=dict, blank=True)
    # Who receives the money. Blank payee_type = the borrower (B2C to their phone).
    # A third party (school, supplier) is paid by the lender outside LendPoint
    # for now and recorded as a manual disbursement with the payment reference;
    # automatic B2C is refused for these loans (it can only pay the borrower).
    class PayeeChannel(models.TextChoices):
        MTN     = "mtn",     "MTN Mobile Money"
        AIRTEL  = "airtel",  "Airtel Money"
        CASH    = "cash",    "Cash"
        PAYBILL = "paybill", "M-Pesa paybill"
        TILL    = "till",    "M-Pesa till"
        BANK    = "bank",    "Bank transfer"
        OTHER   = "other",   "Other"

    payee_type      = models.CharField(max_length=12, blank=True, default="",
                                       help_text="blank = the borrower; third_party = school / supplier")
    payee_kind      = models.CharField(max_length=12, blank=True, default="",
                                       help_text="third_party only: supplier or individual (another person)")
    payee_name      = models.CharField(max_length=150, blank=True, default="")
    payee_channel   = models.CharField(max_length=10, choices=PayeeChannel.choices, blank=True, default="")
    payee_account   = models.CharField(max_length=60, blank=True, default="",
                                       help_text="Mobile money number, paybill / till number, or bank account number.")
    payee_reference = models.CharField(max_length=60, blank=True, default="",
                                       help_text="Account reference, e.g. the student's admission number.")
    payee_bank      = models.CharField(max_length=100, blank=True, default="", help_text="Bank and branch.")

    # Values of the lender's custom loan fields (loans.CustomField, entity=loan), by key.
    custom_fields        = models.JSONField(default=dict, blank=True)
    # The item type under the product (TV, Laptop… — loans.LoanProductCategory);
    # decides which of the product's fields apply. Types in use are deactivated, not deleted.
    product_category     = models.ForeignKey("loans.LoanProductCategory", on_delete=models.PROTECT, null=True,
                                             blank=True, related_name="loans")

    # Set when the loan is written off (see loans.services.write_off_service):
    # the balance owed at that moment. Payments dated on/after written_off_on
    # are recoveries.
    written_off_on     = models.DateField(null=True, blank=True)
    written_off_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    # The lender's own sub-status under the loan's status ("Legal", "Collateral
    # Sold"…) — a label only; see loans.LoanSubStatus. Read effective_sub_status,
    # which ignores one left over from a status the loan has since moved out of.
    sub_status = models.ForeignKey("loans.LoanSubStatus", on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="loans")
    sub_status_set_on = models.DateField(null=True, blank=True)

    # In duplum (loans.services.in_duplum, statutory mode): the day this loan
    # became non-performing and the principal owed that day, the cap on the
    # interest/fees/penalties that fall due after it. Cleared if it catches up.
    in_duplum_npl_on    = models.DateField(null=True, blank=True)
    in_duplum_principal = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    # Last restructure (loans.services.restructure_service): a new plan for what was still owed.
    restructured_on = models.DateField(null=True, blank=True)
    # Zero-rated by a restructure: the loan never grows again (loans.services.charge_stop).
    charges_frozen = models.BooleanField(default=False)

    disbursement_reference     = models.CharField(max_length=50, null=True, blank=True)
    disbursement_error_message = models.TextField(null=True, blank=True)
    disbursement_failed_at     = models.DateTimeField(null=True, blank=True)
    disbursement_failure_code  = models.CharField(max_length=50, blank=True, default="")

    class Meta:
        permissions = [
            ("approve_loanapplication",  "Can approve loan applications"),
            ("reject_loanapplication",   "Can reject loan applications"),
            ("disburse_loanapplication", "Can disburse loan applications"),
            ("view_loan_reports",        "Can view loan reports"),
        ]
        verbose_name        = "Loan Application"
        verbose_name_plural = "Loan Applications"
        ordering            = ["-application_date"]
        indexes = [
            models.Index(fields=["applicant", "loan_status"]),
            models.Index(fields=["loan_status", "application_date"]),
            models.Index(fields=["application_ref"]),
            models.Index(fields=["branch", "loan_status"]),
            models.Index(fields=["assigned_officer", "loan_status"]),
        ]

    def payee_label(self) -> str:
        """'Kisumu Boys (M-Pesa paybill 123456, acc KB/2231)' — who a third-party loan was paid to."""
        how = " ".join(p for p in (self.get_payee_channel_display() if self.payee_channel else "", self.payee_account,
                                   self.payee_bank) if p)
        ref = f", acc {self.payee_reference}" if self.payee_reference else ""
        return f"{self.payee_name}{f' ({how}{ref})' if how or ref else ''}"

    def __str__(self) -> str:
        return f"{self.application_ref} — {self.applicant} [{self.loan_status}]"

    @staticmethod
    def _d(value) -> Decimal:
        if value is None:
            return Decimal("0.00")
        return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def get_due_date(self):
        return self.due_date

    def display_status(self, today=None):
        """What staff screens show: an open loan is "Overdue" once flagged or past its due date
        with money owed, "Due_Today" on its due date, else "Active". Other statuses as stored."""
        if self.loan_status not in (self.LoanStatus.ACTIVE, self.LoanStatus.DISBURSED):
            return self.loan_status
        if today is None:
            from settings.utils import tenant_localdate
            today = tenant_localdate()
        owed = (self.outstanding_balance or 0) > 0
        # As the arrears and PAR reports count it: an unpaid instalment dated before today.
        # Not the stored is_overdue flag, which can lag a due date that was moved forward.
        oldest = getattr(self, "oldest_unpaid_due", "unset")
        if oldest == "unset":
            oldest = (self.repayment_schedule.filter(is_paid=False)
                      .order_by("due_date").values_list("due_date", flat=True).first())
        if owed and oldest and oldest < today:
            return "Overdue"
        if owed and (self.due_date == today or oldest == today):
            return "Due_Today"
        return self.LoanStatus.ACTIVE

    def terms_product(self):
        """The loan product, with this loan's own term applied if it has one."""
        product = self.loan_product
        if self.term_override or self.cycle_override:
            return product.with_term(self.term_override, self.cycle_override or None,
                                     (self.term_unit_override or None) if self.term_override else None)
        return product

    def calculate_due_date(self, base_date):
        """Maturity for this loan disbursed on base_date (its own term if overridden)."""
        return self.terms_product().calculate_due_date(base_date)

    @property
    def term_label(self) -> str:
        return self.terms_product().term_label

    @property
    def applicant_fullname(self) -> str:
        return self.applicant.full_name

    @property
    def is_active(self) -> bool:
        return self.loan_status in self.ACTIVE_STATUSES

    @property
    def effective_sub_status(self):
        """The sub-status, if it belongs to the loan's current status (else None)."""
        if not self.sub_status_id:
            return None
        from loans.models.loan_sub_status import LoanSubStatus
        sub = self.sub_status
        return sub if sub.group == LoanSubStatus.group_for(self.loan_status) else None

    def _drop_stale_sub_status(self, update_fields):
        """A sub-status that no longer fits the status is cleared on save. Returns the cleared one."""
        if not self.sub_status_id or not self.pk:
            return None
        if update_fields is not None and "loan_status" not in update_fields:
            return None
        if self.effective_sub_status is not None:
            return None
        cleared = self.sub_status
        self.sub_status, self.sub_status_set_on = None, None
        return cleared

    @property
    def has_unpaid_installments(self) -> bool:
        return self.repayment_schedule.filter(is_paid=False).exists()

    @property
    def has_rollover(self) -> bool:
        return self.rollovers.exists()

    def generate_application_ref(self) -> None:
        if self.application_ref:
            return
        from loans.models.loan_ref_counter import LoanRefCounter
        self.application_ref = LoanRefCounter.next_ref(timezone.now().strftime("%y"))

    @staticmethod
    def _get_financial_settings():
        from settings.models.financial_settings import FinancialSettings
        return FinancialSettings.objects.first()

    def _get_flat_processing_fee(self) -> Decimal:
        """
        Priority: FinancialSettings.processing_fee_enabled (master off-switch) →
        loan_product.processing_fee → FinancialSettings.loan_processing_fee.
        No settings row yet (never saved) means the switch is at its default: off.
        """
        financial = self._get_financial_settings()
        if financial is None or not financial.processing_fee_enabled:
            return Decimal("0.00")

        product_fee = getattr(self.loan_product, "processing_fee", None)
        if product_fee is not None:
            return self._d(product_fee)
        if financial.loan_processing_fee_type == financial.ProcessingFeeType.PERCENT:
            return Decimal("0.00")  # the org default is a % — applied in _get_processing_fee
        return self._d(financial.loan_processing_fee)

    def _get_processing_fee(self, principal) -> Decimal:
        """
        The flat fee plus the product's % of principal (e.g. 2% for logbook loans), if it has one.
        When the org default is a % and the product sets neither a flat fee nor a rate, the org %
        of principal is charged instead.
        """
        fee = self._get_flat_processing_fee()
        rate = getattr(self.loan_product, "processing_fee_rate", None)
        financial = self._get_financial_settings()
        if (
            not rate
            and getattr(self.loan_product, "processing_fee", None) is None
            and financial is not None
            and financial.loan_processing_fee_type == financial.ProcessingFeeType.PERCENT
        ):
            rate = financial.loan_processing_fee
        if rate and financial is not None and financial.processing_fee_enabled:
            fee += self._d(principal * rate / Decimal("100"))
        minimum = getattr(self.loan_product, "processing_fee_min", None)
        if minimum and financial is not None and financial.processing_fee_enabled:
            fee = max(fee, self._d(minimum))
        return fee

    def _get_legal_fee_rate(self) -> Decimal:
        """
        Priority: officer-supplied override (self.legal_fee_rate) → FinancialSettings.legal_fee_enabled
        (master off-switch) → loan_product.legal_fee_rate → FinancialSettings.default_legal_fee_rate.
        """
        if self.legal_fee_rate is not None:
            return self._d(self.legal_fee_rate)

        financial = self._get_financial_settings()
        if financial is None or not financial.legal_fee_enabled:
            return Decimal("0.00")

        product_rate = getattr(self.loan_product, "legal_fee_rate", None)
        if product_rate:
            return self._d(product_rate)
        return self._d(financial.default_legal_fee_rate)

    def _calculate_loan_details(self) -> None:
        from settings.models.financial_settings import FinancialSettings
        from loans.services import interest_calculator

        if not self.principal_amount or self.principal_amount <= 0:
            raise ValidationError("Principal amount must be set and greater than zero.")
        if self.interest_rate is None:
            raise ValidationError("Interest rate must be set before approval.")
        principal         = self._d(self.principal_amount)
        rate              = self._d(self.interest_rate)

        # One source of truth for interest: original formulas for products on
        # the original rules, the terms engine for flexible-terms products.
        from loans.services.loan_terms import loan_interest
        self.interest_rate = rate
        loan_yield = loan_interest(self)

        # Use any officer-supplied override; otherwise derive from product → settings
        processing_fee    = self._d(self.processing_fee) if self.processing_fee is not None else self._get_processing_fee(principal)
        legal_fee_rate    = self._get_legal_fee_rate()
        legal_fee         = self._d((principal * legal_fee_rate) / Decimal("100"))
        # Each charge is either withheld from the payout (NET, per the product's
        # deduct_* choices) or added to what the member repays — never both,
        # never neither. FULL withholds nothing.
        product = self.loan_product
        withheld = repaid = Decimal("0.00")
        for charge, amount in (("processing_fee", processing_fee), ("legal_fee", legal_fee), ("interest", loan_yield)):
            if product.charges_upfront(charge):
                continue   # paid before disbursement (loans.services.upfront_fee) — not part of the loan
            if product.withholds(charge):
                withheld += amount
            else:
                repaid += amount
        # This loan's own additional charges (insurance, valuation…), plus the
        # charges set on the product (e.g. a daily risk-sharing fee).
        from loans.services.extra_fees import priced
        from loans.services.product_charges import with_product_charges
        # The client's registration fee, when they pay it through their first loan.
        from members.services.registration_fee import with_registration_fee
        self.extra_fees, extra_withheld, extra_repaid = priced(
            with_registration_fee(with_product_charges(self.extra_fees, self.terms_product()), self), principal,
            product.disbursement_type == product.DisbursementType.NET,
        )
        withheld += extra_withheld
        repaid += extra_repaid
        total_repayment   = self._d(principal + repaid)
        net_disbursement  = max(self._d(principal - withheld), Decimal("0.00"))
        self.interest_withheld   = loan_yield if product.withholds("interest") else Decimal("0.00")
        self.loan_yield          = loan_yield
        self.processing_fee      = processing_fee
        self.legal_fee           = legal_fee
        self.total_repayment     = total_repayment
        self.net_disbursement    = net_disbursement
        self.outstanding_balance = total_repayment

    @property
    def base_disbursement_amount(self) -> Decimal:
        """
        The payout before any top-up payoff. Resolved from loan_product.disbursement_type:
          - NET:  principal minus processing_fee/legal_fee (net_disbursement)
          - FULL: the full principal_amount
        """
        disbursement_type = getattr(
            self.loan_product, "disbursement_type", LoanProduct.DisbursementType.NET
        )
        if disbursement_type == LoanProduct.DisbursementType.FULL:
            return self._d(self.principal_amount)
        return self._d(self.net_disbursement)

    @property
    def disbursement_amount(self) -> Decimal:
        """
        The amount actually paid out to the member — what B2C sends and what the
        ledger debits. A top-up pays out less the old loan's balance it clears.
        """
        base = self.base_disbursement_amount
        if not self.topup_of_id:
            return base
        from loans.services.topup_service import payoff_for
        return max(base - payoff_for(self), Decimal("0.00"))

    def recalculate_outstanding_balance(self) -> None:
        """
        Aggregate outstanding balance from unpaid schedule rows.

        balance_remaining is a @property on LoanRepaymentSchedule — not a DB
        column — so Sum("balance_remaining") raises FieldError. Instead we
        annotate each row with BALANCE_REMAINING_EXPR and then Sum the annotation.

        Import BALANCE_REMAINING_EXPR from this module in any other file that
        needs the same calculation to keep the formula in one place.
        """
        result = (
            self.repayment_schedule
            .filter(is_paid=False)
            .annotate(bal=BALANCE_REMAINING_EXPR)
            .aggregate(total=Sum("bal"))
        )
        self.outstanding_balance = self._d(result["total"] or Decimal("0.00"))
        self.save(update_fields=["outstanding_balance"])

    def update_completion_status(self) -> None:
        has_any_schedule = self.repayment_schedule.exists()
        if not has_any_schedule:
            return
        still_unpaid = self.repayment_schedule.filter(is_paid=False).exists()
        just_cleared = False
        if not still_unpaid:
            just_cleared = self.loan_status != self.LoanStatus.CLOSED
            self.outstanding_balance = Decimal("0.00")
            self.payment_complete    = True
            self.loan_status         = self.LoanStatus.CLOSED
            logger.info("Loan %s fully paid — status set to CLOSED", self.application_ref)
        else:
            self.payment_complete = False
        self.save(update_fields=["outstanding_balance", "payment_complete", "loan_status"])
        if just_cleared and self.applicant_id and self.applicant.registration_fee_loan_id == self.pk:
            # The registration fee it carried is collected now.
            from members.services.registration_fee import sync
            sync(self.applicant)
        if just_cleared:
            # Loan-cleared commission for the staff member who followed it up.
            # Never raises. (A rollover or write-off closes a loan elsewhere, so earns nothing.)
            from commissions.services.commission_service import CommissionService
            CommissionService.on_loan_cleared(self)

    def apply_penalty(self, amount: Decimal) -> None:
        amount = self._d(amount)
        if amount <= 0:
            raise ValidationError("Penalty amount must be greater than zero.")
        self.loan_penalty        = self._d((self.loan_penalty or Decimal("0.00")) + amount)
        self.outstanding_balance = self._d((self.outstanding_balance or Decimal("0.00")) + amount)
        logger.info(
            "Loan %s: penalty KES %s applied | new outstanding: KES %s",
            self.application_ref, amount, self.outstanding_balance,
        )
        self.save(update_fields=["loan_penalty", "outstanding_balance"])

    def clean(self) -> None:
        super().clean()
        skip = getattr(self, "_skip_conflict_check", False)
        if self.principal_amount is not None and self.principal_amount <= 0:
            raise ValidationError({"principal_amount": "Principal amount must be greater than zero."})
        if self.interest_rate is not None and self.interest_rate < 0:
            raise ValidationError({"interest_rate": "Interest rate cannot be negative."})
        # A migrated client came in with no limit from the old system (0): no limit applies, the
        # product's amount range and the collateral cap (if set) do the work.
        no_limit = bool(self.applicant_id and self.applicant.legacy_position and not self.applicant.loan_limit)
        if (
            not skip
            and not no_limit
            and self.applicant_id
            and self.principal_amount
            and self.principal_amount > self.applicant.loan_limit
        ):
            raise ValidationError({"principal_amount": "Requested amount exceeds the member's loan limit."})
        if self.loan_status != self.LoanStatus.PENDING and not self.interest_rate:
            raise ValidationError({"interest_rate": "Interest rate must be set before progressing the loan."})
        # Organization-wide policy (settings.GovernanceSettings) — moved off
        # the per-product LoanProduct.allow_multiple_active_loans field so
        # it's one consistent rule for the whole tenant rather than
        # product-by-product. That model field still exists on LoanProduct
        # but is no longer read here or exposed on the product form.
        from settings.models.governance_settings import GovernanceSettings
        governance = GovernanceSettings.objects.first()
        allows_multiple = bool(governance and governance.allow_multiple_active_loans)
        # A top-up replaces the loan it tops up, so that loan is no conflict and
        # uses none of the limit (the top-up's own principal already includes it).
        if not self.pk and self.applicant_id and not skip and not allows_multiple:
            conflict = LoanApplication.objects.filter(
                applicant=self.applicant_id,
                loan_status__in=self.ACTIVE_STATUSES,
            ).exclude(pk=self.topup_of_id).exists()
            if conflict:
                raise ValidationError(
                    "This member already has an active or pending loan. "
                    "It must be closed before a new application can be submitted."
                )
        # With several loans allowed, the loan limit caps everything the member
        # owes, not each loan alone. Loans not yet disbursed count in full; running
        # loans count what's left, up to their principal (interest doesn't eat the limit).
        if not self.pk and self.applicant_id and not skip and allows_multiple and self.principal_amount and not no_limit:
            existing = LoanApplication.objects.filter(
                applicant=self.applicant_id, loan_status__in=self.ACTIVE_STATUSES,
            ).exclude(pk=self.topup_of_id).only("loan_status", "principal_amount", "outstanding_balance")
            running = {self.LoanStatus.DISBURSED, self.LoanStatus.ACTIVE}
            owed = sum(
                (min(l.outstanding_balance or Decimal("0"), l.principal_amount or Decimal("0"))
                 if l.loan_status in running else (l.principal_amount or Decimal("0"))
                 for l in existing),
                Decimal("0"),
            )
            room = max(self.applicant.loan_limit - owed, Decimal("0"))
            if self.principal_amount > room:
                raise ValidationError({"principal_amount": (
                    f"This member's loan limit is {self.applicant.loan_limit:,.0f} and their other loans "
                    f"already use {owed:,.0f}. The most they can borrow now is {room:,.0f}."
                )})

    def save(self, *args, **kwargs) -> None:
        skip_conflict_check = kwargs.pop("skip_conflict_check", False)
        force_clean         = kwargs.pop("force_clean", False)
        update_fields       = kwargs.get("update_fields")
        with transaction.atomic():
            if not self.application_ref:
                self.generate_application_ref()
            if not self.interest_rate and self.loan_product_id:
                self.interest_rate = getattr(self.loan_product, "interest_rate", None)
            if not self.pk and self.branch_id is None and self.applicant_id:
                self.branch_id = self.applicant.branch_id
            self._skip_conflict_check = skip_conflict_check
            run_clean = force_clean or (not self.pk and not update_fields)
            if run_clean:
                try:
                    self.full_clean()
                except ValidationError as e:
                    logger.error(
                        "Validation error saving LoanApplication %s: %s",
                        self.pk or "(new)", e.message_dict if hasattr(e, "message_dict") else e,
                    )
                    raise
            cleared = self._drop_stale_sub_status(update_fields)
            if cleared is not None and update_fields is not None:
                kwargs["update_fields"] = list(set(update_fields) | {"sub_status", "sub_status_set_on"})
            super().save(*args, **kwargs)
            if self.applicant_id and any(f.get("source") == "registration" for f in (self.extra_fees or [])):
                # This loan carries (or let go of) the client's registration fee.
                from members.services.registration_fee import claim
                claim(self)
            if cleared is not None:
                from loans.models.loan_audit_log import LoanAuditLog
                LoanAuditLog.record(
                    loan=self, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
                    description=f"Sub-status '{cleared.name}' cleared: the loan is now "
                                f"{self.get_loan_status_display()}.",
                    metadata={"sub_status_cleared": cleared.pk},
                )