# subscriptions/tests_plan_change.py
"""
Super-admin plan change (clients ClientSubscriptionView → apply_plan_change):
the plan's features must actually apply, and an upgraded tenant must work on
first login — Main Branch present, double-entry books on when safe.
"""
from decimal import Decimal

from django.db import connection
from django.test import SimpleTestCase

from insights.tests import _MigratedTenantTestCase
from subscriptions.presets import slug_for_plan_name


class PlanNameToSlugTests(SimpleTestCase):

    def test_display_names_map_to_preset_slugs(self):
        self.assertEqual(slug_for_plan_name("Starter"), "microfinance")      # NOT "starter"
        self.assertEqual(slug_for_plan_name(" Professional "), "professional")
        self.assertEqual(slug_for_plan_name("Microfinance Plus"), "professional")
        self.assertEqual(slug_for_plan_name("Enterprise"), "enterprise")
        self.assertIsNone(slug_for_plan_name("Trial"))


class ApplyPlanChangeTests(_MigratedTenantTestCase):

    def _features(self):
        from settings.models.tenant_features import TenantFeatures
        return TenantFeatures.objects.get(pk=1).features

    def _upgrade(self, slug):
        from django_tenants.utils import schema_context
        from subscriptions.preset_service import apply_plan_change
        with schema_context("public"):
            notes = apply_plan_change(self.tenant, slug)
        connection.set_tenant(self.tenant)
        return notes

    def test_new_signup_upgraded_to_professional_is_ready_on_first_login(self):
        from branch.utils import MAIN_BRANCH_CODE
        from branch.models import Branch
        from finance.services.accounting_service import is_enabled

        notes = self._upgrade("professional")
        features = self._features()
        self.assertTrue(features["multi_branch"])
        self.assertTrue(features["reports_advanced"])
        self.assertTrue(features["collection_sheets"])
        self.assertTrue(Branch.objects.filter(code=MAIN_BRANCH_CODE).exists())
        self.assertTrue(is_enabled())
        self.assertIn("double-entry books switched on", notes)

        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.plan_slug, "professional")

    def test_tenant_with_history_keeps_books_off_with_instructions(self):
        from finance.models.general_ledger import GeneralLedger
        from finance.services.accounting_service import is_enabled
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="H", last_name="H", phone_number="+254700000060"),
            credit_score=90, loan_limit=Decimal("1000"),
        )
        GeneralLedger.objects.create(member=member, entry_type="CREDIT", transaction_type="REPAYMENT",
                                     amount=Decimal("100"), balance_before=0, balance_after=100, description="x")
        notes = self._upgrade("professional")
        self.assertFalse(is_enabled())
        self.assertTrue(any("enable_accounting" in n for n in notes), notes)

    def test_downgrade_to_starter_applies_starter_features(self):
        self._upgrade("professional")
        self._upgrade(slug_for_plan_name("Starter"))
        features = self._features()
        self.assertFalse(features["multi_branch"])
        self.assertFalse(features["reports_advanced"])
        self.assertFalse(features["accounting_advanced"])
        # Starter includes collection sheets and reconciliation.
        self.assertTrue(features["collection_sheets"])
        self.assertTrue(features["reconciliation"])
        self.assertFalse(features["api_access"])

    def test_api_access_and_payroll_on_during_professional_trial(self):
        from datetime import timedelta
        from django.utils import timezone
        from django_tenants.utils import schema_context

        with schema_context("public"):
            self.tenant.trial_ends_at = timezone.now() + timedelta(days=7)
            self.tenant.save(update_fields=["trial_ends_at"])
        self._upgrade("professional")
        self.assertTrue(self._features()["api_access"])
        self.assertTrue(self._features()["payroll"])
        self.assertFalse(self._features()["group_lending"])  # still kept off on trials

        with schema_context("public"):
            self.tenant.clear_lifecycle_deadlines()
        connection.set_tenant(self.tenant)
        self.assertTrue(self._features()["api_access"])
        self.assertTrue(self._features()["group_lending"])


class TrialDefaultsTests(SimpleTestCase):

    def test_trials_run_on_professional(self):
        from subscriptions.presets import TRIAL_PLAN_SLUG, display_name_for_slug
        self.assertEqual(TRIAL_PLAN_SLUG, "professional")
        self.assertEqual(display_name_for_slug("microfinance"), "Starter")   # never "Microfinance"
        self.assertEqual(display_name_for_slug(""), "Trial")


class FeatureOverrideTests(SimpleTestCase):
    """Per-client overrides (admin panel) sit on top of the plan until their end date."""

    def _client(self, overrides):
        from types import SimpleNamespace
        return SimpleNamespace(feature_overrides=overrides)

    def test_active_until_end_date_then_dropped(self):
        from datetime import date
        from subscriptions.preset_service import active_overrides
        c = self._client({
            "accounting_advanced": {"enabled": True, "until": "2027-01-31"},
            "ussd": {"enabled": False, "until": None},
        })
        self.assertEqual(active_overrides(c, today=date(2027, 1, 31)),
                         {"accounting_advanced": True, "ussd": False})
        self.assertEqual(active_overrides(c, today=date(2027, 2, 1)), {"ussd": False})
