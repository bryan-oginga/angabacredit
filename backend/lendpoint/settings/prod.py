from .base import *
import os
import re

# DEBUG intentionally not set here — inherits base.py's DEBUG = False.
# This module was overriding it to True, which renders Django's full debug
# page (source, local variables, and a dump of settings — SECRET_KEY,
# FIELD_ENCRYPTION_KEY, DB credentials, Paystack/Brevo/SMS keys) to whoever
# triggers any unhandled exception on the live production API.

# --------------------------------------------------
# Hosts — Angaba runs on its own domain (single organisation).
# SITE_DOMAIN is the bare domain; the landing site is served on it, staff
# on admin.<domain>, clients on clients.<domain>, the API on api.<domain>.
# --------------------------------------------------
SITE_DOMAIN = os.getenv("SITE_DOMAIN", BASE_DOMAIN)
_DOT_DOMAIN = "." + SITE_DOMAIN
_DOMAIN_RE = re.escape(SITE_DOMAIN)

ALLOWED_HOSTS = [
    _DOT_DOMAIN,           # the domain and all subdomains
    "localhost",
    "127.0.0.1",
]

DROPLET_IP = os.getenv("DROPLET_IP")
if DROPLET_IP:
    ALLOWED_HOSTS.append(DROPLET_IP)

# --------------------------------------------------
# CORS
# --------------------------------------------------
CORS_ALLOWED_ORIGINS = [
    f"https://{SITE_DOMAIN}",
    f"https://www.{SITE_DOMAIN}",
]

CORS_ALLOWED_ORIGIN_REGEXES = [
    rf"^https://[\w-]+\.{_DOMAIN_RE}$",
]

CORS_ALLOW_CREDENTIALS = True

# --------------------------------------------------
# CSRF
# --------------------------------------------------
CSRF_TRUSTED_ORIGINS = [
    f"https://{SITE_DOMAIN}",
    f"https://www.{SITE_DOMAIN}",
    f"https://api.{SITE_DOMAIN}",
    f"https://*.{SITE_DOMAIN}",
]

# --------------------------------------------------
# Cookies & Sessions
# --------------------------------------------------
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

SESSION_COOKIE_DOMAIN = _DOT_DOMAIN
CSRF_COOKIE_DOMAIN = _DOT_DOMAIN

SESSION_COOKIE_SAMESITE = "None"
CSRF_COOKIE_SAMESITE = "None"

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False  # required if frontend reads CSRF token

SESSION_COOKIE_NAME = "angaba_sessionid"
CSRF_COOKIE_NAME = "angaba_csrftoken"

# --------------------------------------------------
# Security
# --------------------------------------------------
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

X_FRAME_OPTIONS = "DENY"

# --------------------------------------------------
# Static files
# --------------------------------------------------
STATICFILES_STORAGE = (
    "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"
)

# --------------------------------------------------
# Database
# --------------------------------------------------
DATABASES["default"].update({
    # 0, not persistent: django-tenants sets the active schema via
    # connection.set_tenant(), which mutates this shared connection's
    # search_path. Under Daphne, that same call also runs for every
    # WebSocket auth handshake (see JWTTenantWebsocketMiddleware) on the
    # same thread_sensitive executor. A persistent connection let one
    # tenant's schema leak into another's query (cross-tenant data
    # returned). Closing the connection every call removes the shared
    # state that made the leak possible.
    "CONN_MAX_AGE": 0,
    "OPTIONS": {
        "connect_timeout": 10,
        "options": "-c statement_timeout=30000",
    },
})

# --------------------------------------------------
# Cache (Redis)
# --------------------------------------------------
# prod.py - update CACHES
CACHES["default"]["OPTIONS"] = {
    "CLIENT_CLASS": "django_redis.client.DefaultClient",
    "SOCKET_CONNECT_TIMEOUT": 5,
    "SOCKET_TIMEOUT": 5,
    # ← Remove IGNORE_EXCEPTIONS so failures are visible
    "CONNECTION_POOL_KWARGS": {
        "max_connections": 50,
        "retry_on_timeout": True,
    },
}

