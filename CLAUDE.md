# CLAUDE.md

Angaba Credit: a single-organisation Enterprise deployment of the LendPoint engine, for Angaba
Microfinance (Uganda). Read README.md first: it lists what differs from LendPoint.

- The engine code is LendPoint's (`c:\Users\Brian\Desktop\lendpoint`, forked at `781260fe`). Its
  CLAUDE.md applies here for architecture, the loans and ledger domain, permissions and UI conventions.
  Keep the `lendpoint` package and module names, so LendPoint fixes can be brought across.
- One workspace only: schema `settings.SINGLE_TENANT_SCHEMA` (`angaba`), subdomain `admin` (staff); clients use `clients.<domain>`. Never add
  self-serve signup, platform billing or trial logic back.
- Domain-dependent values come from `BASE_DOMAIN`. Don't hardcode `angabalokolumcredit.com` in Python or
  JS. The exception is nginx, which can't read env.
- Landing site: `backend/templates/angaba/` + `backend/home/angaba_urls.py` (self-contained CSS,
  no build step). LendPoint's `templates/public/` is unused.
- Mobile app: not started. It will be ported from LendPoint's `mobile/`.
