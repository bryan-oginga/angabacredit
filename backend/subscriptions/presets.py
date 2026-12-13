"""
Plan feature presets and wizard plan-mapping logic.

PLAN_PRESETS: maps plan slug → { features, labels }
  features: feature_key → bool
  labels:   label_key   → display string

WIZARD_PLAN_MAP: maps wizard answer tuple → plan slug
  Keys are (org_type, lends_money, members_save, repayment, multi_branch)
  Values are plan slugs matching SubscriptionPlan.name.lower()
"""

# ── Feature key registry ──────────────────────────────────────────────────────
# These keys must match feature_key on Feature model rows AND nav item
# feature_key props in the frontend navigation config.

PLAN_PRESETS = {
    "microfinance": {
        "features": {
            "loans":               True,
            "accounting":          True,
            "accounting_advanced": False,
            "reconciliation":      True,
            "ai_insights":         True,
            "staff_management":    True,
            "multi_branch":        False,
            "ussd":                True,   # all plans: bring your own USSD code (2026-11-03)
            "payroll":             False,
            "api_access":          False,
            "group_lending":       False,
            "custom_branding":     True,
            "mobile_app":          True,
            "member_portal":       True,
            "automations":         True,
            "integrations":        True,
            "bank_integrations":   True,   # all plans (decided 2026-11-03)
            "reports_basic":       True,
            "reports_advanced":    False,  # Pro: products/officers/fees/daily/monthly reports
            "loan_officer_app":    True,
            "collection_sheets":   True,
            "multicurrency":       True,
            "sasra_compliance":    False,
            "crb_reporting":       False,  # Pro: CRB checks (Metropol, TransUnion, Creditinfo)
            "cbk_reporting":       False,  # Pro: CBK classification, loan register and return summary
            "officer_assignment":  True,
            "third_party_reports": False,
            "dedicated_support":   False,
        },
        "addons": [],
        "labels": {
            "member":            "Client",
            "members":           "Clients",
            "organization_type": "Microfinance",
        },
    },
    "professional": {
        "features": {
            "loans":               True,
            "accounting":          True,
            "accounting_advanced": True,
            "reconciliation":      True,
            "ai_insights":         True,
            "staff_management":    True,
            "multi_branch":        True,
            "ussd":                True,   # all plans: bring your own USSD code (2026-11-03)
            "payroll":             True,   # HR/payroll on Professional by default (2026-11-30)
            "api_access":          True,   # trials included (2026-11-30)
            "group_lending":       True,
            "custom_branding":     True,
            "mobile_app":          True,
            "member_portal":       True,
            "automations":         True,
            "integrations":        True,
            "bank_integrations":   True,   # all plans (decided 2026-11-03)
            "reports_basic":       True,
            "reports_advanced":    True,
            "loan_officer_app":    True,
            "collection_sheets":   True,
            "multicurrency":       True,
            "sasra_compliance":    False,
            "crb_reporting":       True,   # Pro: CRB checks on the lender's own bureau subscription
            "cbk_reporting":       True,
            "officer_assignment":  True,
            "third_party_reports": False,
            "dedicated_support":   False,
        },
        "addons": [],
        "labels": {
            "member":            "Client",
            "members":           "Clients",
            "organization_type": "Microfinance",
        },
    },
    "enterprise": {
        "features": {
            "loans":               True,
            "accounting":          True,
            "accounting_advanced": True,
            "reconciliation":      True,
            "ai_insights":         True,
            "staff_management":    True,
            "multi_branch":        True,
            "ussd":                True,   # all plans: bring your own USSD code (2026-11-03)
            "payroll":             True,   # shipped 2026-11-29; Starter gets it per client (Features override)
            "api_access":          True,   # trials included (2026-11-30)
            "group_lending":       True,
            "custom_branding":     True,
            "mobile_app":          True,
            "member_portal":       True,
            "automations":         True,
            "integrations":        True,
            "bank_integrations":   True,   # all plans (decided 2026-11-03)
            "reports_basic":       True,
            "reports_advanced":    True,
            "loan_officer_app":    True,
            "collection_sheets":   True,
            "multicurrency":       True,
            "sasra_compliance":    False,
            "crb_reporting":       True,   # Pro: CRB checks on the lender's own bureau subscription
            "cbk_reporting":       True,
            "officer_assignment":  True,
            "third_party_reports": False,
            "dedicated_support":   True,
        },
        "addons": [],
        "labels": {
            "member":            "Client",
            "members":           "Clients",
            "organization_type": "Microfinance",
        },
    },
}

