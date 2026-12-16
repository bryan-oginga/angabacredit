"""
Updated Role Policy with Member-Specific Permissions

Add this to your existing role_policy.py
"""

ROLE_POLICY = {
    # =====================================================
    # business_admin (TENANT ADMIN)
    # =====================================================
    "business_admin": {
        "apps": [
            "members",
            "loans",
            "finance",
            "tenant_accounts",
            "staff",
            "integrations",
            "reports",
            "expenses",
            "client_admin",
            "analytics",
            "tenantaudit",
        ],
        "actions": ["add", "change", "view", "delete", "approve", "reject", "disburse", "activate", "deactivate", "rollover"],
        "custom_perms": [
            # Loan permissions
            "loans.approve_loanapplication",
            "loans.reject_loanapplication",
            "loans.disburse_loanapplication",
            "loans.view_loan_reports",

            # Finance report permissions
            "finance.view_repayment_reports",
            "finance.view_disbursement_reports",

            # ✅ Member permissions
            "members.can_add_member",
            "members.can_activate_member",
            "members.can_deactivate_member",
            "members.can_verify_kyc",
            "members.can_view_member_financials",
            "members.can_edit_member_financials",
        ],
        "is_staff": True,
        "is_superuser": False,
    },

    # =====================================================
    # CREDIT ADMIN — runs credit across every branch (no branch of their own)
    # =====================================================
    "credit_admin": {
        "apps": [
            "members",
            "loans",
            "finance",
            "tenant_accounts",
            "reports",
        ],
        "actions": ["add", "change", "view", "approve", "reject", "disburse", "activate", "deactivate", "rollover"],
        "custom_perms": [
            "loans.approve_loanapplication",
            "loans.reject_loanapplication",
            "loans.disburse_loanapplication",
            "loans.view_loan_reports",
            "finance.view_repayment_reports",
            "finance.view_disbursement_reports",
            "members.can_add_member",
            "members.can_activate_member",
            "members.can_deactivate_member",
            "members.can_verify_kyc",
            "members.can_view_member_financials",
            "members.can_edit_member_financials",
        ],
        "is_staff": True,
        "is_superuser": False,
    },

    # =====================================================
    # BRANCH MANAGER
    # =====================================================
    "branch_manager": {
        "apps": [
            "members",
            "loans",
            "finance",
            "tenant_accounts",
        ],
        "actions": ["add", "change", "view", "approve", "reject", "activate", "deactivate"],  # No delete, no disburse
        "custom_perms": [
            # Loan permissions
            "loans.approve_loanapplication",
            "loans.reject_loanapplication",
            "loans.view_loan_reports",

            # Finance report permissions
            "finance.view_repayment_reports",
            "finance.view_disbursement_reports",

            # ✅ Member permissions
            "members.can_add_member",
            "members.can_activate_member",
            "members.can_deactivate_member",
            "members.can_verify_kyc",
            "members.can_view_member_financials",
            "members.can_edit_member_financials",
        ],
        "is_staff": True,
        "is_superuser": False,
    },

    # =====================================================
    # LOAN OFFICER
    # =====================================================
    "loan_officer": {
        # "finance" was missing here even though the staff nav always linked
        # loan officers to Finance > Repayments and this role already carries
        # finance.view_*_reports custom_perms below — the coarse app-gate
        # (CanviewTransactions) 403'd every loan officer who clicked it.
        "apps": ["members", "loans", "finance"],
        "actions": ["add", "change", "view"],
        "custom_perms": [
            # Loan permissions
            "loans.view_loan_reports",

            # Finance report permissions
            "finance.view_repayment_reports",
            "finance.view_disbursement_reports",

            # ✅ Member permissions (limited)
            "members.can_add_member",
            "members.can_view_member_financials",
        ],
        "is_staff": True,
        "is_superuser": False,
    },

    # =====================================================
    # FIELD AGENT — recruits clients in the field. Registrations wait for
    # approval; the agent only ever sees the clients they registered
    # (lendpoint.common.scoping, agent_lookup).
    # =====================================================
    "agent": {
        "apps": ["members"],
        "actions": ["add", "view"],
        "custom_perms": [
            "members.can_add_member",
        ],
        "is_staff": True,
        "is_superuser": False,
    },

    # =====================================================
    # AUDITOR
    # =====================================================
    "auditor": {
        "apps": ["reports", "finance", "loans", "members"],
        "actions": ["view"],  # Read-only
        "custom_perms": [
            # ✅ Member permissions (view only)
            "members.can_view_member_financials",
        ],
        "is_staff": True,
        "is_superuser": False,
    },

    # =====================================================
    # INVESTOR
    # =====================================================
    "investor": {
        "apps": ["reports", "analytics"],
        "actions": ["view"],
        "custom_perms": [],  # No member access
        "is_staff": False,
        "is_superuser": False,
    },

    # =====================================================
    # MEMBER
    # =====================================================
    "member": {
        "apps": ["members"],  # Limited to own profile
        "actions": ["view"],   # Read-only
        "custom_perms": [],    # No special permissions
        "is_staff": False,
        "is_superuser": False,
    },
}


