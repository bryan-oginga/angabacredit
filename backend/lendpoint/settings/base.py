import os
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv
from corsheaders.defaults import default_headers

from lendpoint.configs.jazmin_config import JAZZMIN_SETTINGS
from lendpoint.configs.cache_config import REDIS_URL, CACHES, SESSION_ENGINE, SESSION_CACHE_ALIAS, SESSION_COOKIE_AGE
from lendpoint.configs.logging_config import LOGGING

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent
ENV_DIR  = ROOT_DIR / "env"
ENV_TYPE = os.getenv("ENV_TYPE", "dev").lower()
dotenv_path = ENV_DIR / f".env.{ENV_TYPE}"

_IN_DOCKER = os.getenv("DJANGO_RUNNING_IN_DOCKER") == "true" or os.path.exists("/.dockerenv")

if dotenv_path.exists():
    # In Docker, compose's env_file has already put these variables in the
    # environment; the file itself stays 600 (owner only), which the
    # container's django user can't read. Skip it there rather than fail
    # (celery services don't set DJANGO_RUNNING_IN_DOCKER, hence /.dockerenv).
    if os.access(dotenv_path, os.R_OK):
        load_dotenv(dotenv_path)
    elif not _IN_DOCKER:
        raise PermissionError(f"Can't read environment file: {dotenv_path}")
else:
    raise FileNotFoundError(f"Missing environment file: {dotenv_path}")

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ValueError("DJANGO_SECRET_KEY environment variable is required")

DEBUG         = False
ALLOWED_HOSTS = []

# Platform-wide fallback timezone (public schema, tenants without a
# LocalizationSettings row yet). Per-tenant timezone is activated per-request
# by APITenantMiddleware from LocalizationSettings.timezone — this is just the
# default. Left unset, Django falls back to its own default ("America/Chicago"),
# which silently breaks every "today" boundary (__date lookups, dashboard
# stats) for tenants operating in East Africa.
TIME_ZONE = "Africa/Kampala"
USE_TZ    = True

# =================== DATABASE ====================
DATABASE_ROUTERS = ("django_tenants.routers.TenantSyncRouter",)

