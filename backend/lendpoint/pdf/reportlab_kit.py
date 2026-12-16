"""
The house PDF look for reportlab documents (table reports, exports, the
compliance report): the same letterhead, lime-and-green brand rule, dark green
table heads and "Page X of Y" footer as templates/pdf/base.html.

    doc = SimpleDocTemplate(buf, pagesize=A4, **page_margins())
    story = [*letterhead(lh, "Loan Book", ["Period: …"], doc.width), table, …]
    doc.build(story, canvasmaker=footer_canvas(lh, "Note on the footer", side=doc.leftMargin))
"""
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import Image, Paragraph, Spacer, Table, TableStyle

from . import brand

_SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "per", "the", "to", "vs", "via"}


def title_case(text):
    """
    "loan book by officer" → "Loan Book by Officer". House style for report
    titles and headings: Title Case, never ALL CAPS. Words already holding
    capitals (KES, M-Pesa, PAR30) are kept as written.
    """
    words = str(text or "").split(" ")
    out = []
    for i, w in enumerate(words):
        if not w or any(c.isupper() for c in w):
            out.append(w)
        elif i and w.lower() in _SMALL_WORDS:
            out.append(w.lower())
        else:
            out.append(w[0].upper() + w[1:])
    return " ".join(out)

GREEN = colors.HexColor(brand.GREEN)
GREEN_DEEP = colors.HexColor(brand.GREEN_DEEP)
LIME = colors.HexColor(brand.LIME)
MINT = colors.HexColor(brand.MINT)
ZEBRA = colors.HexColor(brand.ZEBRA)
BORDER = colors.HexColor(brand.BORDER)
MUTED = colors.HexColor(brand.MUTED)

ACCENT_WIDTH = 30 * mm
FRAME_PAD = 6  # SimpleDocTemplate's frame padding (pt) on each side


def content_width(doc):
    """The width a full-width flowable can use: the frame inside its default padding."""
    return doc.width - 2 * FRAME_PAD
FOOTER_SPACE = 22 * mm  # bottom margin that leaves room for the footer


def page_margins(side=14 * mm, top=14 * mm):
    return {"leftMargin": side, "rightMargin": side, "topMargin": top, "bottomMargin": FOOTER_SPACE}


def styles():
    return {
        "name": ParagraphStyle("lp_name", fontName="Helvetica-Bold", fontSize=17, leading=20, textColor=GREEN),
        "lines": ParagraphStyle("lp_lines", fontName="Helvetica", fontSize=7.8, leading=11, textColor=MUTED),
        "title": ParagraphStyle("lp_title", fontName="Helvetica-Bold", fontSize=17, leading=20, textColor=GREEN,
                                alignment=2),
        "meta": ParagraphStyle("lp_meta", fontName="Helvetica", fontSize=8.2, leading=11.5, textColor=MUTED,
                               alignment=2),
        "h2": ParagraphStyle("lp_h2", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=GREEN,
                             spaceBefore=12, spaceAfter=6),
        "body": ParagraphStyle("lp_body", fontName="Helvetica", fontSize=8.8, leading=12, textColor=GREEN_DEEP),
        "small": ParagraphStyle("lp_small", fontName="Helvetica", fontSize=7.8, leading=10.5, textColor=MUTED),
        "cell": ParagraphStyle("lp_cell", fontName="Helvetica", fontSize=7.8, leading=10, textColor=GREEN_DEEP),
        "head": ParagraphStyle("lp_head", fontName="Helvetica-Bold", fontSize=7.8, leading=10,
                               textColor=colors.white),
    }


def _colors(lh):
    """(primary, secondary, text-on-primary) for an issuer — its brand colours, LendPoint's by default."""
    primary = (lh or {}).get("primary") or brand.GREEN
    secondary = (lh or {}).get("secondary") or brand.LIME
    on_primary = GREEN_DEEP if brand.is_light(brand.hex6(primary, brand.GREEN)) else colors.white
    return colors.HexColor(primary), colors.HexColor(secondary), on_primary


