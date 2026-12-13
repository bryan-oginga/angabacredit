"""
python manage.py seed_plans

Idempotently creates the SubscriptionPlan rows (Trial, Starter,
Professional, Enterprise), the Feature rows (with feature_key slugs),
and the PlanFeature mappings. Also applies plan renames (RENAMED_PLANS) and
retires plans no longer offered (RETIRED_PLAN_NAMES) without deleting them.

Safe to run multiple times — uses get_or_create throughout. Existing
rows are updated to match the preset if they differ.
"""

from django.core.management.base import BaseCommand
from subscriptions.models.subscription_plans import SubscriptionPlan
from subscriptions.models.plan_features import Feature, PlanFeature
from subscriptions.presets import PLAN_PRESETS
import logging

logger = logging.getLogger(__name__)


PLANS = [
    {
        "name":          "Trial",
        "description":   "7-day free trial",
        "monthly_price": 0,
        "yearly_price":  0,
        "billing_cycle": "monthly",
        "is_trial":      True,
        "duration_days": 7,
        "is_active":     True,
        "slug":          None,   # trial has no preset
    },
    {
        "name":          "Starter",
        "description":   "For individual lenders and small MFIs.",
        "monthly_price": 5000,
        "yearly_price":  50000,
        "billing_cycle": "monthly",
        "is_trial":      False,
        "is_active":     True,
        "slug":          "microfinance",
    },
    {
        "name":          "Professional",
        "description":   "For multi-branch and growing MFIs.",
        "monthly_price": 8000,
        "yearly_price":  80000,
        "billing_cycle": "monthly",
        "is_trial":      False,
        "is_active":     True,
        "slug":          "professional",
    },
    {
        "name":          "Enterprise",
        "description":   "Everything in Professional, plus custom features, dedicated hosting and support, and CRB integration.",
        # monthly_price/yearly_price are kept for internal billing reference
        # only — Enterprise is sold on custom pricing, never surfaced as a
        # fixed self-serve number (see onboarding/api/views/wizard_view.py
        # and frontend/landing/src/data/pricingPlans.js's isCustomPricing).
        "monthly_price": 20000,
        "yearly_price":  200000,
        "billing_cycle": "monthly",
        "is_trial":      False,
        "is_active":     True,
        "slug":          "enterprise",
    },
]

# Plans renamed in place — old name -> new name. Applied before seeding so the
# existing SubscriptionPlan row is updated rather than duplicated (get_or_create
# below looks up by name).
RENAMED_PLANS = {
    "Microfinance Plus": "Professional",
    "Microfinance":      "Starter",
}

# Plans no longer offered. Deactivated (not deleted) so existing client
# subscriptions referencing them keep working.
RETIRED_PLAN_NAMES = ["Chama"]

# All feature keys with human-readable names
FEATURES = {
    "loans":               "Full Loans Module",
    "accounting":          "Accounting & General Ledger",
    "accounting_advanced": "Advanced Accounting & Ledger",
    "reconciliation":      "Payment Reconciliation",
    "ai_insights":         "AI Insights",
    "staff_management":    "Staff Management",
    "multi_branch":        "Multi-Branch",
    "ussd":                "USSD (your own code)",
    "payroll":             "Payroll",
    "api_access":          "API Access",
    "group_lending":       "Group Lending",
    "custom_branding":     "Custom Branding",
    "mobile_app":          "Mobile App Access",
    "member_portal":       "Client Self-Service Portal",
    "automations":         "Automations",
    "integrations":        "Integrations (M-Pesa, SMS)",
    "bank_integrations":   "Bank Integrations (Equity, KCB, …)",
    "reports_basic":       "Basic Reports",
    "reports_advanced":    "Advanced Reports",
    "loan_officer_app":    "Loan Officer App",
    "collection_sheets":   "Collection Sheets",
    "multicurrency":       "Multi-Currency / Multi-Country Support",
    "sasra_compliance":    "SASRA Compliance Reporting",
    "crb_reporting":       "CRB Checks (Metropol, TransUnion, Creditinfo)",
    "cbk_reporting":       "CBK Reports (classification, provisioning, returns)",
    "officer_assignment":  "Loan Officer Assignment & Officer Reports",
    "third_party_reports": "Third-Party & Custom Report Exports",
    "dedicated_support":   "Dedicated Account Manager & Priority Support",
}


class Command(BaseCommand):
    help = "Seed subscription plans and feature definitions"

    def handle(self, *args, **options):
        for old_name, new_name in RENAMED_PLANS.items():
            renamed = SubscriptionPlan.objects.filter(name=old_name).update(name=new_name)
            if renamed:
                self.stdout.write(f"  Renamed: {old_name} -> {new_name}")

        retired = SubscriptionPlan.objects.filter(name__in=RETIRED_PLAN_NAMES, is_active=True).update(is_active=False)
        if retired:
            self.stdout.write(f"  Retired (deactivated): {', '.join(RETIRED_PLAN_NAMES)}")

        self.stdout.write("Seeding features...")
        feature_objs = {}
        for key, name in FEATURES.items():
            obj, created = Feature.objects.get_or_create(
                feature_key=key,
                defaults={"name": name},
            )
            if not created and obj.name != name:
                obj.name = name
                obj.save(update_fields=["name"])
            feature_objs[key] = obj
            self.stdout.write(f"  {'Created' if created else 'OK'}: {key}")

        self.stdout.write("\nSeeding plans...")
        for plan_def in PLANS:
            slug = plan_def.pop("slug")
            plan, created = SubscriptionPlan.objects.get_or_create(
                name=plan_def["name"],
                defaults=plan_def,
            )
            if not created:
                for field, val in plan_def.items():
                    setattr(plan, field, val)
                plan.save()
            self.stdout.write(f"  {'Created' if created else 'Updated'}: {plan.name}")

            if slug is None:
                continue

            preset = PLAN_PRESETS.get(slug, {}).get("features", {})
            for key, is_included in preset.items():
                feature = feature_objs.get(key)
                if not feature:
                    continue
                pf, pf_created = PlanFeature.objects.get_or_create(
                    plan=plan,
                    feature=feature,
                    defaults={"is_included": is_included},
                )
                if not pf_created and pf.is_included != is_included:
                    pf.is_included = is_included
                    pf.save(update_fields=["is_included"])

        self.stdout.write(self.style.SUCCESS("\nDone. Run this command after every deployment to keep plans in sync."))
