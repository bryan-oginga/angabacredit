import os
from celery import Celery

# Use env-provided settings module (dev or prod)
os.environ.setdefault("DJANGO_SETTINGS_MODULE",os.getenv("DJANGO_SETTINGS_MODULE", "lendpoint.settings.dev"))

app = Celery("lendpoint")

# Load CELERY_* settings from Django settings
app.config_from_object("django.conf:settings", namespace="CELERY")

# Auto-discover tasks from all installed apps
app.autodiscover_tasks()