def brand_rule(width, thickness=2.4, lh=None):
    """The issuer's secondary colour as a short accent on the left, its primary colour for the rest."""
    primary, secondary, _ = _colors(lh)
    rule = Table([["", ""]], colWidths=[ACCENT_WIDTH, width - ACCENT_WIDTH], rowHeights=[thickness], hAlign="LEFT")
    rule.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), secondary), ("BACKGROUND", (1, 0), (1, 0), primary),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return rule


_NO_PAD = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]


def _logo(data_uri, max_h=15 * mm, max_w=34 * mm):
    """The issuer's logo at its own proportions, within max_h × max_w."""
    import base64
    import io
    from reportlab.lib.utils import ImageReader

    raw = base64.b64decode(data_uri.split(",", 1)[1])
    w, h = ImageReader(io.BytesIO(raw)).getSize()
    scale = min(max_h / h, max_w / w)
    return Image(io.BytesIO(raw), width=w * scale, height=h * scale)


def _contact_block(lh, width, primary):
    """Address on its own line, then phone · email · website — each behind a brand-coloured icon."""
    from . import icons

    st = styles()
    text = st["lines"].clone("lp_contact", leading=9.5)
    size = 6.6
    rows, line = [], []
    for kind, value in lh.get("contacts") or []:
        cell = [icons.flowable(kind, size, primary), Paragraph(escape(value), text)]
        if kind == "address":
            rows.append([cell])
        else:
            line.append(cell)
    if line:
        rows.append(line)
    out = []
    for cells in rows:
        data, widths = [], []
        for icon, para in cells:
            tw = min(stringWidth(para.text, text.fontName, text.fontSize) + 2, width * 0.8)
            data += [icon, para]
            widths += [size + 4, tw + 10]
        t = Table([data], colWidths=widths, hAlign="LEFT")
        t.setStyle(TableStyle(_NO_PAD + [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                         ("TOPPADDING", (0, 0), (-1, -1), 1.2)]))
        out.append(t)
    return out


def letterhead(lh, title, meta_lines, width):
    """
    The top of the first page: the issuer (lh, from brand.*_letterhead) on the
    left — logo, name, contacts behind small icons, all in its brand colour —
    the document title and its meta lines (period, generated…) on the right,
    then the brand rule. meta_lines may carry reportlab markup.
    `width` is doc.width; the frame padding is taken off here.
    """
    st = styles()
    primary, _, _ = _colors(lh)
    width -= 2 * FRAME_PAD
    right_w = min(105 * mm, width * 0.42)
    left_w = width - right_w

    name_style = st["name"].clone("lp_name_brand", textColor=primary, fontSize=16, leading=19)
    details = [Paragraph(escape(lh["name"]), name_style)]
    if lh.get("contacts"):
        details += [Spacer(1, 2.5)] + _contact_block(lh, left_w, primary)
    elif lh.get("lines"):
        details += [Spacer(1, 3), Paragraph("<br/>".join(escape(l) for l in lh["lines"]), st["lines"])]

    left = details
    if lh.get("mark"):
        try:
            logo = _logo(lh["mark"])
            gap = 4 * mm
            left = Table([[logo, details]], colWidths=[logo.drawWidth + gap, left_w - logo.drawWidth - gap],
                         style=_NO_PAD + [("VALIGN", (0, 0), (-1, -1), "MIDDLE")])
        except Exception:
            left = details  # an unreadable logo never stops the document

    right = [Paragraph(escape(title_case(title)), st["title"].clone("lp_title_brand", textColor=primary))]
    if meta_lines:
        right += [Spacer(1, 3), Paragraph("<br/>".join(meta_lines), st["meta"])]

    head = Table([[left, right]], colWidths=[left_w, right_w], hAlign="LEFT")
    head.setStyle(TableStyle(_NO_PAD + [("VALIGN", (0, 0), (0, 0), "MIDDLE"), ("VALIGN", (1, 0), (1, 0), "TOP")]))
    return [head, Spacer(1, 4 * mm), brand_rule(width, lh=lh), Spacer(1, 5 * mm)]


