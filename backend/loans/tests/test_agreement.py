from django.test import SimpleTestCase

from loans.services.agreement import DEFAULT_TERMS, PLACEHOLDERS, _fill


class AgreementFillTests(SimpleTestCase):
    def test_known_placeholders_are_filled(self):
        self.assertEqual(_fill("{borrower_name} owes {principal}", {"borrower_name": "Jane", "principal": "KES 10.00"}),
                         "Jane owes KES 10.00")

    def test_unknown_placeholders_stay_visible(self):
        self.assertEqual(_fill("Pay {amout} now", {"amount": "1"}), "Pay {amout} now")

    def test_default_terms_use_only_documented_placeholders(self):
        import re
        used = set(re.findall(r"\{(\w+)\}", DEFAULT_TERMS))
        self.assertTrue(used)
        self.assertLessEqual(used, set(PLACEHOLDERS))
