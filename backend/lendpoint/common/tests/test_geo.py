"""Map pins: what staff paste → latitude/longitude (lendpoint.common.geo)."""
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from lendpoint.common.geo import coords_in_text, parse_map_link, valid

D = Decimal


class GeoParseTests(SimpleTestCase):

    def test_formats_google_maps_produces(self):
        cases = {
            "-1.292066, 36.821946": (D("-1.292066"), D("36.821946")),
            "https://www.google.com/maps/place/Kenyatta+Ave/@-1.2841,36.8155,17z/data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d-1.2843!4d36.8233":
                (D("-1.284300"), D("36.823300")),        # the pin, not the map centre
            "https://www.google.com/maps/@-0.0917,34.7680,15z": (D("-0.091700"), D("34.768000")),
            "https://maps.google.com/?q=-4.0435,39.6682": (D("-4.043500"), D("39.668200")),
            "https://www.google.com/maps/search/?api=1&query=-0.3031%2C36.0800": (D("-0.303100"), D("36.080000")),
            "https://www.google.com/maps/place/-1.2921,+36.8219": (D("-1.292100"), D("36.821900")),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(coords_in_text(text), expected)

    def test_rejects_out_of_range_and_zero(self):
        self.assertFalse(valid(91, 10))
        self.assertFalse(valid(0, 0))
        self.assertIsNone(coords_in_text("hello"))
        with self.assertRaises(ValueError):
            parse_map_link("https://example.com/somewhere")

    def test_short_link_followed_to_google_only(self):
        redirect = mock.Mock(status_code=302, headers={"Location": "https://www.google.com/maps/place/@-1.30,36.80,17z"},
                             ok=False, text="")
        with mock.patch("lendpoint.common.geo.requests.get", return_value=redirect) as get:
            self.assertEqual(parse_map_link("https://maps.app.goo.gl/AbCdEf123"), (D("-1.300000"), D("36.800000")))
        get.assert_called_once()

        evil = mock.Mock(status_code=302, headers={"Location": "http://169.254.169.254/latest"}, ok=False, text="")
        with mock.patch("lendpoint.common.geo.requests.get", return_value=evil) as get:
            with self.assertRaises(ValueError):
                parse_map_link("https://maps.app.goo.gl/evil")
        self.assertEqual(get.call_count, 1)    # never fetched the non-Google host
