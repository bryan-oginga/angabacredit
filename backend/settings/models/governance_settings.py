from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from decimal import Decimal
import logging

logger = logging.getLogger(__name__)

PAYMENT_ACCOUNT_BUILTINS = ["loan_ref", "id_number", "membership_number", "phone"]


def default_payment_account_formats():
    return list(PAYMENT_ACCOUNT_BUILTINS)


class GovernanceSettings(models.Model):
    """Member approval and governance settings"""

    allow_self_registration = models.BooleanField(default=True)
    # Clients apply for loans themselves on the web client portal
    # (portal/api/views/loan_apply.py). Never in the mobile app.
    allow_online_loan_applications = models.BooleanField(
        default=True,
        help_text="Clients can apply for a loan from the web client portal. Off: only staff enter applications.",
    )

    overdue_strategy = models.CharField(
        max_length=20,
        choices=[
            ("penalty",    "Apply Penalty Automatically"),
            ("rollover",   "Flag for Rollover — No Penalty"),
            ("per_member", "Per Member/Client — Use Each Member's Override"),
        ],
        default="penalty",
        help_text="What happens automatically after the grace period expires on an overdue loan.",
    )

    max_loan_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('1000000.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    min_loan_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('1000.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )

    allow_multiple_active_loans = models.BooleanField(
        default=False,
        help_text=(
            "Organization-wide policy: when off (default), a client with an "
            "existing active/pending loan must close it before a new "
            "application can be submitted, for every loan product. Moved "
            "here from a per-product toggle so it's one consistent rule "
            "across the organization rather than product-by-product."
        ),
    )

    # Clients with several open loans: which one a payment that doesn't name
    # a loan (paybill account = national ID) goes to — and, with spill-over,
    # where the rest of it goes once that loan is paid off. A payment naming
    # the loan (account = loan ref, e.g. LN26006) always goes to that loan.
    class RepaymentOrder(models.TextChoices):
        NEWEST = "newest", "Newest loan first"
        OLDEST = "oldest", "Oldest loan first"
        MOST_OVERDUE = "most_overdue", "Most overdue loan first"

    repayment_allocation_order = models.CharField(
        max_length=20, choices=RepaymentOrder.choices, default=RepaymentOrder.NEWEST,
    )
    spill_over_repayments = models.BooleanField(
        default=False,
        help_text="Apply what's left after a loan is paid off to the client's other open loans "
                  "(in repayment_allocation_order) before crediting their balance.",
    )

    # Maker-checker: repayments recorded by staff without loans.verify_repayment
    # wait as PendingRepayment until someone with it approves; only then do they
    # touch the schedule and the ledger.
    require_repayment_approval = models.BooleanField(
        default=False,
        help_text="Repayments recorded by staff need approval before they post to the loan.",
    )
    # M-Pesa repayments and payouts keyed in by staff need their transaction code.
    require_mpesa_code = models.BooleanField(
        default=False,
        help_text="M-Pesa repayments and payouts recorded by staff must carry the transaction code.",
    )
    # Day-based terms count the release day as day 1 (as Loandisk does): a 15-day loan released on
    # 20 Nov is due 4 Dec, not 5 Dec. Month-based terms are unaffected.
    count_release_day = models.BooleanField(
        default=False,
        help_text="Loans with terms in days or weeks count the release day as day 1.",
    )
    # Days past due count the due date as day 1 (Loandisk practice): due 26 Nov is 7 days past due
    # on 2 Dec, not 6. Grace days count the same way, so a 7-day grace ends on 2 Dec and the
    # at-maturity action runs on 3 Dec.
    count_due_date = models.BooleanField(
        default=False,
        help_text="Days past due (and grace days) count the due date as day 1.",
    )
    # Account managers: on, a loan officer sees only the clients they manage (Member.account_manager),
    # plus clients they registered that have no manager yet. Off (default): branch scoping only.
    officers_see_own_clients_only = models.BooleanField(
        default=False,
        help_text="Loan officers see only the clients they are account manager for.",
    )
    # Off (default): a loan officer sees only the loans assigned to them. On: every
    # loan in their branch (branch managers always do). See lendpoint.common.scoping.
    loan_officers_see_branch_loans = models.BooleanField(
        default=False,
        help_text="Loan officers see all loans in their branch, not only the ones assigned to them.",
    )
    # On: a credit admin's collection sheets list only the loans assigned to them (Town
    # Credit, whose credit admins each collect their own). Off (default): every loan.
    credit_admins_own_collection_sheet = models.BooleanField(
        default=False,
        help_text="Credit admins' collection sheets show only the loans assigned to them.",
    )
    # Other actions that need a second person (loans.models.ActionApproval.Kind values):
    # write_off, waive_penalty, charge, manual_disbursement, collateral_sale,
    # collateral_release, limit_change. Staff with loans.verify_actions go straight through.
    approval_required_actions = models.JSONField(default=list, blank=True)
    # Strict maker-checker: the ticked actions go to approval for everyone, approvers and the
    # business admin included, so no one both does and approves the same action.
    approvers_need_second_person = models.BooleanField(default=False)

    # Refuse a disbursement bigger than the money the books say is available
    # (cash, bank and M-Pesa account balances, less payouts still in flight).
    # Needs Accounting on. Opt-in: a lender whose books lack opening cash
    # would otherwise be blocked from lending.
    limit_disbursement_to_funds = models.BooleanField(
        default=False,
        help_text="Block a disbursement larger than the available cash, bank and M-Pesa balances.",
    )

    daily_disbursement_cap = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text=(
            "Maximum total KES disbursed across all loans in a single tenant-local "
            "day. Blank/null means no cap is enforced — left unset by default so no "
            "existing tenant is silently blocked; set explicitly to opt in."
        ),
    )

    # Financial Insight AI — how the recommended limit is sized
    # (insights/services/credit_score_service.py).
    insights_first_loan_cap = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('50000.00'),
        validators=[MinValueValidator(Decimal('1000.00'))],
        help_text=(
            "Largest first loan the statement analysis recommends, for its best "
            "score band. Lower bands get a share of it (e.g. 60% at scores 60-74)."
        ),
    )
    insights_monthly_interest_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('20.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
        help_text=(
            "Monthly interest (%) on the one-month loan the recommended limit is "
            "sized for. The limit leaves room to repay principal plus this interest."
        ),
    )

    # Loan risk classification for the CBK reports — bands by days in arrears and
    # the minimum provision for each. Empty = CBK Prudential Guideline CBK/PG/04
    # (loans.services.loan_classification.CBK_DEFAULT). Each band:
    # {"label", "from_days", "provision_pct", "non_performing"}; a band runs to
    # the day before the next one starts.
    loan_classification = models.JSONField(default=list, blank=True)
    # Show the CBK reports (Reports menu + report pack) and the portfolio
    # classification in the System Audit Report. Off by default — most lenders
    # aren't CBK-regulated.
    cbk_reports_enabled = models.BooleanField(default=False)

    # Commissions (see the commissions app). Earned once per new client: by
    # the client who referred them (Member.referred_by) and by the staff member
    # who brought them in (Member.referred_by_staff). Each side is a flat amount
    # or a % of the new client's first loan principal (only with the first_loan
    # trigger — there's no loan at activation). Both off by default. Changing an
    # amount never rewrites commissions already earned.
    class CommissionTrigger(models.TextChoices):
        ACTIVATION = "activation", "When the client is activated"
        FIRST_LOAN = "first_loan", "When the client's first loan is disbursed"

    commission_trigger = models.CharField(
        max_length=20, choices=CommissionTrigger.choices, default=CommissionTrigger.FIRST_LOAN,
    )
    class CommissionType(models.TextChoices):
        FLAT    = "flat",    "Flat amount"
        PERCENT = "percent", "% of first loan"

    client_commissions_enabled = models.BooleanField(default=False)
    client_commission_type = models.CharField(
        max_length=10, choices=CommissionType.choices, default=CommissionType.FLAT,
    )
    client_commission_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Earned by a client for each new client they refer (amount, or % of the first loan).",
    )
    staff_commissions_enabled = models.BooleanField(default=False)
    staff_commission_type = models.CharField(
        max_length=10, choices=CommissionType.choices, default=CommissionType.FLAT,
    )
    staff_commission_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Earned by a staff member for each new client they bring in (amount, or % of the first loan).",
    )
    # Staff dashboard layout, set by an admin for the whole workspace. The four
    # "Today" cards always show; these add the loan book and clients row, the portfolio
    # row (OLB, PAR, arrears, collection rate) and the recent transactions table.
    dashboard_book_cards = models.BooleanField(default=False)
    dashboard_portfolio_cards = models.BooleanField(default=False)
    dashboard_recent_transactions = models.BooleanField(default=True)

    # Payment account numbers (loans.services.payment_accounts): which account
    # formats a paybill/bank payment is matched by. Built-ins: loan_ref,
    # id_number (also ID + a short tag, 22835019LN), membership_number, phone
    # (also phone + a short tag). Custom: templates with {id} {phone} {loan}
    # {member}, e.g. "{id}#REPO", "LN-{id}". payment_account_display is what
    # reminders tell clients to pay with: a built-in key or one of the templates.
    payment_account_formats = models.JSONField(default=default_payment_account_formats, blank=True)
    payment_account_custom = models.JSONField(default=list, blank=True)
    payment_account_display = models.CharField(max_length=60, default="id_number", blank=True)

    # Optional referral target (0 = off), per side, flat amount only: instead of
    # the amount per new client, the earner gets the amount once for every this
    # many new clients they bring in (counted all-time). With 3 and 1,000: three
    # new clients earn 1,000, six earn 2,000.
    client_commission_target = models.PositiveIntegerField(default=0)
    staff_commission_target = models.PositiveIntegerField(default=0)
    # Optional monthly target: a staff member who brings in this many clients in
    # a calendar month earns staff_target_bonus once for that month. 0 = no target.
    staff_monthly_client_target = models.PositiveIntegerField(default=0)
    staff_target_bonus = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    # Loan-cleared commission: the staff member who owns a loan (the assignee,
    # else the client's account manager, else who registered the client) earns
    # this once per loan when it is fully repaid. Separate from the new-client
    # commission, so field agents can earn for bringing a client in AND for
    # following the loan up until it is cleared. Flat, or % of the loan principal.
    # A loan closed by a rollover or written off earns nothing.
    loan_cleared_commission_enabled = models.BooleanField(default=False)
    loan_cleared_commission_type = models.CharField(
        max_length=10, choices=CommissionType.choices, default=CommissionType.FLAT,
    )
    loan_cleared_commission_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Earned by the loan's staff owner when a loan is fully repaid (amount, or % of the principal).",
    )
    # Interest commission: on every repayment, the loan's staff owner (same rule
    # as above) earns this % of the interest that payment collected, at once —
    # no month-end run. A reversed repayment cancels it while it's still unpaid.
    interest_commission_enabled = models.BooleanField(default=False)
    interest_commission_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
        help_text="% of the interest in each repayment, earned by the loan's staff owner.",
    )

    # Client details that must be filled in (members.services.required_fields):
    # checked when staff register a client on the web, and before any client
    # is activated (agents register from the app, which can't take photos or
    # location). Empty = only name and phone, as before.
    required_client_fields = models.JSONField(default=list, blank=True)
    # Details left off the registration form (same keys). Never overlaps the required ones.
    hidden_client_fields = models.JSONField(default=list, blank=True)
    # Employment choices on the registration form; empty = all of them.
    client_employment_types = models.JSONField(default=list, blank=True)
    # Labels staff can put on a client ("Individual", "Group"); empty = the form doesn't ask.
    client_account_types = models.JSONField(default=list, blank=True)
    # Guarantor details staff must fill in on a loan application (loans.services.guarantor_rules).
    required_guarantor_fields = models.JSONField(default=list, blank=True)
    # Off = staff and the partner API can activate a client whose KYC isn't
    # marked verified (lenders who check ID outside LendPoint).
    kyc_required_for_activation = models.BooleanField(
        default=True,
        help_text="When on, a client's KYC must be marked verified before they can be activated.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Governance Settings"
        verbose_name_plural = "Governance Settings"

    def __str__(self):
        return "Governance Settings"