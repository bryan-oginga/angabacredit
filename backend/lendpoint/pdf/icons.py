"""
Small line icons for letterheads (address, phone, email, website), drawn in
the organisation's brand colour — the same shapes as vector graphics on a
reportlab PDF and as crisp PNGs for an Excel sheet. No emoji, no icon font.

Shapes are defined once on a unit square (x right, y up) and interpreted by
both renderers:
    ("circle", cx, cy, r)                 outline
    ("disc", cx, cy, r[, "white"])        filled
    ("ellipse", cx, cy, rx, ry)           outline
    ("rrect", x, y, w, h, radius)         outline
    ("poly", [(x, y), ...])               filled
    ("line", [(x, y), ...])               polyline
"""
import io

SHAPES = {
    "address": [
        ("poly", [(0.5, 0.02), (0.22, 0.52), (0.78, 0.52)]),
        ("disc", 0.5, 0.63, 0.31),
        ("disc", 0.5, 0.63, 0.12, "white"),
    ],
    "phone": [
        ("rrect", 0.24, 0.03, 0.52, 0.94, 0.11),
        ("line", [(0.42, 0.16), (0.58, 0.16)]),
    ],
    "email": [
        ("rrect", 0.05, 0.17, 0.90, 0.66, 0.08),
        ("line", [(0.08, 0.79), (0.5, 0.46), (0.92, 0.79)]),
    ],
    "website": [
        ("circle", 0.5, 0.5, 0.45),
        ("ellipse", 0.5, 0.5, 0.18, 0.45),
        ("line", [(0.06, 0.5), (0.94, 0.5)]),
    ],
}
STROKE = 0.1  # line width, as a share of the icon size


# ── reportlab ─────────────────────────────────────────────────────────────────

def draw(canvas, kind, x, y, size, color):
    """Draw icon `kind` with its bottom-left corner at (x, y), `size` points square."""
    from reportlab.lib import colors as rl_colors

    col = rl_colors.HexColor(color) if isinstance(color, str) else color
    canvas.saveState()
    canvas.setStrokeColor(col)
    canvas.setFillColor(col)
    canvas.setLineWidth(size * STROKE)
    canvas.setLineCap(1)
    canvas.setLineJoin(1)
    X = lambda v: x + v * size  # noqa: E731
    Y = lambda v: y + v * size  # noqa: E731
    for shape in SHAPES[kind]:
        op = shape[0]
        if op == "circle":
            canvas.circle(X(shape[1]), Y(shape[2]), shape[3] * size, stroke=1, fill=0)
        elif op == "disc":
            if len(shape) > 4:
                canvas.setFillColor(rl_colors.white)
            canvas.circle(X(shape[1]), Y(shape[2]), shape[3] * size, stroke=0, fill=1)
            canvas.setFillColor(col)
        elif op == "ellipse":
            _, cx, cy, rx, ry = shape
            canvas.ellipse(X(cx - rx), Y(cy - ry), X(cx + rx), Y(cy + ry), stroke=1, fill=0)
        elif op == "rrect":
            _, rx, ry, w, h, r = shape
            canvas.roundRect(X(rx), Y(ry), w * size, h * size, r * size, stroke=1, fill=0)
        elif op in ("poly", "line"):
            path = canvas.beginPath()
            pts = shape[1]
            path.moveTo(X(pts[0][0]), Y(pts[0][1]))
            for px, py in pts[1:]:
                path.lineTo(X(px), Y(py))
            if op == "poly":
                path.close()
                canvas.drawPath(path, stroke=0, fill=1)
            else:
                canvas.drawPath(path, stroke=1, fill=0)
    canvas.restoreState()


def flowable(kind, size, color):
    """The icon as a reportlab flowable (for a table cell next to its text)."""
    from reportlab.platypus import Flowable

    class _Icon(Flowable):
        def wrap(self, *_):
            return size, size

        def draw(self):
            draw(self.canv, kind, 0, 0, size, color)

    return _Icon()


# ── PNG (Excel) ───────────────────────────────────────────────────────────────

def png(kind, px, color, scale=4):
    """The icon as PNG bytes, `px` pixels square (drawn large and scaled down for smooth edges)."""
    from PIL import Image, ImageDraw

    big = px * scale
    img = Image.new("RGBA", (big, big), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    width = max(1, round(big * STROKE))
    P = lambda x, y: (x * big, (1 - y) * big)  # noqa: E731  (PIL's y runs down)
    for shape in SHAPES[kind]:
        op = shape[0]
        if op in ("circle", "disc"):
            cx, cy, r = shape[1:4]
            box = [P(cx - r, cy + r), P(cx + r, cy - r)]
            if op == "circle":
                d.ellipse(box, outline=color, width=width)
            else:
                d.ellipse(box, fill="white" if len(shape) > 4 else color)
        elif op == "ellipse":
            _, cx, cy, rx, ry = shape
            d.ellipse([P(cx - rx, cy + ry), P(cx + rx, cy - ry)], outline=color, width=width)
        elif op == "rrect":
            _, x, y, w, h, r = shape
            d.rounded_rectangle([P(x, y + h), P(x + w, y)], radius=r * big, outline=color, width=width)
        elif op == "poly":
            d.polygon([P(*p) for p in shape[1]], fill=color)
        elif op == "line":
            d.line([P(*p) for p in shape[1]], fill=color, width=width, joint="curve")
    img = img.resize((px, px), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