DATABASES = {
    "default": {
        "ENGINE":                    "django_tenants.postgresql_backend",
        "NAME":                      os.getenv("POSTGRES_DB"),
        "USER":                      os.getenv("POSTGRES_USER"),
        "PASSWORD":                  os.getenv("POSTGRES_PASSWORD"),
        "HOST":                      os.getenv("POSTGRES_HOST", "db"),
        "PORT":                      os.getenv("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE":              0,
        "DISABLE_SERVER_SIDE_CURSORS": True,
    }
}

# =================== APPS ====================
SHARED_APPS = [
    # ── Framework (must be first) ──────────────────────────────────────
    "django_tenants",

    # ── Core Django ────────────────────────────────────────────────────
    "django.contrib.contenttypes",
    "django.contrib.auth",

    # ── Your user model (before admin) ────────────────────────────────
    "accounts.apps.AccountsConfig",

    # ── Django contrib ─────────────────────────────────────────────────
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "jazzmin",
    "django.contrib.admin",

    # ── Third party ────────────────────────────────────────────────────
    "colorfield",
    "crispy_forms",
    "crispy_bootstrap5",
    "django_celery_results",
    "django_celery_beat",
    "corsheaders",
    # Was already a pinned dependency (requirements.txt) but never wired
    # into INSTALLED_APPS/AUTHENTICATION_BACKENDS/MIDDLEWARE — brute-force
    # lockout on /super-admin/ (Django admin — full platform CRUD, no
    # rate limiting, no lockout, email+password only) was completely
    # inert. Public-schema only: login-attempt tracking is meaningful
    # platform-wide, not per-tenant, and GlobalUser (what's actually being
    # authenticated) is itself a SHARED_APPS model.
    "axes",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "phonenumber_field",
    "django_filters",
    "drf_spectacular",
    "djoser",
    "cloudinary",
    "cloudinary_storage",
    "channels",

    # ── Platform apps (public schema only) ────────────────────────────
    "clients.apps.ClientsConfig",
    "super_admin.apps.SuperAdminConfig",
    "home.apps.HomeConfig",
    "billing.apps.BillingConfig",
    "invoicing.apps.InvoicingConfig",
    "subscriptions.apps.SubscriptionsConfig",
    "onboarding.apps.OnboardingConfig",
    "api.apps.ApiConfig",
    "system_configs.apps.SystemConfigsConfig",
    "health.apps.HealthConfig",
    "indexing.apps.IndexingConfig",
    "publicaudit.apps.PublicauditConfig",
    "blog.apps.BlogConfig",
    "refferal.apps.RefferalConfig",
    "communications.apps.CommunicationsConfig",
    "leads.apps.LeadsConfig",
]

TENANT_APPS = [
    # ── Core Django (each tenant gets its own tables) ──────────────────
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "jazzmin",
    "django.contrib.admin",


    # "accounts.apps.AccountsConfig",
    "rest_framework_simplejwt.token_blacklist",  # blacklist per tenant

    # ── Tenant apps ────────────────────────────────────────────────────
    "tenant_accounts.apps.TenantAccountsConfig",
    "notifications.apps.NotificationsConfig",
    "members.apps.MembersConfig",
    "loans.apps.LoansConfig",
    "finance.apps.FinanceConfig",
    "client_admin.apps.ClientAdminConfig",
    "staff.apps.StaffConfig",
    "dashboard.apps.DashboardConfig",
    "integrations.apps.IntegrationsConfig",
    "reports.apps.ReportsConfig",
    "expenses.apps.ExpensesConfig",
    "documents.apps.DocumentsConfig",
    # TODO(post-migration cleanup): remove these two once
    # savings/migrations/0003_delete_savings_models.py and
    # shares/migrations/0002_delete_share_models.py have been applied to
    # every tenant schema in production (migrate_schemas), and the
    # backend/savings/ and backend/shares/ app directories have been
    # deleted. Must stay in TENANT_APPS until then, or Django can't
    # discover those apps' migrations to apply them at all.
    "savings.apps.SavingsConfig",
    "shares.apps.SharesConfig",
    "tenantaudit.apps.TenantauditConfig",
    "analytics.apps.AnalyticsConfig",
    "settings.apps.SettingsConfig",
    "portal.apps.PortalConfig",
    "ussd.apps.UssdConfig",
    "automations.apps.AutomationsConfig",
    "insights.apps.InsightsConfig",
    "support.apps.SupportConfig",
    "branch.apps.BranchConfig",
    "legacy_import.apps.LegacyImportConfig",
    "partner_api.apps.PartnerApiConfig",
    "group_lending.apps.GroupLendingConfig",
    "banking.apps.BankingConfig",
    "crb.apps.CrbConfig",
    "commissions.apps.CommissionsConfig",
    "payroll.apps.PayrollConfig",
    # Angaba only: HR on the payroll's employees, and the owners (shares & dividends).
    "hrm.apps.HrmConfig",
    "shareholders.apps.ShareholdersConfig",
]

INSTALLED_APPS = list(SHARED_APPS) + [
    app for app in TENANT_APPS if app not in SHARED_APPS
]

ASGI_APPLICATION = "lendpoint.asgi.application"


CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [("redis", 6379)]},
    }
}
# =================== TEMPLATES ====================
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [ROOT_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "home.angaba_urls.angaba_site",
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "clients.context_processors.tenant_context",
                "home.markets.market",
            ],
        },
    },
]

# =================== MIDDLEWARE ====================
MIDDLEWARE = [
    # 0. Auto IP bans — before anything else does work for a banned IP.
    # See publicaudit/services/ip_ban.py.
    "lendpoint.middleware.ip_ban_middleware.IPBanMiddleware",

    # 1. Security
    "django.middleware.security.SecurityMiddleware",

    # 2. CORS — must be before any response is touched
    "corsheaders.middleware.CorsMiddleware",

    # 3. Common
    "django.middleware.common.CommonMiddleware",

    # 4. Sessions — schema-agnostic, safe before tenant resolution
    "django.contrib.sessions.middleware.SessionMiddleware",

    # 5. ✅ Tenant — sets search_path BEFORE auth runs
    "lendpoint.middleware.tenant_api_middleware.APITenantMiddleware",

    # 6. ✅ Auth — runs AFTER schema is set, queries correct user table
    "django.contrib.auth.middleware.AuthenticationMiddleware",

    # 7. Tenant not found
    "lendpoint.middleware.tenant_not_found.TenantNotFoundRedirectMiddleware",

    # 8. Audit — user + tenant both resolved by this point
    "lendpoint.middleware.request_audit_middleware.RequestAuditMiddleware",
    # Activity log — lets model signals see who's acting (tenantaudit.activity)
    "tenantaudit.activity.ActivityContextMiddleware",

    # 9. Messages
    "django.contrib.messages.middleware.MessageMiddleware",

    # 10. Clickjacking
    "django.middleware.clickjacking.XFrameOptionsMiddleware",

    # 11. Axes — brute-force lockout. Last, per django-axes docs: it needs
    # to run after authentication has been attempted so it can inspect
    # the outcome and override the response with a lockout (429) when
    # the failure threshold has been hit.
    "axes.middleware.AxesMiddleware",
]


# =================== CORS ====================
CORS_ALLOWED_ORIGINS        = []
CORS_ALLOWED_ORIGIN_REGEXES = []
CORS_ALLOW_CREDENTIALS      = True