# --------------------------------------------------
# Django REST Framework
# --------------------------------------------------
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = (
    "rest_framework.renderers.JSONRenderer",
)

REST_FRAMEWORK.update({
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ),
    # nginx is the only proxy and appends the real client address to
    # X-Forwarded-For. Without this DRF keyed every per-IP throttle on the
    # WHOLE header — whose first entries the caller writes — so sending a
    # random X-Forwarded-For with each request got a fresh rate-limit bucket
    # every time. 1 = trust only the last entry (the one nginx added).
    "NUM_PROXIES": 1,
    # Merge onto base.py's rates rather than replacing the dict outright —
    # a bare .update() with a fresh dict here previously wiped out every
    # scope base.py defines (e.g. "login_otp_confirm") that isn't repeated
    # below. Only anon/user/onboarding need a tighter prod-specific value;
    # everything else inherits base.py's rate untouched.
    "DEFAULT_THROTTLE_RATES": {
        **REST_FRAMEWORK.get("DEFAULT_THROTTLE_RATES", {}),
        "anon": "100/hour",
        # Staff screens make 10–20 calls per page and an office often shares a login;
        # 1000/hour signed people out mid-morning (Mint Mine, 3 Dec 2026).
        "user": "6000/hour",
        "onboarding": "10/hour",
    },
})

# --------------------------------------------------
# Logging
# --------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[{levelname}] {asctime} {module} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django.request": {
            "level": "ERROR",
            "propagate": False,
        },
        "django.security": {
            "level": "ERROR",
            "propagate": False,
        },
        "django.db.backends": {
            "level": "WARNING",
            "propagate": False,
        },
        "clients": {
            "level": "INFO",
            "propagate": False,
        },
        "api": {
            "level": "INFO",
            "propagate": False,
        },
    },
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [ROOT_DIR / "templates"],
        "APP_DIRS": False,  # Must be False if using loaders
        "OPTIONS": {
            "context_processors": [
                # Landing pages' portal links and contact details (portal_url, org_*).
                "home.angaba_urls.angaba_site",
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "clients.context_processors.tenant_context",
                # Keep in step with base.py: prod replaces TEMPLATES wholesale.
                "home.markets.market",
            ],
            "loaders": [
                (
                    "django.template.loaders.cached.Loader",
                    [
                        "django.template.loaders.filesystem.Loader",
                        "django.template.loaders.app_directories.Loader",
                    ],
                ),
            ],
        },
    },
]


# --------------------------------------------------
# Celery
# --------------------------------------------------
CELERY_WORKER_MAX_TASKS_PER_CHILD = 1000

# --------------------------------------------------
# Admin
# --------------------------------------------------
ADMINS = [
    ("Admin", os.getenv("ADMIN_EMAIL", "info@briliotechnologies.com")),
]
MANAGERS = ADMINS

# --------------------------------------------------
# Upload limits
# --------------------------------------------------
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 1000

# --------------------------------------------------
# Email
# --------------------------------------------------
SERVER_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL",
    f"noreply@{SITE_DOMAIN}",
)

# --------------------------------------------------
# Tenants
# --------------------------------------------------
TENANT_LIMIT_SET_CALLS = True


CELERY_BROKER_URL = os.environ["CELERY_BROKER_URL"]  # set in env/.env.prod — no default credentials

CELERY_RESULT_BACKEND = os.getenv(
    "CELERY_RESULT_BACKEND",
    "redis://redis:6379/0"
)

CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1

# Optional if you ever use rediss://
if CELERY_RESULT_BACKEND.startswith("rediss://"):
    CELERY_RESULT_BACKEND_TRANSPORT_OPTIONS = {
        "ssl_cert_reqs": None
    }


# prod.py
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_REDIRECT_EXEMPT = [r'^health/$']

# The droplet's own public IP — never auto-banned (publicaudit.services.ip_ban).
SERVER_PUBLIC_IPS = [ip.strip() for ip in os.getenv("SERVER_PUBLIC_IPS", "153.75.227.113").split(",") if ip.strip()]
