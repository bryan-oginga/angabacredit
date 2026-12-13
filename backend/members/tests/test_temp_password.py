from django.test import SimpleTestCase

from members.services.member_activation_service import _generate_temp_password


class EasyTempPasswordTests(SimpleTestCase):
    """2026-12-04: clients (many older) found "Kx7#mP2!qN"-style passwords
    hard to read off an SMS. Now 6 small letters/digits, no look-alikes."""

    def test_six_easy_characters(self):
        for _ in range(500):
            pw = _generate_temp_password()
            self.assertEqual(len(pw), 6)
            self.assertEqual(pw, pw.lower())
            self.assertFalse(set(pw) & set("il1o0"), pw)
            self.assertTrue(pw.isalnum(), pw)
            self.assertTrue(any(c.isdigit() for c in pw) and any(c.isalpha() for c in pw), pw)

    def test_not_repeating(self):
        self.assertGreater(len({_generate_temp_password() for _ in range(200)}), 195)