# ============================================================================
# CANONICAL APP/ACTION OPTIONS — union across every role's policy.
# Used to validate per-staff-member permission overrides (StaffAddSerializer,
# StaffUpdateSerializer) and to power the frontend permissions checklist, so
# there's a single source of truth instead of a second hardcoded list.
# ============================================================================

ALL_KNOWN_APPS = sorted({app for policy in ROLE_POLICY.values() for app in policy.get("apps", [])})
ALL_KNOWN_ACTIONS = sorted({action for policy in ROLE_POLICY.values() for action in policy.get("actions", [])})


def get_role_defaults(role: str) -> dict:
    """Returns {"apps": [...], "actions": [...]} for a role, or empty lists if unknown."""
    policy = ROLE_POLICY.get(role, {})
    return {"apps": policy.get("apps", []), "actions": policy.get("actions", [])}


# ============================================================================
# PER-MODULE PERMISSIONS — what TenantUser.permissions holds and every
# TenantPolicyPermission / can() check reads.
#
# Replaces the allowed_apps × allowed_actions cross-product, where ticking
# "Add" for Clients also granted "Add" on every other ticked app. Each module
# lists only the actions that mean something there, and each action is
# enforced by at least one API view (grep for can("<module>", ...)).
#
# business_admin always has every permission (TenantUser.has_module_perm),
# and the areas in ADMIN_ONLY_AREAS stay admin-only: anyone who can manage
# staff could grant themselves anything, so delegating them is meaningless.
#
# "feature" is the plan feature the module needs (frontend hides the module
# when the tenant's plan doesn't include it) — None = always available.
# ============================================================================

# Each report is its own permission, so an admin picks exactly which reports
# a branch manager or officer sees (reports are scoped to their branch either
# way). Keys match the report pages; the pack reports' keys are their URL
# slugs with "-" → "_" (loans.api.views.portfolio_reports.REPORTS), the CBK
# returns share one key. "export" downloads any report they can open.
REPORT_ACTIONS = [
    ("overview", "Portfolio Overview"),
    ("executive", "Executive Analytics"),
    ("loan_book", "Loan Book"),
    ("closed_loans", "Closed Loans"),
    ("collections", "Collections Report"),
    ("arrears", "Loan Arrears"),
    ("par", "Portfolio at Risk"),
    ("borrowers", "Borrower Report"),
    ("disbursements", "Disbursement Report"),
    ("topups", "Top-ups"),
    ("collection_rate", "Collection Rate"),
    ("mpesa_repayments", "Repayments by Method (MTN, Airtel, bank, cash)"),
    ("inactive_customers", "Inactive Customers"),
    ("outstanding_balance", "Outstanding Loan Balance"),
    ("disbursed_summary", "Disbursed per Month"),
    ("income_per_officer", "Income per Loan Officer"),
    ("income_statement", "Income Statement"),
    ("expected_income", "Expected vs Actual Income"),
    ("branches", "Branch Performance"),
    ("loan_products", "Product Performance"),
    ("loan_officers", "Loan Officer Performance"),
    ("fees", "Fees"),
    ("written_off", "Written-Off Loans"),
    ("sold_collateral", "Sold Collateral"),
    ("daily", "Daily Report"),
    ("monthly", "Monthly Report"),
    ("cbk", "CBK returns (classification, loan register, summary)"),
    ("profit_and_loss", "Profit & Loss"),
    ("export", "Export reports to Excel / PDF"),
]
REPORT_KEYS = [k for k, _ in REPORT_ACTIONS]
# A branch manager's starting set — the branch's own portfolio and collections.
BRANCH_REPORTS = ["overview", "loan_book", "closed_loans", "collections", "arrears", "par", "borrowers",
                  "disbursements", "export"]


