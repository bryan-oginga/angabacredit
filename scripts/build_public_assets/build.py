"""Build the public site's single CSS bundle: backend/staticfiles/lassets/css/site.min.css

The public pages are Django templates on a Bootstrap-based theme whose stylesheets
total ~1.4 MB unminified (two overlapping Font Awesome copies, unused components...).
This script:
  1. concatenates the theme CSS in its original cascade order,
  2. drops rules no template or runtime JS references (PurgeCSS),
  3. minifies (lightningcss),
  4. shrinks the icon fonts to the glyphs actually used (fontTools -> woff2).

Source CSS/fonts are never modified; generated output is site.min.css and
lassets/fonts/subset/.

Re-run whenever you add classes/icons to a public template or edit any source CSS
(otherwise new classes/icons won't exist in the bundle):

    cd scripts/build_public_assets && npm install     # first time only
    pip install fonttools brotli                       # first time only
    python scripts/build_public_assets/build.py
"""

import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LASSETS = ROOT / "backend" / "staticfiles" / "lassets"
CSS_DIR = LASSETS / "css"
FONTS_DIR = LASSETS / "fonts"
SUBSET_DIR = FONTS_DIR / "subset"
OUT = CSS_DIR / "site.min.css"
BASE_HTML = ROOT / "backend" / "templates" / "base.html"

# Same order the stylesheets were previously cascaded in (bootstrap first, then the
# theme's former @imports, then style.css / responsive.css / our overrides).
ORDER = [
    "bootstrap.min.css",
    "animate.css",
    "swiper.min.css",
    "nice-select.css",
    "linear.css",
    "fontawesome-free.css",
    "fontawesome.css",
    "flaticon.css",
    "flaticon-finance.css",
    "flaticon-set-business.css",
    "tm-bs-mp.css",
    "tm-utility-classes.css",
    "style.css",
    "responsive.css",
    "custom-overrides.css",
]


def node(*args):
    subprocess.run(["node", *map(str, args)], check=True, cwd=ROOT)


def bundle(tmp: Path) -> Path:
    parts = []
    for name in ORDER:
        text = (CSS_DIR / name).read_text(encoding="utf-8", errors="ignore")
        parts.append(re.sub(r'@charset\s+"[^"]*";', "", text))
    out = tmp / "bundle.css"
    out.write_text("\n".join(parts), encoding="utf-8")
    return out


def purge(bundle_css: Path, tmp: Path) -> Path:
    out = tmp / "purged.css"
    node(HERE / "purge.mjs", bundle_css, out)
    return out


def minify(src: Path, dst: Path):
    node(HERE / "minify.mjs", src, dst)


def used_codepoints(css: str) -> set:
    cps = set()
    for _, body in re.findall(r'content:\s*(["\'])(.*?)\1', css):
        for esc, ch in re.findall(r"\\([0-9a-fA-F]{1,6})\s?|(.)", body):
            cp = int(esc, 16) if esc else ord(ch)
            if cp > 0x7F:
                cps.add(cp)
    return cps


def subset_fonts(css: str, codepoints: set) -> str:
    from fontTools import subset

    shutil.rmtree(SUBSET_DIR, ignore_errors=True)
    SUBSET_DIR.mkdir(parents=True)
    done = {}

    def candidates(rel: str):
        base = (CSS_DIR / rel).resolve().with_suffix("")
        return [base.with_suffix(e) for e in (".woff2", ".woff", ".ttf") if base.with_suffix(e).exists()]

    def load(rel: str):
        for path in candidates(rel):
            try:
                opts = subset.Options()
                opts.flavor = "woff2"
                opts.layout_features = ["*"]
                return path, opts, subset.load_font(str(path), opts)
            except Exception as exc:  # e.g. a truncated/corrupt .woff2 in the theme
                print(f"  ! {path.name} unreadable ({type(exc).__name__}), trying next format")
        return None

    def rewrite(match):
        block = match.group(0)
        if "/fonts/text/" in block:  # self-hosted text fonts: keep as-is (subsetting is icon-only)
            return block
        local = [u for u in re.findall(r"url\(\s*['\"]?([^)'\"?#]+)", block) if not u.startswith("http")]
        loaded = load(local[0]) if local else None
        if loaded is None:
            print("  ! no readable local font for a @font-face, left untouched:", block[:80])
            return block
        src, opts, font = loaded
        key = "-".join(src.relative_to(FONTS_DIR).with_suffix("").parts)
        if key not in done:
            sub = subset.Subsetter(opts)
            sub.populate(unicodes=sorted(codepoints))
            sub.subset(font)
            target = SUBSET_DIR / f"{key}.woff2"
            subset.save_font(font, str(target), opts)
            done[key] = (src.stat().st_size, target.stat().st_size)
        # Some theme blocks declare `src` twice (IE fallback first); the last one wins in
        # browsers, so drop every src and leave exactly one pointing at the subset file.
        block = re.sub(r"src:(?:(?!;|\}).)+;?", "", block)
        return block[:-1].rstrip(";") + f';src:url(../fonts/subset/{key}.woff2)format("woff2")}}'

    css = re.sub(r"@font-face\{[^}]*\}", rewrite, css)
    # The theme shipped a duplicate @font-face pointing at its demo host; nothing local to serve.
    css = re.sub(r"@font-face\{[^}]*url\(https?://html\.kodesolution\.com[^}]*\}", "", css)
    before = sum(a for a, _ in done.values())
    after = sum(b for _, b in done.values())
    print(f"  fonts: {len(done)} files, {before // 1024} KB -> {after // 1024} KB")
    return css


def stamp_cache_busters():
    """Production serves /static/ unhashed with `Cache-Control: max-age=30d, immutable`, so a file
    that changes but keeps its URL stays stale in returning visitors' browsers for a month. Put a
    content hash in the URLs of the two files that get rebuilt/edited under a fixed name."""
    with open(BASE_HTML, encoding="utf-8", newline="") as fh:
        html = fh.read()
    for rel in ("css/site.min.css", "js/script.js", "js/country-pricing.js"):
        digest = hashlib.sha1((LASSETS / rel).read_bytes()).hexdigest()[:10]
        pattern = r"(lassets/" + re.escape(rel) + r"' %\})(\?v=\w+)?"
        html, n = re.subn(pattern, lambda m: m.group(1) + "?v=" + digest, html)
        if n != 1:
            sys.exit(f"base.html: expected exactly one reference to {rel}, found {n}")
        print(f"  cache-buster: {rel} -> ?v={digest}")
    with open(BASE_HTML, "w", encoding="utf-8", newline="") as fh:
        fh.write(html)


def main():
    before = sum((CSS_DIR / n).stat().st_size for n in ORDER)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        purged = purge(bundle(tmp), tmp)
        minified = tmp / "min.css"
        minify(purged, minified)
        css = minified.read_text(encoding="utf-8")
        css = subset_fonts(css, used_codepoints(css))
        OUT.write_text(css, encoding="utf-8")
    print(f"  css: {before // 1024} KB source -> {OUT.stat().st_size // 1024} KB {OUT.relative_to(ROOT)}")
    stamp_cache_busters()


if __name__ == "__main__":
    sys.exit(main())