def section(text):
    """A section heading: small lime square, green label in Title Case."""
    return Paragraph(
        f'<font color="{brand.LIME}">&#9632;</font>&nbsp;&nbsp;{escape(title_case(text))}', styles()["h2"],
    )


def data_table_style(n_rows, *, font_size=7.8, numeric_cols=(), total_row=False, grid=False, padding=4, lh=None):
    """Head in the issuer's primary colour, zebra rows, hairlines; optional totals row in a tint of it."""
    primary, secondary, on_primary = _colors(lh)
    hexp = brand.hex6((lh or {}).get("primary"), brand.GREEN)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), primary),
        ("TEXTCOLOR", (0, 0), (-1, 0), on_primary),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), font_size),
        ("TEXTCOLOR", (0, 1), (-1, -1), GREEN_DEEP),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), padding), ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    if grid:
        cmds.append(("INNERGRID", (0, 1), (-1, -1), 0.3, BORDER))
        cmds.append(("BOX", (0, 0), (-1, -1), 0.4, BORDER))
    for c in numeric_cols:
        cmds.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    last_body = n_rows - (2 if total_row else 1)
    zebra = colors.HexColor(brand.tint(hexp, 0.04))
    cmds += [("BACKGROUND", (0, i), (-1, i), zebra) for i in range(2, last_body + 1, 2)]
    if total_row:
        cmds += [
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(brand.tint(hexp, 0.10))),
            ("LINEABOVE", (0, -1), (-1, -1), 1.6, secondary),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("TEXTCOLOR", (0, -1), (-1, -1), primary),
        ]
    return TableStyle(cmds)


def footer_canvas(lh, note="", side=14 * mm, centre="", running_head=""):
    """
    A canvasmaker for doc.build(): the brand rule, then on every page —
        <issuer>                  <centre>                  Page X of Y
        <note>                                         <issuer contact>
    in the issuer's colours. `side` is the document's left/right margin;
    works in portrait or landscape. With `running_head`, pages after the
    first also carry  <issuer> ··· <running_head>  above a hairline at the top.
    """
    primary, secondary, _ = _colors(lh)

    class _FooterCanvas(pdf_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self._draw_footer(total)
                super().showPage()
            super().save()

        def _draw_footer(self, total):
            page_w = self._pagesize[0]
            left, right = side + FRAME_PAD, page_w - side - FRAME_PAD
            rule_y = 15 * mm

            self.saveState()
            self.setFillColor(secondary)
            self.rect(left, rule_y, ACCENT_WIDTH, 1, stroke=0, fill=1)
            self.setFillColor(primary)
            self.rect(left + ACCENT_WIDTH, rule_y + 0.25, right - left - ACCENT_WIDTH, 0.5, stroke=0, fill=1)

            top, bottom = 11 * mm, 7.5 * mm
            self.setFillColor(primary)
            self.setFont("Helvetica-Bold", 7.5)
            self.drawString(left, top, lh["footer_name"])
            self.drawRightString(right, top, f"Page {self._pageNumber} of {total}")
            self.setFillColor(MUTED)
            self.setFont("Helvetica", 7)
            if centre:
                self.drawCentredString((left + right) / 2, top, centre)
            if note:
                self.drawString(left, bottom, note)
            self.drawRightString(right, bottom, lh["footer_contact"])
            if running_head and self._pageNumber > 1:
                head_y = self._pagesize[1] - 8.5 * mm
                self.setFillColor(primary)
                self.setFont("Helvetica-Bold", 7.5)
                self.drawString(left, head_y, lh["name"])
                self.setFillColor(MUTED)
                self.setFont("Helvetica", 7)
                self.drawRightString(right, head_y, running_head)
                self.setStrokeColor(primary)
                self.setLineWidth(0.4)
                self.line(left, head_y - 2.5 * mm, right, head_y - 2.5 * mm)
            self.restoreState()

    return _FooterCanvas