def report_key(pack_slug: str) -> str:
    """Pack report URL slug → its permission key (all CBK returns share "cbk")."""
    if pack_slug.startswith("cbk-"):
        return "cbk"
    # Repayments by Method grew out of Mobile Money Repayments and shares its permission.
    if pack_slug == "repayments-by-method":
        return "mpesa_repayments"
    return pack_slug.replace("-", "_")


PERMISSION_CATALOG = [
    {
        "key": "members", "label": "Clients", "feature": None,
        "description": "Client register, KYC documents, guarantors and next of kin.",
        "actions": [
            ("view", "View clients"),
            ("add", "Register clients"),
            ("change", "Edit client details"),
            ("delete", "Delete clients"),
            ("activate", "Activate & reactivate"),
            ("deactivate", "Deactivate"),
            ("registration_fee", "Receive registration fees"),
        ],
    },
    {
        "key": "loans", "label": "Loans", "feature": "loans",
        "description": "Loan applications, the loan calendar and every step of the loan lifecycle.",
        "actions": [
            ("view", "View loans"),
            ("add", "Create applications"),
            ("change", "Edit applications"),
            ("delete", "Delete pending applications"),
            ("approve", "Approve"),
            ("reject", "Reject & flag for review"),
            ("crb_check", "Run credit bureau (CRB) checks"),
            ("disburse", "Disburse"),
            ("repay", "Record repayments"),
            ("verify_repayment", "Approve repayments recorded by others"),
            ("verify_actions", "Approve write-offs, waivers, charges, cash disbursements, collateral, limit changes and rollovers by others"),
            ("rollover", "Roll over"),
            # On no role by default: an admin grants it per person (Town Credit, 2026-12-07).
            ("topup", "Top up running loans"),
            ("write_off", "Write off"),
            ("change_sub_status", "Change a loan's sub-status (Legal, Fraud…)"),
            ("waive_penalty", "Waive penalties"),
            ("charge", "Add penalties & fees by hand"),
            ("import", "Import loan book"),
        ],
    },
    {
        "key": "loan_products", "label": "Loan products", "feature": "loans",
        "description": "Interest, limits, fees and repayment terms offered to clients.",
        "actions": [
            ("view", "View products"),
            ("add", "Create products"),
            ("change", "Edit products"),
            ("delete", "Delete products"),
        ],
    },
    {
        "key": "finance", "label": "Money in & out", "feature": None,
        "description": "Repayments, disbursements and the full transaction ledger.",
        "actions": [
            ("view_repayments", "View repayments"),
            ("view_disbursements", "View disbursements"),
            ("view_all", "View all transactions & ledgers"),
        ],
    },
    {
        "key": "collection_sheets", "label": "Collection sheets", "feature": "collection_sheets",
        "description": "Daily due and overdue lists for field collection.",
        "actions": [
            ("view", "View sheets"),
            ("remind", "Send SMS reminders"),
            # Matters only where Settings limits credit admins to their own loans: collectors
            # who work every branch keep the full list (Town Credit, 2026-12-14).
            ("view_all", "See every loan, not only their own"),
        ],
    },
    {
        "key": "messaging", "label": "Bulk SMS", "feature": None,
        "description": "Send one SMS to a list of clients (due, overdue, inactive, all…) and see past sends.",
        "actions": [
            ("view", "View sent messages & templates"),
            ("send", "Send bulk SMS & manage templates"),
        ],
    },
    {
        "key": "groups", "label": "Group lending", "feature": "group_lending",
        "description": "Lending groups, their members, meetings and security savings.",
        "actions": [
            ("view", "View groups & savings"),
            ("add", "Create groups & add members"),
            ("change", "Edit groups & remove members"),
            ("collect", "Record meetings & savings deposits"),
            ("withdraw", "Refund savings & apply them to loans"),
        ],
    },
    {
        "key": "expenses", "label": "Expenses", "feature": "accounting",
        "description": "Operating expenses and expense categories.",
        "actions": [
            ("view", "View expenses"),
            ("add", "Record expenses"),
            ("change", "Edit expenses"),
            ("delete", "Delete expenses"),
            ("approve", "Approve expenses"),
        ],
    },
    {
        "key": "accounting", "label": "Accounting books", "feature": "accounting_advanced",
        "description": "Chart of accounts, journals and financial statements.",
        "actions": [
            ("view", "View books & statements"),
            ("add", "Post journals & manage accounts"),
        ],
    },
    {
        "key": "reconciliation", "label": "Reconciliation", "feature": "reconciliation",
        "description": "Unmatched payments, matching, refunds and wallet top-ups.",
        "actions": [
            ("view", "View reconciliation"),
            ("reconcile", "Match & refund payments"),
        ],
    },
    {
        "key": "reports", "label": "Reports", "feature": "reports_basic",
        "description": "One tick per report. Branch staff only ever see their own branch's figures in them.",
        "actions": REPORT_ACTIONS,
    },
    {
        "key": "targets", "label": "Targets & performance", "feature": "staff_management",
        "description": "Loan officer performance and monthly collection targets.",
        "actions": [
            ("view", "View staff performance"),
            ("change", "Set collection targets"),
        ],
    },
    {
        "key": "commissions", "label": "Commissions", "feature": None,
        "description": "What clients and staff earn for bringing in new clients. Everyone still sees their own.",
        "actions": [
            ("view", "View everyone's commissions"),
            ("pay", "Record payments & cancel commissions"),
        ],
    },
    {
        "key": "payroll", "label": "Payroll", "feature": "payroll",
        "description": "Employees, salaries, payslips, P9s and statutory returns. Everyone on the payroll still sees their own payslips.",
        "actions": [
            ("view", "View salaries, payslips & returns"),
            ("change", "Edit employees, allowances & deductions; prepare payrolls"),
            ("approve", "Approve payrolls"),
            ("pay", "Mark payrolls paid & email payslips"),
        ],
    },
    {
        "key": "hrm", "label": "HR", "feature": "payroll",
        "description": "Leave, staff documents, performance reviews and disciplinary records. Everyone on the payroll still requests their own leave.",
        "actions": [
            ("view", "View HR records & leave"),
            ("change", "Edit documents, reviews, disciplinary records & leave balances"),
            ("approve_leave", "Approve & reject leave"),
        ],
    },
    {
        "key": "shareholders", "label": "Shareholders & dividends", "feature": None,
        "description": "The owners: share register, dividend declarations and payouts.",
        "actions": [
            ("view", "View the share register & dividends"),
            ("change", "Add shareholders, issue & transfer shares"),
            ("approve", "Declare & approve dividends"),
            ("pay", "Prepare & mark dividend payouts paid"),
        ],
    },
    {
        "key": "insights", "label": "AI insights", "feature": "ai_insights",
        "description": "AI financial and identity insights on clients.",
        "actions": [
            ("view", "View insights"),
            ("change", "Apply AI scores & loan limits"),
        ],
    },
    {
        "key": "documents", "label": "Documents", "feature": None,
        "description": "Organisation documents library.",
        "actions": [
            ("view", "View documents"),
            ("add", "Upload & edit documents"),
            ("delete", "Delete documents"),
        ],
    },
    {
        "key": "inquiries", "label": "Customer inquiries", "feature": None,
        "description": "Messages sent from the website's contact form (Support page), answered by email from the support address.",
        "actions": [
            ("view", "Read inquiries"),
            ("reply", "Reply to, close & reopen inquiries"),
        ],
    },
    {
        "key": "tenantaudit", "label": "Audit trail", "feature": None,
        "description": "Organisation-wide activity and access logs. Everyone still sees the history on records they can open.",
        "actions": [
            ("view", "View full audit trail"),
        ],
    },
]