# ── SubscriptionPlan name → preset slug ───────────────────────────────────────
# Plan rows are named for display ("Starter", "Professional"…) and were
# renamed over time (see seed_plans RENAMED_PLANS), while presets keep their
# original slugs — "Starter" is the "microfinance" preset. Never derive the
# slug from the name by lower-casing it.
PLAN_NAME_TO_SLUG = {
    "starter":           "microfinance",
    "microfinance":      "microfinance",
    "professional":      "professional",
    "microfinance plus": "professional",
    "enterprise":        "enterprise",
}


def slug_for_plan_name(name: str):
    """Preset slug for a SubscriptionPlan name, or None (e.g. the Trial plan)."""
    return PLAN_NAME_TO_SLUG.get((name or "").strip().lower())


# Preset slug → the plan name customers see.
PLAN_DISPLAY_NAMES = {
    "microfinance": "Starter",
    "professional": "Professional",
    "enterprise":   "Enterprise",
}


def display_name_for_slug(slug: str, default: str = "Trial") -> str:
    return PLAN_DISPLAY_NAMES.get((slug or "").strip().lower(), default)


# Self-service trials run on Professional so prospects see the whole product
# (collection sheets, branch reports, double-entry books) before choosing
# what to pay for — they pick Starter or Professional when they pay.
TRIAL_PLAN_SLUG = "professional"

# Kept off while a workspace is on trial, whatever its plan; they switch on
# when the trial is paid for (Client.clear_lifecycle_deadlines re-applies the
# plan). An admin-panel override can still switch one on for a trial.
TRIAL_EXCLUDED_FEATURES = ("group_lending",)  # api_access allowed on trials since 2026-11-30


# ── Wizard answer → plan mapping ──────────────────────────────────────────────
# Q1: org_type      — "microfinance" | "lender" | "mfi"
# Q2: lends_money   — "loans_main" | "no"
# Q3: repayment     — "monthly" | "weekly" | "bullet" | "no_lending"
# Q4: multi_branch  — "yes" | "no"
# Q5: org_size      — "under_200" | "200_1000" | "over_1000" (optional — defaults to "under_200")

def recommend_plan(org_type: str, lends_money: str, members_save: str,
                   repayment: str, multi_branch: str, org_size: str = "under_200") -> str:
    """
    Maps wizard answers to a plan slug. Returns one of:
    'microfinance' (displayed as "Starter") | 'professional' (displayed as "Professional") | 'enterprise'

    members_save is accepted for call-site/signature compatibility with the
    existing wizard endpoint but is no longer used — it was a chama-only
    question ("do members save/contribute with you?") that no longer applies
    now that Lendpoint is purely a microfinance lending platform.
    """
    org_type = org_type.lower()
    multi_branch = multi_branch.lower()
    lends_money = lends_money.lower()
    org_size = (org_size or "under_200").lower()

    # Large, multi-branch lenders need CRB integration and dedicated
    # support at scale → Enterprise, regardless of size question wording.
    if org_size == "over_1000" and multi_branch == "yes":
        return "enterprise"

    if multi_branch == "yes":
        return "enterprise" if org_size == "over_1000" else "professional"

    return "microfinance"


def get_preset(plan_slug: str) -> dict:
    """Returns a copy of the preset for the given plan slug. Never mutates the source."""
    preset = PLAN_PRESETS.get(plan_slug.lower())
    if not preset:
        return {"features": {}, "labels": {}, "addons": []}
    return {
        "features": dict(preset["features"]),
        "labels":   dict(preset["labels"]),
        "addons":   list(preset.get("addons", [])),
    }
