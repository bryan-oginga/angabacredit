"""Client contact phones are normalized at onboarding, so a short number
(071403308 — one digit missing) can't become an admin's login phone."""
from django.test import SimpleTestCase

from clients.utils import client_phone_variants, normalize_client_phone


class NormalizeClientPhoneTests(SimpleTestCase):
    def test_local_kenyan_formats(self):
        for raw in ("0714033048", "714033048", "+254714033048", "254714033048", "0714 033 048", "0714-033-048"):
            self.assertEqual(normalize_client_phone(raw), "+254714033048", raw)

    def test_safaricom_airtel_01x_ranges(self):
        for raw, expected in (
            ("0110123456", "+254110123456"),
            ("110123456", "+254110123456"),
            ("+254110123456", "+254110123456"),
            ("0114 033 048", "+254114033048"),
            ("0140123456", "+254140123456"),
        ):
            self.assertEqual(normalize_client_phone(raw), expected, raw)
        with self.assertRaises(ValueError):
            normalize_client_phone("011012345")  # one digit short

    def test_other_markets_keep_their_code(self):
        self.assertEqual(normalize_client_phone("+256762152123"), "+256762152123")
        self.assertEqual(normalize_client_phone("+264812294419"), "+264812294419")

    def test_short_long_and_garbage_rejected(self):
        for raw in ("071403308", "07140330488", "12345", "", "abc", "+2547140330"):
            with self.assertRaises(ValueError, msg=raw):
                normalize_client_phone(raw)

    def test_variants_cover_old_stored_forms(self):
        self.assertEqual(
            set(client_phone_variants("+254714033048")),
            {"+254714033048", "254714033048", "0714033048"},
        )


class SignupCountryPhoneTests(SimpleTestCase):
    """The signup form's country picker decides how a local 07… number reads."""

    def test_local_number_read_in_chosen_country(self):
        self.assertEqual(normalize_client_phone("0712345678", dial_code="+256"), "+256712345678")
        self.assertEqual(normalize_client_phone("79123456", dial_code="+257"), "+25779123456")

    def test_full_international_number_wins_over_country(self):
        self.assertEqual(normalize_client_phone("+255712345678", dial_code="+256"), "+255712345678")