CORS_ALLOW_HEADERS = list(default_headers) + [
    "authorization",
    "x-tenant",
    "content-type",
    "accept",
    "origin",
    "user-agent",
    "x-csrftoken",
    "x-requested-with",
]

CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
# Lets the frontend read the download filename on file responses (PDF reports).
CORS_EXPOSE_HEADERS = ["Content-Disposition"]
CORS_PREFLIGHT_MAX_AGE = 3600

# =================== AUTH ====================
AUTH_USER_MODEL = "accounts.GlobalUser"

# Schema is set by middleware before authenticate() runs.
# PINOrPasswordBackend (a ModelBackend subclass) handles email+password and
# phone+PIN with tenant-scoped lookups. It is the only entry: a plain
# ModelBackend fallback would do an unscoped global email lookup and could
# authenticate against a different tenant's matching email/password.
#
# AxesStandaloneBackend MUST be first — it doesn't authenticate anyone
# itself (see its own docstring), it just blocks the attempt outright
# with AxesBackendPermissionDenied when the caller is already locked out,
# before PINOrPasswordBackend ever runs. Covers both /super-admin/'s
# Django-admin login (AuthenticationForm) and the DRF login flow (any
# serializer that calls authenticate() with request= already, which is
# all Axes needs).
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "lendpoint.backends.pin_password_backend.PINOrPasswordBackend",
]

# =================== AXES (brute-force lockout) ====================
# Locks by (username, ip_address) combo, not username alone — an attacker
# spamming bad passwords for a real admin's email from one IP gets
# blocked, but that admin logging in from their own normal IP is
# unaffected (locking by username alone would let an attacker force-lock
# a legitimate admin out just by knowing their email).
# Axes' default username lookup only matches ONE of this app's two login
# call sites (AuthenticationForm passes "username" literally; SimpleJWT
# passes the credential under USERNAME_FIELD i.e. "email") — see
# lendpoint/backends/axes_username.py for why a plain AXES_USERNAME_FORM_FIELD
# isn't enough to cover both.
AXES_USERNAME_CALLABLE = "lendpoint.backends.axes_username.get_axes_username"
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(hours=1)
AXES_RESET_ON_SUCCESS = True
# Shown on the login form once paused. A password reset lifts the pause at
# once (accounts.services.lockout), so say so — people otherwise kept
# retrying the right password for the rest of the hour (2026-12-06).
AXES_COOLOFF_MESSAGE = (
    "Too many wrong tries, so this login is paused for an hour. "
    "To get back in now, tap \"Forgot password\" and set a new password."
)
# The real client IP from nginx's X-Real-IP — without this Axes tracks every
# failure as nginx's own container IP (172.20.0.x), turning the
# (username, ip) lock into a username-only lock for everyone. The old
# AXES_IPWARE_PROXY_COUNT setting did nothing: python-ipware isn't
# installed. See lendpoint/common/client_ip.py.
AXES_CLIENT_IP_CALLABLE = "lendpoint.common.client_ip.get_client_ip"

# =================== DRF ====================
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.tenant_jwt.TenantJWTAuthentication",  # 🔥 changed
    ],
    "EXCEPTION_HANDLER": "lendpoint.common.api_errors.handler",
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "200/hour",
        "user": "2000/hour",
        "onboarding": "10/hour",
        # Each onboarding view sets its own throttle_scope (not "onboarding")
        # — ScopedRateThrottle looks up the rate by that exact scope name, so
        # each one needs its own key here or the scope silently falls through
        # to no rate limit at all.
        "signup": "10/hour",
        # lendpoint.common.abuse_guard — limits rotating addresses can't dodge
        # (2026-12-03: one script on two IPs in 102.129.182.0/24 opened 7 trials).
        "public_member_registration_subnet": "10/hour",
        "public_member_registration_tenant": "30/hour",
        "set_password": "10/hour",
        "verify_email": "10/hour",
        "wizard": "10/hour",
        # Tighter tier for staff bulk-write actions (loan approve/disburse,
        # member add/edit) — a compromised staff credential should burn out
        # fast, not share the generic 1000/hour "user" ceiling that's sized
        # for ordinary member browsing. SECURITY_AUDIT.md #9.
        "staff_write": "100/hour",
        # Access-token refresh: no user on the request, so without its own scope it fell under
        # "anon" (100/hour per IP), shared by everyone in an office — and a refused refresh
        # signed them out.
        "token_refresh": "1200/hour",
        # Second-factor code confirmation for admin/staff login — defense
        # in depth alongside LoginOTPService's own 5-attempt cap per code.
        "login_otp_confirm": "20/hour",
        # Public, unauthenticated, takes an arbitrary email — same abuse
        # profile as signup/verify_email (spam a real user's inbox, or
        # probe which emails exist via response timing).
        "password_reset_request": "10/hour",
        "password_reset_confirm": "20/hour",
        # Public web signup form (/register) — per IP.
        "public_member_registration": "10/hour",
        # Mobile app: phone/email + password login with no subdomain
        # (accounts.api.views.identity_login) — searches every tenant, so
        # it gets the same tight per-IP ceiling as signup.
        "identity_login": "10/hour",
        # Mobile app PIN sign-in (accounts.services.pin_login_service).
        # Sending a code costs an SMS — tight; the code check is bounded by
        # the code's own 5 tries; the everyday PIN sign-in is looser because
        # mobile networks put many clients behind one IP, and the PIN itself
        # locks after 3 wrong tries.
        "pin_login_start": "10/hour",
        "pin_login_verify": "30/hour",
        "pin_login": "60/hour",
        # Mobile app: self-service "delete my account" (password re-entry).
        "delete_account": "10/hour",
        # Mobile app: member-initiated M-Pesa STK push toward their own loan.
        # Each call rings the member's phone — keep spam/abuse bounded.
        "loan_repayment_request": "20/hour",
        # Staff sending M-Pesa prompts to borrowers from the loan page.
        "staff_stk_push": "120/hour",
    },
}