ADMIN_ONLY_AREAS = [
    "Staff management", "Branches", "Organization settings",
    "Integrations", "Automations", "Billing",
]

MODULE_ACTIONS = {m["key"]: [a for a, _ in m["actions"]] for m in PERMISSION_CATALOG}

# Rights that can be taken away from an individual business_admin
# (TenantUser.admin_restrictions). Everything else an admin can always do.
# Only an admin who still holds "admins.manage" can change these, and never
# for themselves.
ADMIN_RIGHTS = [
    ("loans.approve", "Approve loans", "Approve loan applications."),
    ("loans.disburse", "Disburse loans",
     "Send loans by M-Pesa, bank or Kopo Kopo, retry failed payouts and record cash disbursements."),
    ("loans.correct_approved", "Correct approved loans",
     "Return an approved loan to pending, before it's paid out, to fix its charges, term or amount."),
    ("admins.manage", "Manage other admins",
     "Add admins, change other admins' details, phone, email and rights, and suspend or remove them."),
    # Salaries are private: switching this off takes away the whole payroll
    # module (every payroll action), not just viewing — see has_module_perm.
    ("payroll.view", "Payroll",
     "See and run payroll: employees, salaries, payslips, P9s and statutory returns."),
]
ADMIN_RIGHT_KEYS = [k for k, _, _ in ADMIN_RIGHTS]
# Rights that only mean something when the tenant has the feature; the staff
# screens hide them otherwise.
ADMIN_RIGHT_FEATURES = {"payroll.view": "payroll"}
# Rights a newly added admin starts WITHOUT, so the owner grants them on purpose.
NEW_ADMIN_RESTRICTIONS = ["payroll.view"]
# A restriction that takes away a whole module rather than one action.
MODULE_WIDE_RESTRICTIONS = {"payroll.view": "payroll"}


