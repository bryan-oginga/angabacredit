# loans/tests/test_payment_accounts.py
"""
Payment account numbers set per organisation (Settings → Payments): built-in
formats can be switched off, custom templates ({id}#REPO, LN-{id}, {loan}-{id})
match, and reminders tell clients the chosen format.
"""
from loans.services.payment_accounts import account_number_for, match_template, validate_template
from loans.services.repayment_allocation import open_loan_for_payment
from loans.tests.test_reconciliation import _ReconFixture
from settings.models.governance_settings import GovernanceSettings


class TemplateTests(_ReconFixture):

    def test_match_ignores_case_and_spaces(self):
        self.assertEqual(match_template("{id}#REPO", "22835019 #repo"), {"id": "22835019"})
        self.assertEqual(match_template("LN-{id}", "ln-22835019"), {"id": "22835019"})
        self.assertEqual(match_template("{loan}-{id}", "LN26006-22835019"), {"loan": "LN26006", "id": "22835019"})
        self.assertIsNone(match_template("{id}#REPO", "22835019"))
        self.assertIsNone(match_template("LN-{id}", "LN22835019"))

    def test_invalid_templates(self):
        for bad in ("REPO", "{name}#X", "{id}{phone}", "{id}-{id}", "{id}}", ""):
            with self.assertRaises(ValueError, msg=bad):
                validate_template(bad)
        self.assertEqual(validate_template(" {id} # REPO "), "{id}#REPO")


class OrgFormatsTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        self.member.id_number = "30111222"
        self.member.save(update_fields=["id_number"])
        self.loan = self._disbursed_loan("10000")
        self.gov, _ = GovernanceSettings.objects.get_or_create(id=1)

    def _set(self, **fields):
        GovernanceSettings.objects.filter(pk=self.gov.pk).update(**fields)

    def test_defaults_keep_every_builtin(self):
        self.assertEqual(open_loan_for_payment("30111222"), (self.loan, "id_number"))
        self.assertEqual(open_loan_for_payment(self.loan.application_ref), (self.loan, "loan_ref"))

    def test_switched_off_builtin_no_longer_matches(self):
        self._set(payment_account_formats=["loan_ref", "phone"])
        self.assertEqual(open_loan_for_payment("30111222"), (None, None))
        self._set(payment_account_formats=["id_number"])
        self.assertEqual(open_loan_for_payment(self.loan.application_ref), (None, None))

    def test_custom_id_format(self):
        self.assertEqual(open_loan_for_payment("30111222#REPO"), (None, None))
        self._set(payment_account_custom=["{id}#REPO", "LN-{id}"])
        self.assertEqual(open_loan_for_payment("30111222#repo"), (self.loan, "custom:{id}#REPO"))
        self.assertEqual(open_loan_for_payment("LN-30111222"), (self.loan, "custom:LN-{id}"))

    def test_custom_with_loan_and_id_must_be_the_same_client(self):
        self._set(payment_account_custom=["{loan}-{id}"])
        ref = self.loan.application_ref
        self.assertEqual(open_loan_for_payment(f"{ref}-30111222"), (self.loan, "custom:{loan}-{id}"))
        self.other.id_number = "40999888"
        self.other.save(update_fields=["id_number"])
        loan, how = open_loan_for_payment(f"{ref}-40999888")
        self.assertIsNone(loan)
        self.assertEqual(how, "custom:{loan}-{id}")

    def test_account_number_told_to_clients(self):
        self.assertEqual(account_number_for(self.member, self.loan), "30111222")
        self._set(payment_account_display="loan_ref")
        self.assertEqual(account_number_for(self.member, self.loan), self.loan.application_ref)
        self.assertEqual(account_number_for(self.member), "30111222")          # no loan: falls back to ID
        self._set(payment_account_display="{id}#REPO", payment_account_custom=["{id}#REPO"])
        self.assertEqual(account_number_for(self.member), "30111222#REPO")
        self._set(payment_account_display="phone")
        self.assertEqual(account_number_for(self.member), "0700000091")

    def test_display_must_be_switched_on(self):
        from settings.api.serializers.organization_serializer import GovernanceSettingsSerializer
        s = GovernanceSettingsSerializer(self.gov, data={"payment_account_display": "{id}#REPO"}, partial=True)
        self.assertFalse(s.is_valid())
        self.assertIn("payment_account_display", s.errors)
        s = GovernanceSettingsSerializer(self.gov, data={"payment_account_custom": ["REPO"]}, partial=True)
        self.assertFalse(s.is_valid())
        s = GovernanceSettingsSerializer(self.gov, data={
            "payment_account_custom": ["{id} #REPO"], "payment_account_display": "{id}#REPO"}, partial=True)
        self.assertTrue(s.is_valid(), s.errors)