# =================== JWT ====================
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME":    timedelta(hours=1),
    "REFRESH_TOKEN_LIFETIME":   timedelta(days=7),
    "ROTATE_REFRESH_TOKENS":    True,
    "UPDATE_LAST_LOGIN":        True,
    "BLACKLIST_AFTER_ROTATION": True,
    "USER_ID_FIELD":            "id",
    "USER_ID_CLAIM":            "user_id",
    # Token validation calls User.objects.get(id=...) against
    # current schema — works automatically after middleware sets schema
}

# =================== TENANTS ====================
TENANT_MODEL        = "clients.Client"
TENANT_DOMAIN_MODEL = "clients.Domain"
PUBLIC_SCHEMA_NAME  = "public"
ROOT_URLCONF        = "lendpoint.tenant_urls"
PUBLIC_SCHEMA_URLCONF  = "lendpoint.public_urls"
TENANT_SCHEMA_URLCONF  = "lendpoint.tenant_urls"
SHOW_PUBLIC_IF_NO_TENANT_FOUND = True

# =================== PASSWORD VALIDATION ====================
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# =================== CONFIGS ====================
JAZZMIN_SETTINGS   = JAZZMIN_SETTINGS
REDIS_URL          = REDIS_URL
CACHES             = CACHES
SESSION_ENGINE     = SESSION_ENGINE
SESSION_CACHE_ALIAS = SESSION_CACHE_ALIAS
SESSION_COOKIE_AGE = SESSION_COOKIE_AGE
LOGGING            = LOGGING

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# =================== CELERY ====================
from kombu import Queue

CELERY_BROKER_URL                    = os.getenv("CELERY_BROKER_URL")
CELERY_RESULT_BACKEND                = os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/0")
CELERY_TASK_TRACK_STARTED            = True
CELERY_TASK_TIME_LIMIT               = 30 * 60
CELERY_TASK_SOFT_TIME_LIMIT          = 25 * 60
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TIMEZONE                      = "Africa/Nairobi"
CELERY_ENABLE_UTC                    = False

# ── Priority queues ───────────────────────────────────────────────────────────
# Three queues prevent background work from starving disbursements/payments.
# A dedicated critical-only worker (lendpoint_celery_critical) in docker-compose
# guarantees those tasks are never queued behind slow background jobs.
CELERY_TASK_QUEUES = (
    Queue("critical"),    # disbursements, M-Pesa callbacks, STK push, repayment recording
    Queue("default"),     # overdue marking, penalties, reminders, billing
    Queue("background"),  # recalculation, PDF generation
    Queue("insights"),    # AI statement analysis — isolated: large PDFs can spike memory
                           # and must never share a container with critical/default work.
)
CELERY_TASK_DEFAULT_QUEUE = "default"