def clean_admin_restrictions(raw) -> list:
    """Validates the list of rights to take away from an admin; raises ValueError."""
    import json
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "[]")
        except ValueError:
            raise ValueError("Admin restrictions must be a list.")
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Admin restrictions must be a list.")
    unknown = set(raw) - set(ADMIN_RIGHT_KEYS)
    if unknown:
        raise ValueError(f"Unknown admin right(s): {', '.join(sorted(unknown))}")
    return [k for k in ADMIN_RIGHT_KEYS if k in raw]

_ALL = {key: list(actions) for key, actions in MODULE_ACTIONS.items()}

# Mirrors what each role could already do before per-module permissions
# existed (role-checked views included), so nobody gains or loses access
# on upgrade. tenant_accounts/migrations/0006 holds a frozen copy.
ROLE_PERMISSION_DEFAULTS = {
    "business_admin": _ALL,
    # Head of credit across all branches: the whole loan lifecycle, including
    # approving what loan officers submit. Staff, settings and billing stay
    # admin-only (ADMIN_ONLY_AREAS).
    "credit_admin": {
        "members": ["view", "add", "change", "activate", "deactivate", "registration_fee"],
        "loans": ["view", "add", "change", "approve", "reject", "crb_check", "disburse", "repay",
                  "verify_repayment", "verify_actions", "rollover", "write_off", "change_sub_status",
                  "waive_penalty", "charge"],
        "loan_products": ["view"],
        "finance": ["view_repayments", "view_disbursements", "view_all"],
        "collection_sheets": ["view", "remind"],
        "messaging": ["view", "send"],
        "groups": ["view", "add", "change", "collect", "withdraw"],
        "accounting": ["view"],
        "reconciliation": ["view", "reconcile"],
        "reports": list(REPORT_KEYS),
        "documents": ["view"],
    },
    # A loan officer who sees the whole branch, can activate its clients and
    # read its reports. Sensitive rights — approving or rejecting loans,
    # waiving penalties, adding charges, reconciliation, accounting — are off
    # until an admin grants them to the person (2026-12-03, Town Credit).
    "branch_manager": {
        "members": ["view", "add", "change", "activate", "registration_fee"],
        "loans": ["view", "add", "change", "crb_check", "repay"],
        "loan_products": ["view"],
        "finance": ["view_repayments", "view_disbursements"],
        "collection_sheets": ["view", "remind"],
        "groups": ["view", "add", "change", "collect"],
        "reports": list(BRANCH_REPORTS),
        "documents": ["view"],
    },
    "loan_officer": {
        "members": ["view", "add", "change", "registration_fee"],
        "loans": ["view", "add", "change", "crb_check", "repay"],
        "loan_products": ["view"],
        "finance": ["view_repayments"],
        "collection_sheets": ["view", "remind"],
        "groups": ["view", "add", "change", "collect"],
        "documents": ["view"],
    },
    # Register clients and see the ones they registered. Anything more
    # (editing, documents, loans) is the admin's call per agent.
    "agent": {
        "members": ["view", "add"],
    },
    "auditor": {
        "members": ["view"],
        "loans": ["view"],
        "loan_products": ["view"],
        "finance": ["view_repayments", "view_disbursements", "view_all"],
        "collection_sheets": ["view"],
        "messaging": ["view"],
        "groups": ["view"],
        "accounting": ["view"],
        "reconciliation": ["view"],
        "reports": list(REPORT_KEYS),
        "documents": ["view"],
        "tenantaudit": ["view"],
    },
    "investor": {
        "reports": ["overview", "executive", "par", "income_statement", "export"],
        "insights": ["view"],
    },
    "member": {},
}


