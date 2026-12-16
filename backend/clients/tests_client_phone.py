"""Client contact phones are normalized at onboarding, so a short number
(071403308 — one digit missing) can't become an admin's login phone."""
from django.test import SimpleTestCase

from clients.utils import client_phone_variants, normalize_client_phone


class NormalizeClientPhoneTests(SimpleTestCase):
    def test_local_ugandan_formats(self):
        for raw in ("0772123456", "772123456", "+256772123456", "256772123456", "0772 123 456", "0772-123-456"):
            self.assertEqual(normalize_client_phone(raw), "+256772123456", raw)

    def test_other_markets_keep_their_code(self):
        self.assertEqual(normalize_client_phone("+254714033048"), "+254714033048")
        self.assertEqual(normalize_client_phone("+264812294419"), "+264812294419")

    def test_short_long_and_garbage_rejected(self):
        for raw in ("077212345", "07721234567", "12345", "", "abc", "+2567721234"):
            with self.assertRaises(ValueError, msg=raw):
                normalize_client_phone(raw)

    def test_variants_cover_old_stored_forms(self):
        self.assertEqual(
            set(client_phone_variants("+256772123456")),
            {"+256772123456", "256772123456", "0772123456"},
        )


class SignupCountryPhoneTests(SimpleTestCase):
    """The signup form's country picker decides how a local 07… number reads."""

    def test_local_number_read_in_chosen_country(self):
        self.assertEqual(normalize_client_phone("0712345678", dial_code="+256"), "+256712345678")
        self.assertEqual(normalize_client_phone("79123456", dial_code="+257"), "+25779123456")

    def test_full_international_number_wins_over_country(self):
        self.assertEqual(normalize_client_phone("+255712345678", dial_code="+256"), "+255712345678")
