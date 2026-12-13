from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework import status
from subscriptions.presets import recommend_plan, get_preset
from subscriptions.models.subscription_plans import SubscriptionPlan

PLAN_PRICES = {
    "microfinance":  {"monthly": 5000,  "annual": 50000,  "label": "Starter",      "is_custom_pricing": False},
    "professional":  {"monthly": 8000,  "annual": 80000,  "label": "Professional", "is_custom_pricing": False},
    # monthly/annual are kept for internal billing reference only — enterprise
    # is sold on custom pricing, never surfaced as a fixed self-serve number.
    "enterprise":    {"monthly": 20000, "annual": 200000, "label": "Enterprise",   "is_custom_pricing": True},
}

# Keep in step with templates/includes/pricing-plans.html,
# subscriptions/presets.py and frontend/landing/src/data/pricingPlans.js.
PLAN_HIGHLIGHTS = {
    "microfinance": [
        "Full loan management",
        "Accounting & expenses",
        "Collections & reconciliation",
        "M-Pesa, bank, SMS & USSD integrations",
        "Standard support",
    ],
    "professional": [
        "Everything in Starter",
        "Unlimited branches",
        "Double-entry accounting & advanced reports",
        "CBK reports & provisioning",
        "CRB checks (Metropol, TransUnion, Creditinfo)",
        "Partner API & group lending",
        "Priority support",
    ],
    "enterprise": [
        "Everything in Professional",
        "Dedicated account manager",
        "24/7 priority support",
        "Custom onboarding & data migration",
    ],
}


class WizardRecommendView(APIView):
    """
    POST /api/v1/onboarding/wizard/

    Accepts wizard answers, returns the recommended plan with
    pricing and feature highlights. No auth required. No DB write.

    Body:
        org_type      — "microfinance" | "lender" | "mfi"
        lends_money   — "loans_main" | "no"
        repayment     — "monthly" | "weekly" | "bullet" | "no_lending"
        multi_branch  — "yes" | "no"
        org_size      — "under_200" | "200_1000" | "over_1000" (optional)
    """

    permission_classes = [AllowAny]
    throttle_scope = "wizard"

    def post(self, request):
        data = request.data

        required = ["org_type", "lends_money", "repayment", "multi_branch"]
        missing = [f for f in required if not data.get(f)]
        if missing:
            return Response(
                {"error": f"Missing fields: {', '.join(missing)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        plan_slug = recommend_plan(
            org_type=data["org_type"],
            lends_money=data["lends_money"],
            members_save=data.get("members_save", ""),
            repayment=data["repayment"],
            multi_branch=data["multi_branch"],
            org_size=data.get("org_size", "under_200"),
        )

        # Fetch plan id so signup can reference it. Plans are looked up by
        # display name, which can differ from the internal slug (e.g.
        # slug "microfinance" displays as "Starter").
        plan_name = PLAN_PRICES.get(plan_slug, {}).get("label", plan_slug)
        plan_obj = SubscriptionPlan.objects.filter(
            name__iexact=plan_name, is_active=True
        ).first()

        prices = PLAN_PRICES.get(plan_slug, {})
        preset = get_preset(plan_slug)

        return Response({
            "plan_slug":         plan_slug,
            "plan_id":           plan_obj.id if plan_obj else None,
            "plan_name":         PLAN_PRICES[plan_slug]["label"],
            "monthly_price":     prices.get("monthly"),
            "annual_price":      prices.get("annual"),
            "is_custom_pricing": prices.get("is_custom_pricing", False),
            "highlights":        PLAN_HIGHLIGHTS.get(plan_slug, []),
            "labels":            preset.get("labels", {}),
            "trial_days":        7,
        })