def get_role_permission_defaults(role: str) -> dict:
    """{module: [actions]} a new staff member on this role starts with."""
    return {k: list(v) for k, v in ROLE_PERMISSION_DEFAULTS.get(role, {}).items()}


def clean_permissions(raw) -> dict:
    """
    Validates a {module: [actions]} map from the staff forms. Raises
    ValueError naming the first unknown module/action; drops empty modules
    and keeps each module's actions in catalog order.
    """
    if not isinstance(raw, dict):
        raise ValueError("Permissions must be an object of {area: [actions]}.")
    cleaned = {}
    for module, actions in raw.items():
        if module not in MODULE_ACTIONS:
            raise ValueError(f"Unknown area: {module}")
        if not isinstance(actions, (list, tuple)):
            raise ValueError(f"Actions for {module} must be a list.")
        unknown = set(actions) - set(MODULE_ACTIONS[module])
        if unknown:
            raise ValueError(f"Unknown action(s) for {module}: {', '.join(sorted(unknown))}")
        ordered = [a for a in MODULE_ACTIONS[module] if a in actions]
        if ordered:
            cleaned[module] = ordered
    return cleaned


# ============================================================================
# PERMISSION MATRIX REFERENCE
# ============================================================================

"""
MEMBER MANAGEMENT PERMISSIONS MATRIX:

Action                          | bussiness_admin | Branch Mgr | Loan Officer | Auditor | Investor | Member
--------------------------------|-------|------------|--------------|---------|----------|--------
Add Member                      | ✅    | ✅         | ✅           | ❌      | ❌       | ❌
Edit Member (Basic Info)        | ✅    | ✅         | ✅           | ❌      | ❌       | ❌
Edit Member (Financials)        | ✅    | ✅         | ❌           | ❌      | ❌       | ❌
Delete Member                   | ✅    | ❌         | ❌           | ❌      | ❌       | ❌
View All Members                | ✅    | ✅         | ✅           | ✅      | ❌       | ❌
View Member Financials          | ✅    | ✅         | ✅           | ✅      | ❌       | ✅ (self)
Activate/Deactivate Member      | ✅    | ✅         | ❌           | ❌      | ❌       | ❌
Verify KYC                      | ✅    | ✅         | ❌           | ❌      | ❌       | ❌

LOAN PERMISSIONS:

Action                          | bussiness_admin | Branch Mgr | Loan Officer | Auditor | Investor | Member
--------------------------------|-------|------------|--------------|---------|----------|--------
Approve Loan                    | ✅    | ✅         | ❌           | ❌      | ❌       | ❌
Reject Loan                     | ✅    | ✅         | ❌           | ❌      | ❌       | ❌
Disburse Loan                   | ✅    | ❌         | ❌           | ❌      | ❌       | ❌
View Loan Reports               | ✅    | ✅         | ✅           | ✅      | ✅       | ❌
"""