CELERY_TASK_ROUTES = {
    # ── CRITICAL: loan disbursements, M-Pesa callbacks, payment recording ──────
    "loan_disbursement_task":                                              {"queue": "critical"},
    "loans.tasks.disbursement_notification.send_disbursement_sms_task":   {"queue": "critical"},
    "loans.tasks.loan_completion_notification.send_loan_completion_notification_task": {"queue": "critical"},
    "ussd.tasks.initiate_stk_repayment":                                   {"queue": "critical"},
    "ussd.tasks.process_stk_repayment":                                    {"queue": "critical"},
    "ussd.tasks.record_loan_repayment":                                    {"queue": "critical"},
    "ussd.tasks.record_loan_application":                                  {"queue": "critical"},
    "ussd.tasks.process_member_registration":                              {"queue": "critical"},
    "ussd.tasks.send_member_registration_sms":                             {"queue": "critical"},
    "members.tasks.activation_notification.send_activation_notifications": {"queue": "critical"},
    "onboarding.tasks.create_client_schema":                               {"queue": "critical"},
    "onboarding.tasks.create_business_admin":                              {"queue": "critical"},
    "onboarding.tasks.create_trial_subscription":                          {"queue": "critical"},
    "onboarding.tasks.client_reg_notification.send_client_registration_notification": {"queue": "critical"},
    # ── DEFAULT: scheduled daily/weekly/monthly operational tasks ──────────────
    "loans.tasks.mark_overdue.mark_overdue_loans_task":                    {"queue": "default"},
    "loans.tasks.penalties.recalculate_loan_penalties":                    {"queue": "default"},
    "loans.tasks.maturity.run_maturity_actions":                           {"queue": "default"},
    "loans.tasks.guarantor_recovery.run_guarantor_recovery":               {"queue": "default"},
    "reports.send_daily_summaries":                                        {"queue": "default"},
    "loans.tasks.repayment_reminders.send_loan_repayment_reminders":       {"queue": "default"},
    "clients.auto_suspend_expired_trials":                                 {"queue": "default"},
    "clients.auto_suspend_non_paying":                                     {"queue": "default"},
    "clients.send_overdue_final_notice":                                   {"queue": "default"},
    "clients.dormant_reengagement":                                        {"queue": "default"},
    "invoicing.tasks.create_invoice":                                      {"queue": "default"},
    "invoicing.tasks.send_invoice_notification":                           {"queue": "default"},
    "system_configs.tasks.scheduler_heartbeat":                            {"queue": "default"},
    "ussd.tasks.generate_mini_statement":                                  {"queue": "default"},
    # ── BILLING: subscription payment callbacks and reminders ───────────────────
    "billing.tasks.send_billing_reminder":                                 {"queue": "default"},
    "billing.tasks.generate_upcoming_invoices":                            {"queue": "default"},
    # ── BACKGROUND: expensive recalculation, PDF generation, AI analysis ───────
    "loans.tasks.recalculate_loans":                                       {"queue": "background"},
    "invoicing.tasks.generate_invoice_pdf_task":                           {"queue": "background"},
    "insights.tasks.analyse_statement.analyse_statement":                  {"queue": "insights"},
    "clients.tasks.drop_tenant_schema.drop_tenant_schema":                 {"queue": "background"},
    "clients.cleanup_orphaned_pending_tenants":                            {"queue": "background"},
    "clients.reprovision_stuck_tenants":                                   {"queue": "critical"},
}

