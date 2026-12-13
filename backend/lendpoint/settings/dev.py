from .base import *

DEBUG = True

ALLOWED_HOSTS = [
    
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    ".localhost",                 
    ".127.0.0.1.nip.io",
    "localhost:5173",    
            
]

# Testing the mobile app on a real phone (Expo Go) hits this machine by its
# Wi-Fi IP, which changes between networks (and Docker only sees the Host
# header). Dev settings only — prod.py keeps its explicit list. The tenant
# middleware treats private IPs like localhost (APITenantMiddleware._is_dev_lan_ip).
ALLOWED_HOSTS += ["*"]


# =================== CORS ===================
CORS_ALLOWED_ORIGINS = [
    "http://127.0.0.1:5173",          
    "http://localhost:5173",
    "http://127.0.0.1:5175",        # ← add
    "http://localhost:5175",
    "http://localhost:5174",        # ← add
    "http://127.0.0.1:5174",
]

CORS_ALLOWED_ORIGIN_REGEXES = [
    # The portal's dev server on any port (Angaba's runs on 5180, clear of other stacks).
    r"^http://(localhost|127\.0\.0\.1):\d+$",
    r"^http://[\w-]+\.localhost:\d+$",
    r"^http://[\w-]+\.127\.0\.0\.1\.nip\.io(:\d+)?$",
]


CORS_ALLOW_CREDENTIALS = True

CORS_ALLOW_HEADERS += [
    "x-tenant",
]

# =================== COOKIES ===================
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SESSION_COOKIE_DOMAIN = None
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# =================== CSRF ===================
CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://api.127.0.0.1.nip.io",
    "http://*.localhost:5173",
    "http://*.localhost:5173",
]


CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1


SECURE_HSTS_SECONDS = 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_SSL_REDIRECT = False 
# =================== MEDIA (dev) ===================
# Without real Cloudinary keys (env/.env.dev ships "devplaceholder"), every
# upload — client photos, ID front/back, documents — failed with
# "Unknown API key". Store them on local disk instead; DEBUG already serves
# MEDIA_URL (public_urls.py / tenant_urls.py). Real keys in .env.dev switch
# Cloudinary back on. prod.py is unaffected.
if not CLOUDINARY_API_KEY or "placeholder" in CLOUDINARY_API_KEY.lower():
    STORAGES["default"] = {"BACKEND": "django.core.files.storage.FileSystemStorage"}

# =================== LOGIN OTP (dev) ===================
# Skip the email/SMS login code locally (dev has no real email/SMS, so the
# code only lands in the log). Set DEV_LOGIN_OTP=1 in .env.dev to test the
# OTP flow. Never on in tests (they exercise OTP) and never in prod.py.
import sys as _sys
LOGIN_OTP_DISABLED = (
    DEBUG
    and os.getenv("DEV_LOGIN_OTP", "0") != "1"
    and "test" not in _sys.argv
)

# No SMTP server configured locally → print emails (login codes included) to
# the web container log instead of failing: `docker logs lendpoint_web_dev`.
if not os.getenv("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
