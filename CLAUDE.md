# CLAUDE.md

Angaba Credit: a single-organisation Enterprise deployment of the LendPoint engine, for Angaba
Credit (Uganda). Read README.md first: it lists what differs from LendPoint.

- The engine code is LendPoint's (`c:\Users\Brian\Desktop\lendpoint`, forked at `781260fe`). Its
  CLAUDE.md applies here for architecture, the loans and ledger domain, permissions and UI conventions.
  Keep the `lendpoint` package and module names, so LendPoint fixes can be brought across.
- One workspace only: schema `settings.SINGLE_TENANT_SCHEMA` (`angaba`), subdomain `admin` (staff); clients use `clients.<domain>`,
  shareholders `shareholders.<domain>` (role `investor`, `frontend/tenant/src/layouts/ShareholderLayout.jsx`). Never add
  self-serve signup, platform billing or trial logic back.
- Domain-dependent values come from `BASE_DOMAIN`. Don't hardcode `angabalokolumcredit.com` in Python or
  JS. The exception is nginx, which can't read env.
- Landing site: the MetroBank HTML template's pages, kept as supplied, in
  `backend/templates/angaba/<page>.html` (served at `/<page>/`, `index.html` at `/`) +
  `backend/home/angaba_urls.py`; assets in `backend/staticfiles/angaba/`; source copy in
  `backend/template/metrobank/`. Only paths changed: `{% static %}` and
  `{% url 'home:page' '<page>' %}`. Don't edit template content or styles unless asked.
  No build step. LendPoint's `templates/public/` is unused.
- Angaba-only apps (not in LendPoint): `hrm` (HR on payroll employees) and `shareholders`
  (register, dividends, payouts). See README "How it relates to LendPoint".
- Mobile app: not started. It will be ported from LendPoint's `mobile/`.