from celery.schedules import crontab
# Angaba is one organisation on an Enterprise contract: LendPoint's SaaS
# billing jobs (trial expiry/reminders, overdue flagging and notices,
# non-payment suspension, platform invoices and SMS billing, scheduled plan
# changes, Paystack sweeps, dormant-tenant sales emails, orphaned-signup
# cleanup) are left out of the schedule.
CELERY_BEAT_SCHEDULE = {
    # Every 2 min — settle STK repayments whose callback is late/lost (credit
    # query-confirmed payments, mark failures). integrations/tasks/stk_sweep.py
    "sweep-pending-stk-repayments": {
        "task": "integrations.sweep_pending_stk_repayments",
        "schedule": 120.0,
    },
    # Every 15 min — recent M-Pesa payments that reached neither a loan nor
    # Reconciliation (callback died half-way) → Unmatched payments. finance/tasks.py
    # Every 15 min — Paystack subscription checkouts still "Processing":
    # verify with Paystack, apply payments whose webhook was lost, close
    # abandoned ones. billing/tasks.py sweep_pending_paystack
    # Kopo Kopo (integrations/tasks/kopokopo.py): payouts whose result
    # callback hasn't come, and a 48-hour replay of till payments in case a
    # webhook was missed (both idempotent).
    "kopokopo-sweep-payouts": {
        "task": "integrations.kopokopo_sweep_payouts",
        "schedule": 600.0,
    },
    "kopokopo-poll-payments": {
        "task": "integrations.kopokopo_poll_payments",
        "schedule": 6 * 3600.0,
    },
    # Every 5 min — banks with no push notification (Absa): read new credits
    # from the statement API; each connection has its own interval. Also settles
    # open MTN MoMo payment prompts and payouts from MTN's status API. banking/tasks.py
    "poll-bank-collections": {
        "task": "banking.poll_bank_collections",
        "schedule": 300.0,
    },
    "sync-unmatched-payments": {
        "task": "finance.sync_unmatched_payments",
        "schedule": 900.0,
    },
    # Run at 01:00 EAT every day — suspend trial clients whose trial_ends_at has passed
    # Per-client feature overrides past their end date go back to the plan.
    "expire-feature-overrides": {
        "task": "clients.expire_feature_overrides",
        "schedule": crontab(hour=0, minute=15),
    },
    # Sundays 22:00 EAT — one SMS summing up the week's IP bans (scanner bans
    # don't SMS individually). publicaudit/tasks.py
    "weekly-ip-ban-summary": {
        "task": "publicaudit.weekly_ban_summary",
        "schedule": crontab(hour=22, minute=0, day_of_week=0),
    },
    "prune-delivery-log": {
        "task": "publicaudit.prune_delivery_log",
        "schedule": crontab(hour=3, minute=30),
    },
    # Run at 00:30 EAT every day — start a 3-day grace period for paid subscriptions
    # whose next_billing_date passed with no payment, and notify the client
    # Run at 02:00 EAT every day — suspend non-paying clients past their grace period
    # Sundays 03:00 EAT — drop request-log page views older than 90 days
    # (logins, failures and data changes are kept; see tenantaudit.tasks)
    "prune-page-view-logs": {
        "task": "tenantaudit.tasks.prune_page_view_logs",
        "schedule": crontab(hour=3, minute=0, day_of_week=0),
    },
    # Run at 07:00 EAT every day — mark overdue loans across all tenants
    "mark-overdue-loans-daily": {
        "task": "loans.tasks.mark_overdue.mark_overdue_loans_task",
        "schedule": crontab(hour=7, minute=0),
    },
    # Run at 08:00 EAT every day — apply 5% penalty to overdue unpaid installments
    "apply-loan-penalties-daily": {
        "task": "loans.tasks.penalties.recalculate_loan_penalties",
        "schedule": crontab(hour=8, minute=0),
    },
    # Run at 08:30 EAT every day, after penalties — each product's at-maturity
    # action (flag / penalty / rollover / rollover + penalty / write-off).
    "run-maturity-actions-daily": {
        "task": "loans.tasks.maturity.run_maturity_actions",
        "schedule": crontab(hour=8, minute=30),
    },
    # Run at 08:45 EAT every day, after penalties and maturity actions — pay
    # installments in default from guarantors' accounts (tenants that switch it on).
    "run-guarantor-recovery-daily": {
        "task": "loans.tasks.guarantor_recovery.run_guarantor_recovery",
        "schedule": crontab(hour=8, minute=45),
    },
    # Every hour at :05 — each tenant's daily summary email, at the hour it chose.
    "send-daily-summaries": {
        "task": "reports.send_daily_summaries",
        "schedule": crontab(minute=5),
    },
    # Run at 09:00 EAT every day — send repayment reminders (due today and in 2 days)
    "send-repayment-reminders-daily": {
        "task": "loans.tasks.repayment_reminders.send_loan_repayment_reminders",
        "schedule": crontab(hour=9, minute=0),
    },
    # Every 15 minutes — re-queue provisioning for PENDING/CREATING tenants stuck
    # because the broker was unavailable at signup time or the worker died mid-run
    "reprovision-stuck-tenants": {
        "task": "clients.reprovision_stuck_tenants",
        "schedule": crontab(minute="*/15"),
    },
    # Run at 06:00 EAT on the 1st of every month — email+SMS each active loan
    # officer a summary of the collection month that just closed (target vs
    # collected vs pending).
    "send-collection-month-end-summary": {
        "task": "staff.tasks.collection_month_end_summary.send_collection_month_end_summary_task",
        "schedule": crontab(hour=6, minute=0, day_of_month=1),
    },
}

# =================== BRILIO / INTOUCH VAS USSD ====================
# Shared secret Brilio's USSD gateway sends in the `Authentication` header
# on every relayed request (see ussd.views.ussd_intouch_session_view) —
# must match whatever Brilio configured for this tenant's UssdMenu record.
INTOUCH_USSD_CALLBACK_SECRET = os.getenv("INTOUCH_USSD_CALLBACK_SECRET", "")

# =================== METROPOL CRB ====================
# Base URL (host:port/version) per environment. Metropol's guide leaves the
# port and version to them; blank keeps the defaults in crb.providers.metropol.
# Lenders' API keys live on their CRBConnection, never here.
METROPOL_SANDBOX_URL = os.getenv("METROPOL_SANDBOX_URL", "")
METROPOL_LIVE_URL    = os.getenv("METROPOL_LIVE_URL", "")

# =================== CLAUDE AI ====================
ANTHROPIC_API_KEY         = os.getenv("ANTHROPIC_API_KEY")
CLAUDE_INSIGHTS_MODEL     = os.getenv("CLAUDE_INSIGHTS_MODEL", "claude-sonnet-4-6")

