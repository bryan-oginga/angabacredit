"""
apply_plan_feature_preset(client)

Reads client.plan_slug, fetches the matching preset from presets.py,
and writes (or updates) the TenantFeatures singleton inside the
tenant's schema.

Called from the provisioning task after the trial subscription is
created, so the workspace has correct feature flags from day one.
"""

import logging
from django_tenants.utils import schema_context
from subscriptions.presets import get_preset

logger = logging.getLogger(__name__)


# Features the admin panel can switch per client (Clients → a client → Features).
SWITCHABLE_FEATURES = {
    "accounting_advanced": "Full accounting (books, balance sheet, trial balance, cash flow)",
    "reports_advanced":    "Advanced reports (daily, monthly, product & officer performance)",
    "collection_sheets":   "Collection sheets",
    "reconciliation":      "Payment reconciliation",
    "multi_branch":        "Multiple branches",
    "ai_insights":         "AI insights (statement analysis)",
    "ussd":                "USSD",
    "api_access":          "API access",
    "group_lending":       "Group lending (groups, joint guarantee, security savings)",
    "crb_reporting":       "CRB checks (Metropol, TransUnion, Creditinfo)",
    "cbk_reporting":       "CBK reports (classification, loan register, return summary)",
    "payroll":             "Payroll (payslips, P9, PAYE/NSSF/SHIF/levy returns, staff loan check-off)",
}


def active_overrides(client, today=None):
    """{feature: bool} for the client's overrides that haven't passed their "until" date."""
    from datetime import date
    today = today or date.today()
    out = {}
    for key, o in (client.feature_overrides or {}).items():
        until = o.get("until")
        if until and date.fromisoformat(until) < today:
            continue
        out[key] = bool(o.get("enabled"))
    return out


def apply_plan_feature_preset(client):
    """
    Writes TenantFeatures for the given client based on client.plan_slug,
    with the client's own feature overrides on top.
    Falls back to an empty preset (fail-open) if no plan_slug is set.
    """
    from settings.models.tenant_features import TenantFeatures

    plan_slug = (client.plan_slug or "").lower().strip()
    preset = get_preset(plan_slug)

    if not plan_slug:
        logger.warning(
            f"[Preset] Client {client.account_number} has no plan_slug — "
            "TenantFeatures will be empty (fail-open)"
        )

    features = dict(preset["features"])
    if client.trial_ends_at is not None:
        from subscriptions.presets import TRIAL_EXCLUDED_FEATURES
        features.update({key: False for key in TRIAL_EXCLUDED_FEATURES if key in features})
    features.update(active_overrides(client))

    with schema_context(client.schema_name):
        tf, created = TenantFeatures.objects.get_or_create(pk=1)
        tf.features = features
        tf.labels = preset["labels"]
        tf.save(update_fields=["features", "labels", "updated_at"])

        preset = {**preset, "features": features}
        action = "Created" if created else "Updated"
        logger.info(
            f"[Preset] {action} TenantFeatures for {client.account_number} "
            f"(plan_slug={plan_slug or 'none'})"
        )

    return preset


def apply_plan_change(client, plan_slug) -> list:
    """
    Move an existing tenant onto a plan (super-admin plan change): set
    plan_slug, apply that plan's features, and set up what the plan needs so
    it works on first login. Returns human-readable notes on what was done.

      - multi_branch plans get their Main Branch.
      - plans with full accounting get double-entry books switched on — but
        only automatically for a tenant with no money history yet (e.g. a
        prospect who just signed up). A tenant with history is left for
        `manage.py enable_accounting --schema <name>`, which replays it first.
    """
    notes = []
    client.plan_slug = plan_slug
    client.save(update_fields=["plan_slug"])
    preset = apply_plan_feature_preset(client)
    features = preset.get("features", {})
    from subscriptions.presets import display_name_for_slug
    notes.append(f"features set to the {display_name_for_slug(plan_slug, plan_slug)} plan")

    return notes + prepare_for_features(client, features)


def prepare_for_features(client, features, replay_books=False) -> list:
    """
    Set up what switched-on features need so they work on first use:
    a Main Branch for multi_branch, double-entry books for accounting_advanced.
    Books switch on directly for a tenant with no money history; with history
    they need its replay (finance enable_accounting) — run here only when
    replay_books, otherwise left as a note.
    """
    from finance.services.accounting_service import enable_for_new_tenant, is_enabled

    notes = []
    with schema_context(client.schema_name):
        if features.get("multi_branch"):
            from branch.utils import get_or_create_main_branch
            get_or_create_main_branch()
            notes.append("Main Branch ready")
        if features.get("accounting_advanced"):
            if is_enabled():
                notes.append("double-entry books already on")
            elif enable_for_new_tenant():
                notes.append("double-entry books switched on")
            elif not replay_books:
                notes.append(
                    "double-entry books NOT switched on — this tenant has transaction history; "
                    f"run: manage.py enable_accounting --schema {client.schema_name} --dry-run"
                )
    if features.get("accounting_advanced") and replay_books and not _books_on(client):
        import io
        from django.core.management import call_command
        out = io.StringIO()
        try:
            call_command("enable_accounting", schema=client.schema_name, stdout=out)
            notes.append("double-entry books switched on and rebuilt from the loan history")
        except Exception as exc:
            logger.exception("[Preset] Replaying books for %s failed", client.schema_name)
            notes.append(f"double-entry books NOT switched on: {exc}")
    return notes


def _books_on(client):
    from finance.services.accounting_service import is_enabled
    with schema_context(client.schema_name):
        return is_enabled()
