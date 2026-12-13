from django.test import TestCase

from blog.utils import enhance_post_html, format_plain_text_to_html, is_preformatted_html


class FormatPlainTextToHtmlTests(TestCase):
    def test_preformatted_html_passes_through_untouched(self):
        html = "<p>Already <strong>formatted</strong>.</p>"
        self.assertTrue(is_preformatted_html(html))
        self.assertEqual(format_plain_text_to_html(html), html)

    def test_blank_line_separated_text_becomes_paragraphs(self):
        text = "First paragraph.\r\n\r\nSecond paragraph."
        result = format_plain_text_to_html(text)
        self.assertEqual(result, "<p>First paragraph.</p>\n<p>Second paragraph.</p>")

    def test_all_caps_line_becomes_titlecased_h2_preserving_acronyms(self):
        text = "WHY MFIS AND SACCOS STRUGGLE"
        result = format_plain_text_to_html(text)
        self.assertEqual(result, "<h2>Why MFIS And SACCOS Struggle</h2>")

    def test_numbered_line_becomes_h3_without_the_number(self):
        text = "1. Instant Disbursement Pipeline\r\n\r\nBorrowers apply from their phone."
        result = format_plain_text_to_html(text)
        self.assertIn("<h3>Instant Disbursement Pipeline</h3>", result)
        self.assertIn("<p>Borrowers apply from their phone.</p>", result)

    def test_consecutive_em_dash_lines_group_into_a_bullet_list(self):
        text = (
            "Slow turnaround — approval chains that take days.\r\n\r\n"
            "Blind risk — no data-backed view of history."
        )
        result = format_plain_text_to_html(text)
        self.assertEqual(
            result,
            "<ul><li><strong>Slow turnaround</strong> — approval chains that take days.</li>"
            "<li><strong>Blind risk</strong> — no data-backed view of history.</li></ul>",
        )

    def test_bare_url_is_linkified(self):
        text = "Read more at https://lendpoint.africa/pricing for details."
        result = format_plain_text_to_html(text)
        self.assertIn(
            '<a href="https://lendpoint.africa/pricing" target="_blank" rel="noopener noreferrer">'
            "https://lendpoint.africa/pricing</a>",
            result,
        )

    def test_special_characters_are_html_escaped(self):
        text = "Loans & repayments < 5% rate."
        result = format_plain_text_to_html(text)
        self.assertEqual(result, "<p>Loans &amp; repayments &lt; 5% rate.</p>")

    def test_empty_body_returns_unchanged(self):
        self.assertEqual(format_plain_text_to_html(""), "")
        self.assertIsNone(format_plain_text_to_html(None))


class EnhancePostHtmlTests(TestCase):
    def test_body_h1_is_demoted_to_h2_so_the_page_keeps_a_single_h1(self):
        self.assertEqual(
            enhance_post_html('<h1 class="x">Big</h1><p>text</p>'),
            '<h2 class="x">Big</h2><p>text</p>',
        )

    def test_h1_lookalike_tags_are_left_alone(self):
        self.assertEqual(enhance_post_html("<h10>x</h10>"), "<h10>x</h10>")

    def test_images_get_lazy_loading_async_decoding_and_alt(self):
        result = enhance_post_html('<img src="a.png">')
        self.assertIn('loading="lazy"', result)
        self.assertIn('decoding="async"', result)
        self.assertIn('alt=""', result)

    def test_existing_image_attributes_are_preserved(self):
        result = enhance_post_html('<img src="a.png" alt="Dashboard" loading="eager" />')
        self.assertIn('alt="Dashboard"', result)
        self.assertIn('loading="eager"', result)
        self.assertNotIn('loading="lazy"', result)
        self.assertNotIn('alt=""', result)

    def test_is_idempotent_and_handles_empty(self):
        once = enhance_post_html('<h1>T</h1><img src="a.png">')
        self.assertEqual(enhance_post_html(once), once)
        self.assertEqual(enhance_post_html(""), "")
        self.assertIsNone(enhance_post_html(None))