# =================== CLOUDINARY ====================
CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME")
CLOUDINARY_API_KEY    = os.getenv("CLOUDINARY_API_KEY")
CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET")
CLOUDINARY_FOLDER_PREFIX = os.getenv("CLOUDINARY_FOLDER_PREFIX", "angaba/dev")

if not all([CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET]):
    raise ValueError("Cloudinary env vars are missing!")

CLOUDINARY_STORAGE = {
    "CLOUD_NAME": CLOUDINARY_CLOUD_NAME,
    "API_KEY":    CLOUDINARY_API_KEY,
    "API_SECRET": CLOUDINARY_API_SECRET,
}

# CloudinaryField URLs come out as http:// unless secure is set on the global
# cloudinary config (cloudinary_storage only sets it once its storage module
# happens to be imported). http:// images on an https page are mixed content.
import cloudinary  # noqa: E402

cloudinary.config(
    cloud_name=CLOUDINARY_CLOUD_NAME,
    api_key=CLOUDINARY_API_KEY,
    api_secret=CLOUDINARY_API_SECRET,
    secure=True,
)

# CUSTOM STORAGE BACKEND
STORAGES = {
    "default": {
        "BACKEND": "cloudinary_storage.storage.MediaCloudinaryStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

# =================== STATIC & MEDIA ====================
STATIC_URL       = "/static/"
STATIC_ROOT      = BASE_DIR / "static_collected"
STATICFILES_DIRS = [ROOT_DIR / "staticfiles"]
MEDIA_URL        = "/media/"
MEDIA_ROOT       = BASE_DIR / "media"
STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"

# =================== PLATFORM ====================
BASE_DOMAIN       = os.getenv("BASE_DOMAIN", "angabalokolumcredit.com")
# Angaba is one organisation: its workspace schema (see `manage.py setup_angaba`).
SINGLE_TENANT_SCHEMA = os.getenv("SINGLE_TENANT_SCHEMA", "angaba")
SITE_URL          = os.getenv("SITE_URL")
# Angaba's address, verified in Brevo: the sender of every email and the contact shown publicly.
SUPPORT_EMAIL     = os.getenv("SUPPORT_EMAIL", f"support@{BASE_DOMAIN}")
SUPPORT_PHONE     = os.getenv("SUPPORT_PHONE", "")
PLATFORM_NAME     = os.getenv("PLATFORM_NAME", "Angaba Credit")

# =================== INDEXNOW ====================
# Tells Bing (and other IndexNow engines) about new/updated public pages straight
# away. The key is public by design: it is served at /<key>.txt to prove ownership.
INDEXNOW_KEY      = os.getenv("INDEXNOW_KEY", "a1f47c66a974bff9c2c14d6711e7a4da")
INDEXNOW_HOST     = os.getenv("INDEXNOW_HOST", "")
INDEXNOW_ENABLED  = os.getenv("INDEXNOW_ENABLED", "true" if ENV_TYPE == "prod" else "false").lower() == "true"

# =================== PLATFORM M-PESA (billing) ====================
# Lendpoint's own Safaricom credentials for collecting subscription payments
# from Kenyan lenders (STK prompt). Lenders outside Kenya pay by Paystack.
# Paybill: 1527697 — account reference = client.account_number
PLATFORM_MPESA_CONSUMER_KEY    = os.getenv("PLATFORM_MPESA_CONSUMER_KEY", "")
PLATFORM_MPESA_CONSUMER_SECRET = os.getenv("PLATFORM_MPESA_CONSUMER_SECRET", "")
PLATFORM_MPESA_PASSKEY         = os.getenv("PLATFORM_MPESA_PASSKEY", "")
PLATFORM_MPESA_SHORTCODE       = os.getenv("PLATFORM_MPESA_SHORTCODE", "1527697")
PLATFORM_MPESA_BASE_URL        = os.getenv("PLATFORM_MPESA_BASE_URL", "https://api.safaricom.co.ke")
# The paybill is shared with Brilio's bulk portal, which owns its C2B URL and
# forwards paybill payments for LendPoint account numbers (ACC123X) to
# /integrations/billing-mpesa/c2b/, signed with this shared secret.
PLATFORM_C2B_FORWARD_SECRET    = os.getenv("PLATFORM_C2B_FORWARD_SECRET", "")

# =================== PLATFORM PAYSTACK (billing) ====================
# Card + mobile money (M-Pesa) payments for subscription billing, via
# whatever channels are enabled on the live Paystack dashboard — this
# service doesn't restrict `channels` in the initialize call.
PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY", "")
PAYSTACK_PUBLIC_KEY = os.getenv("PAYSTACK_PUBLIC_KEY", "")
PAYSTACK_BASE_URL   = os.getenv("PAYSTACK_BASE_URL", "https://api.paystack.co")

SLACK_SUPPORT_WEBHOOK_URL = os.getenv("SLACK_SUPPORT_WEBHOOK_URL")

EMAIL_BACKEND      = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST         = os.getenv("EMAIL_HOST")
EMAIL_PORT         = int(os.getenv("EMAIL_PORT", 587))
EMAIL_USE_TLS      = os.getenv("EMAIL_USE_TLS", "True") == "True"
EMAIL_HOST_USER    = os.getenv("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", SUPPORT_EMAIL)
EMAIL_TIMEOUT      = 20
BREVO_API_KEY      = os.getenv("BREVO_API_KEY")

# Empty when unset (local dev): the platform SMS account then counts as not
# configured and dev prints the message to the log instead of posting to a
# placeholder URL and crashing.
SMS_API_URL      = os.getenv("SMS_API_URL", "")
SMS_API_KEY      = os.getenv("SMS_API_KEY", "")
SMS_API_USERNAME = os.getenv("SMS_API_USERNAME", "")
SMS_SENDER_NAME  = os.getenv("SMS_SENDER_NAME", "BRILIOTECH")

# Staff working hours (TenantUser.shift_*). Off under `manage.py test`, so the
# suite doesn't depend on the clock; the working-hours tests switch it on.
import sys as _sys
STAFF_WORKING_HOURS_ENFORCED = not (len(_sys.argv) > 1 and _sys.argv[1] == "test")
SMS_PROVIDER_NAME = os.getenv("SMS_PROVIDER_NAME", "intouchvas")
# Caps on SMS units a tenant sends on LendPoint's own SMS account (tenants
# with their own gateway are never capped) — clients.services.platform_sms.
# Override per client from the admin panel (Client.platform_sms_limit).
PLATFORM_SMS_TRIAL_LIMIT = int(os.getenv("PLATFORM_SMS_TRIAL_LIMIT", "50"))      # whole trial
PLATFORM_SMS_MONTHLY_LIMIT = int(os.getenv("PLATFORM_SMS_MONTHLY_LIMIT", "500"))  # per month once paying
PLATFORM_SMS_RATE = os.getenv("PLATFORM_SMS_RATE", "0.70")  # KES per SMS billed to paying clients (billing.sms_billing)

FIELD_ENCRYPTION_KEY = os.getenv("FIELD_ENCRYPTION_KEY")
if not FIELD_ENCRYPTION_KEY:
    raise ValueError("FIELD_ENCRYPTION_KEY environment variable is required")

# =================== M-PESA CALLBACKS ====================
# Domain Safaricom calls back (STK/C2B/B2C). Override only for local testing
# through a tunnel, e.g. MPESA_CALLBACK_DOMAIN=abc.trycloudflare.com
MPESA_CALLBACK_DOMAIN = os.getenv("MPESA_CALLBACK_DOMAIN", f"api.{BASE_DOMAIN}")

# C2B confirmations from outside Safaricom's callback ranges are saved but
# never credited (integrations/views/c2b_callback.py). Set
# MPESA_ENFORCE_CALLBACK_IPS=0 only for sandbox testing through a tunnel,
# where callbacks may arrive from other Safaricom hosts.
MPESA_ENFORCE_CALLBACK_IPS = os.getenv("MPESA_ENFORCE_CALLBACK_IPS", "1") != "0"

# =================== AUTO IP BANS ====================
# publicaudit/services/ip_ban.py. Extra never-ban addresses go in the
# IP_BAN_ALLOWLIST env var (comma-separated, CIDR ok).
IP_BAN_SCANNER_DAYS = int(os.getenv("IP_BAN_SCANNER_DAYS", "14"))     # probing /.env, .php, .git…
IP_BAN_ABUSE_DAYS = int(os.getenv("IP_BAN_ABUSE_DAYS", "3"))          # lockouts / username spray
IP_BAN_LOCKOUT_LIMIT = int(os.getenv("IP_BAN_LOCKOUT_LIMIT", "2"))    # axes lockouts in 24h
IP_BAN_SPRAY_USERNAMES = int(os.getenv("IP_BAN_SPRAY_USERNAMES", "6"))  # distinct emails in 1h

# Every upload passes the dangerous-file filter first (scripts, web pages,
# executables — see lendpoint/common/upload_guard.py), then Django's defaults.
FILE_UPLOAD_HANDLERS = [
    "lendpoint.common.upload_guard.BlockDangerousUploadsHandler",
    "django.core.files.uploadhandler.MemoryFileUploadHandler",
    "django.core.files.uploadhandler.TemporaryFileUploadHandler",
]