# ============================================================================
# HELPER FUNCTION TO CHECK PERMISSIONS
# ============================================================================

def has_member_permission(tenant_user, permission_type):
    """
    Check if tenant_user has specific member permission.
    
    Args:
        tenant_user: TenantUser instance
        permission_type: str, one of:
            - 'add', 'change', 'view', 'delete'
            - 'can_add_member', 'can_activate_member', etc.
    
    Returns:
        bool
    """
    role = tenant_user.role
    policy = ROLE_POLICY.get(role, {})
    
    # Check basic actions
    if permission_type in ['add', 'change', 'view', 'delete']:
        return permission_type in policy.get('actions', [])
    
    # Check custom permissions
    custom_perms = policy.get('custom_perms', [])
    full_perm = f"members.{permission_type}"
    
    return full_perm in custom_perms


def get_allowed_member_actions(tenant_user):
    """
    Get list of allowed member actions for a user.
    
    Returns:
        dict: {
            'can_add': bool,
            'can_edit': bool,
            'can_delete': bool,
            'can_view': bool,
            'can_activate': bool,
            'can_verify_kyc': bool,
            'can_view_financials': bool,
        }
    """
    role = tenant_user.role
    policy = ROLE_POLICY.get(role, {})
    
    return {
        'can_add': 'add' in policy.get('actions', []),
        'can_edit': 'change' in policy.get('actions', []),
        'can_delete': 'delete' in policy.get('actions', []),
        'can_view': 'view' in policy.get('actions', []),
        'can_activate': 'members.can_activate_member' in policy.get('custom_perms', []),
        'can_deactivate': 'members.can_deactivate_member' in policy.get('custom_perms', []),
        'can_verify_kyc': 'members.can_verify_kyc' in policy.get('custom_perms', []),
        'can_view_financials': 'members.can_view_member_financials' in policy.get('custom_perms', []),
        'can_edit_financials': 'members.can_edit_member_financials' in policy.get('custom_perms', []),
    }


# ============================================================================
# USAGE IN VIEWS
# ============================================================================

"""
from tenant_accounts.policy.role_policy import get_allowed_member_actions

def my_view(request):
    tenant_user = request.tenant_user
    permissions = get_allowed_member_actions(tenant_user)
    
    if not permissions['can_add']:
        return Response(
            {"detail": "You don't have permission to add members"},
            status=403
        )
    
    # Proceed with member creation...
"""