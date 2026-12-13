// Content is resolved from the repo root (build.py runs purgecss from there).
module.exports = {
  content: [
    "backend/templates/base.html",
    "backend/templates/404.html",
    "backend/templates/includes/**/*.html",
    "backend/templates/public/**/*.html",
    // Classes that JS adds/removes at runtime appear as string literals here.
    "backend/staticfiles/lassets/js/script.js",
    "backend/staticfiles/lassets/js/country-pricing.js",
    "backend/staticfiles/lassets/js/bootstrap.min.js",
    "backend/staticfiles/lassets/js/swiper.min.js",
    "backend/staticfiles/lassets/js/wow.js",
    "backend/staticfiles/lassets/js/appear.js",
    "backend/staticfiles/lassets/js/nice-select.min.js",
  ],
  // Keep every @font-face: the theme references its text fonts only via CSS variables, which PurgeCSS
  // can't see, so pruning would drop them. Unused icon faces are tiny after build.py subsets them.
  fontFace: false,
  keyframes: true,
  variables: false,
  safelist: {
    standard: [
      "html", "body",
      // tags that appear only in blog-post bodies written in the admin
      "table", "thead", "tbody", "tfoot", "tr", "th", "td", "blockquote", "pre", "code",
      "figure", "figcaption", "hr", "img", "iframe", "video", "ol", "ul", "li", "dl", "dt", "dd",
      "h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "em", "i", "u", "sup", "sub", "mark", "small",
    ],
    greedy: [
      // blog article styling + anything JS-driven
      /blog-post-body/, /blog-details/,
      // Classes the admin's blog editor writes into post bodies (stored in the DB, so no template
      // contains them): add any new one here or the build will strip its styles.
      /post-cta/,
      /^swiper/, /^nice-select/, /^animated/, /^wow/, /^fade/, /^collaps/, /^dropdown/,
      /^show$/, /^active/, /^current/, /^open/, /^loaded/, /^sticky/, /^fixed-header/,
      /mobile-menu/, /now-visible/, /expanded/, /^tab-/, /^modal/, /^is-/, /visually-hidden/,
      // bootstrap grid + spacing/utility families, so new markup using them still works
      /^col($|-)/, /^row/, /^container/, /^g[xy]?-\d/, /^order-/, /^offset-/,
      /^[mp][trblxy]?-(\w+-)?\d/, /^[mp][trblxy]?-auto/,
      /^text-/, /^d-/, /^flex-/, /^align-/, /^justify-/, /^float-/, /^position-/, /^overflow-/,
      /^w-\d/, /^h-\d/, /^font-/, /^rounded/, /^border/, /^shadow/, /^bg-/,
    ],
  },
};
