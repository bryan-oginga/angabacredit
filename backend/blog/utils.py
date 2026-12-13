import re
from html import escape, unescape

_HTML_BLOCK_TAG_RE = re.compile(r"<(p|h1|h2|h3|h4|ul|ol|li|div|blockquote|figure)[\s>]", re.IGNORECASE)
_BLOCK_SPLIT_RE = re.compile(r"\r\n\s*\r\n|\n\s*\n")
_NUMBERED_HEADING_RE = re.compile(r"^\d+\.\s+(.{1,100})$")
_BULLET_LEAD_RE = re.compile(r"^([A-Z][\w()/&,'’\- ]{1,40}?)\s+(—|--)\s+(.+)$", re.DOTALL)
_URL_RE = re.compile(r"(https?://[^\s<]+)")
_KNOWN_ACRONYMS = {
    "mfi", "mfis", "sacco", "saccos", "cbk", "sasra", "api", "sms", "kes",
    "pin", "kyc", "aml", "ussd", "id", "b2c", "b2b", "faq", "seo", "ai",
}


_H1_OPEN_RE = re.compile(r"<h1(?=[\s>])", re.IGNORECASE)
_H1_CLOSE_RE = re.compile(r"</h1\s*>", re.IGNORECASE)
_IMG_RE = re.compile(r"<img\b([^>]*?)(/?)>", re.IGNORECASE)

# An <h2> whose text mentions FAQ / frequently asked questions starts a FAQ
# section; it runs until the next <h2>. Each <h3> inside is a question and
# everything up to the next <h3> is its answer.
_FAQ_H2_RE = re.compile(
    r"<h2[^>]*>\s*(?:[^<]*?)(?:frequently asked questions|faqs?\b)[^<]*</h2\s*>",
    re.IGNORECASE,
)
_NEXT_H2_RE = re.compile(r"<h2[\s>]", re.IGNORECASE)
_FAQ_ITEM_RE = re.compile(r"<h3[^>]*>(.*?)</h3\s*>(.*?)(?=<h3[\s>]|$)", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _plain_text(html):
    return _WS_RE.sub(" ", unescape(_TAG_RE.sub(" ", html))).strip()


def extract_faqs(html):
    """(question, answer) pairs from a post's FAQ section, as plain text.

    Used to emit FAQPage structured data that mirrors what readers see.
    Returns [] when the post has no FAQ section.
    """
    if not html:
        return []
    start = _FAQ_H2_RE.search(html)
    if not start:
        return []
    rest = html[start.end():]
    end = _NEXT_H2_RE.search(rest)
    section = rest[: end.start()] if end else rest
    faqs = []
    for question, answer in _FAQ_ITEM_RE.findall(section):
        question, answer = _plain_text(question), _plain_text(answer)
        if question and answer:
            faqs.append((question, answer))
    return faqs


def enhance_post_html(html):
    """
    Final pass over a rendered post body:
      - the page's single <h1> is the post title, so any <h1> in the body becomes <h2>
      - body images get lazy loading, async decoding and (if missing) an empty alt
    """
    if not html:
        return html
    html = _H1_OPEN_RE.sub("<h2", html)
    html = _H1_CLOSE_RE.sub("</h2>", html)

    def _img(match):
        attrs = match.group(1)
        if not re.search(r"\sloading=", attrs, re.IGNORECASE):
            attrs += ' loading="lazy"'
        if not re.search(r"\sdecoding=", attrs, re.IGNORECASE):
            attrs += ' decoding="async"'
        if not re.search(r"\salt=", attrs, re.IGNORECASE):
            attrs += ' alt=""'
        return f"<img{attrs}{match.group(2)}>"

    return _IMG_RE.sub(_img, html)


def _titlecase_heading(text):
    words = []
    for word in text.split(" "):
        core = re.sub(r"[^\w]", "", word).lower()
        words.append(word if core in _KNOWN_ACRONYMS or core.isdigit() else word.capitalize())
    return " ".join(words)


def is_preformatted_html(text):
    """True if the text already contains block-level HTML tags."""
    return bool(text) and bool(_HTML_BLOCK_TAG_RE.search(text))


def _linkify(escaped_text):
    return _URL_RE.sub(
        lambda m: f'<a href="{m.group(1)}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>',
        escaped_text,
    )


def _classify(block):
    single_line = "\n" not in block
    if single_line and 0 < len(block) <= 100 and block.isupper() and len(block.split()) >= 2:
        return "heading", block
    numbered = _NUMBERED_HEADING_RE.match(block) if single_line else None
    if numbered and len(block) <= 100:
        return "subheading", numbered.group(1)
    bullet = _BULLET_LEAD_RE.match(block) if single_line else None
    if bullet:
        return "bullet", (bullet.group(1), bullet.group(3))
    return "paragraph", block


def format_plain_text_to_html(text):
    """
    Best-effort conversion of legacy plain-text post bodies (blank-line
    separated paragraphs, ALL-CAPS section titles, "1. Title" sub-headings,
    "Lead phrase — detail" bullet lines) into semantic HTML.

    Leaves already-formatted HTML untouched (see is_preformatted_html).
    """
    if not text:
        return text
    if is_preformatted_html(text):
        return text

    blocks = [b.strip() for b in _BLOCK_SPLIT_RE.split(text.strip()) if b.strip()]
    html_parts = []
    pending_bullets = []

    def flush_bullets():
        if pending_bullets:
            items = "".join(
                f"<li><strong>{_linkify(escape(lead))}</strong> — {_linkify(escape(detail))}</li>"
                for lead, detail in pending_bullets
            )
            html_parts.append(f"<ul>{items}</ul>")
            pending_bullets.clear()

    for block in blocks:
        kind, payload = _classify(block)
        if kind == "bullet":
            pending_bullets.append(payload)
            continue
        flush_bullets()
        if kind == "heading":
            html_parts.append(f"<h2>{_linkify(escape(_titlecase_heading(payload)))}</h2>")
        elif kind == "subheading":
            html_parts.append(f"<h3>{_linkify(escape(payload))}</h3>")
        else:
            normalized = re.sub(r"\s*\n\s*", " ", payload)
            html_parts.append(f"<p>{_linkify(escape(normalized))}</p>")
    flush_bullets()

    return "\n".join(html_parts)
