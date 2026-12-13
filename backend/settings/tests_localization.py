"""A workspace's country decides its currency, phone code, locale, timezone and language."""
from django.test import SimpleTestCase

from members.utils.normalize_phone import normalize_phone
from settings.models.localization_settings import (
    COUNTRIES, LocalizationSettings, country_for_currency, country_for_phone,
)


class CountryTableTests(SimpleTestCase):
    def test_africa_and_europe_listed_with_unique_dial_codes(self):
        self.assertEqual(len(COUNTRIES), 54 + 8)  # every African country + 8 European markets
        codes = [m["phone_code"] for m in COUNTRIES.values()]
        self.assertEqual(len(codes), len(set(codes)))

    def test_shared_currencies_resolve_to_one_country(self):
        self.assertEqual(country_for_currency("XAF"), "CM")
        self.assertEqual(country_for_currency("UGX"), "UG")
        self.assertEqual(country_for_currency("EUR"), "DE")
        self.assertEqual(country_for_currency("GBP"), "GB")
        self.assertIsNone(country_for_currency("JPY"))


class CountryForPhoneTests(SimpleTestCase):
    def test_dial_code_picks_country(self):
        for phone, iso in (("+256712345678", "UG"), ("255712345678", "TZ"), ("+25779123456", "BI"),
                           ("+27821234567", "ZA"), ("+26771234567", "BW"), ("+221771234567", "SN"),
                           ("+201012345678", "EG"), ("+263771234567", "ZW"),
                           ("+447911123456", "GB"), ("+4915112345678", "DE"), ("+353851234567", "IE")):
            self.assertEqual(country_for_phone(phone), iso, phone)

    def test_local_blank_or_unsupported_is_kenya(self):
        for phone in ("0712345678", "", None, "+12025550123"):
            self.assertEqual(country_for_phone(phone), "KE", phone)


class SyncFromCountryTests(SimpleTestCase):
    def test_currency_phone_and_locale_follow_country(self):
        loc = LocalizationSettings(country_code="SN", currency_code="KES", phone_country_code="+254", locale="en-KE")
        loc.sync_from_country(keep={"timezone"})
        self.assertEqual((loc.currency_code, loc.phone_country_code, loc.locale), ("XOF", "+221", "en-SN"))
        self.assertEqual(loc.currency_symbol, "CFA")

    def test_sent_timezone_is_kept(self):
        loc = LocalizationSettings(country_code="UG", timezone="Africa/Nairobi")
        loc.sync_from_country(keep={"timezone"})
        self.assertEqual(loc.timezone, "Africa/Nairobi")
        loc.sync_from_country()
        self.assertEqual(loc.timezone, "Africa/Kampala")

    def test_row_without_country_reads_country_from_currency(self):
        loc = LocalizationSettings(country_code="", currency_code="TZS")
        self.assertEqual(loc.market["name"], "Tanzania")
        self.assertEqual(loc.currency_symbol, "TSh")


class PhoneLengthTests(SimpleTestCase):
    def test_other_countries_lengths(self):
        self.assertEqual(normalize_phone("+221771234567"), "+221771234567")   # Senegal, 9
        self.assertEqual(normalize_phone("+2250712345678"), "+2250712345678")  # Côte d'Ivoire, 10
        self.assertEqual(normalize_phone("7123456", dial_code="+220"), "+2207123456")  # Gambia, 7


class EuropeanSignupTests(SimpleTestCase):
    def test_local_number_with_picked_country_gives_its_market(self):
        for dial, local, iso, currency in (("+44", "07911123456", "GB", "GBP"), ("+49", "015112345678", "DE", "EUR"),
                                           ("+33", "0612345678", "FR", "EUR")):
            e164 = normalize_phone(local, dial_code=dial)
            self.assertEqual(country_for_phone(e164), iso, e164)
            loc = LocalizationSettings(country_code=iso)
            loc.sync_from_country()
            self.assertEqual(loc.currency_code, currency)
