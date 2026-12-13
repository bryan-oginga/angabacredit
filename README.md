# Angaba Credit

Loan management for **Angaba Credit** (Uganda): an Enterprise deployment of the
LendPoint engine on Angaba's own domain and server.

| Host | What | Code |
|---|---|---|
| `<domain>` (`www` redirects here) | Landing site (Django HTML templates) | `backend/templates/angaba/`, `backend/home/angaba_urls.py` |
| `admin.<domain>` | Staff portal (React) | `frontend/tenant/` |
| `clients.<domain>` | Client portal: the same React app; login routes by role | `frontend/tenant/` |
| `api.<domain>` | REST API, M-Pesa/USSD callbacks | `backend/` |

The domain is set in one place per layer: `BASE_DOMAIN` (backend env), `VITE_BACKEND_API_URL`
(`frontend/tenant/.env.production`), and `angabalokolumcredit.com` in `nginx/conf.d/default.conf`.
Replace all three if Angaba's domain is different.

## How it relates to LendPoint

Forked from the LendPoint repo (master @ `781260fe`, 2026-12-13). The Python package is still
called `lendpoint` on purpose: it is the engine, and keeping the names makes it easy to bring
LendPoint fixes across (`git diff` between the repos, or cherry-pick by path).

What is different from LendPoint:

- **One organisation.** The multi-tenant machinery (django-tenants) is kept, with exactly one
  workspace: schema `angaba` (`SINGLE_TENANT_SCHEMA`), subdomain `admin` (staff links), plus `clients.<domain>` for clients. The portal always sends
  `X-Tenant: angaba` in production (`frontend/tenant/src/utils/tenant.js`), and `admin.`/`clients.<domain>` map
  to it in the API and WebSocket middleware.
- **No SaaS lifecycle.** No self-serve signup, super-admin API, blog or leads API (`backend/api/urls.py`);
  no trial/non-payment suspension, platform invoicing or sales-email beat jobs (`CELERY_BEAT_SCHEDULE`);
  no Billing link in the portal. The workspace sits on Enterprise with no billing date.
- **Own landing site** in place of LendPoint's marketing pages: the MetroBank HTML template
  (`backend/templates/angaba/`, assets in `backend/staticfiles/angaba/`).
- **No platform admin app** (`frontend/admin`) and no LendPoint `frontend/landing`. Operations are
  `manage.py` commands over SSH.
- **Mobile app:** not yet. It will start from LendPoint's `mobile/` template.

## Local development

```bash
cp backend/env.example backend/env/.env.dev        # set ENV_TYPE=dev, DJANGO_SETTINGS_MODULE=lendpoint.settings.dev
docker compose -f local.yml up -d --build
docker compose -f local.yml exec web python manage.py migrate_schemas --shared
docker compose -f local.yml exec web python manage.py setup_angaba \
    --admin-phone +256700000000 --admin-email you@example.com

cd frontend/tenant && npm install && npm run dev  # http://localhost:5173, tenant from VITE_TENANT_SCHEMA
```

The landing page is served by Django at http://localhost:8000/.

## Deploy (first time)

1. **Server**: Ubuntu with Docker. Clone to `/home/brian/angabacredit`. Add a swapfile on small droplets.
2. **DNS** (Namecheap → Advanced DNS, keep "Namecheap BasicDNS"): A records for `@`, `www`, `api`, `admin`, `clients` → server IP.
3. **Env**: `cp backend/env.example backend/env/.env.prod` and fill it (fresh secrets). Put
   `RABBITMQ_USER`/`RABBITMQ_PASS` in a root `.env` for docker compose too.
4. **Certificate** (HTTP-01, DNS stays at Namecheap). Once DNS points at the server, and before
   nginx first starts (port 80 must be free):
   ```bash
   docker run --rm -p 80:80 -v ./nginx/certs:/etc/letsencrypt certbot/certbot certonly --standalone \
     --cert-name angabalokolumcredit.com -m <email> --agree-tos -n \
     -d angabalokolumcredit.com -d www.angabalokolumcredit.com \
     -d api.angabalokolumcredit.com -d admin.angabalokolumcredit.com -d clients.angabalokolumcredit.com
   ```
   The `certbot` service renews it through nginx from then on.
5. **Start**: `make up`, then `make migrate-shared` and
   `docker compose -p angaba exec web python manage.py setup_angaba --admin-phone … --admin-email …`.
6. **CI**: `.github/workflows/deploy.yml` builds images on GitHub and deploys on push to `master`.
   Set repo secrets `DROPLET_HOST`, `DROPLET_USER`, `DROPLET_SSH_KEY` first.

## In the portal, after setup

Organization settings: country Uganda, currency UGX, timezone, logo, SMS sender. Payroll uses the
Uganda statutory preset. Mobile money: configure Angaba's own provider under Integrations.
