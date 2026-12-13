"""
Every task in CELERY_BEAT_SCHEDULE must be registered with the worker.

Celery autodiscovery imports each app's `tasks` package, not the modules inside it, so a task
module missing from tasks/__init__.py is never registered: beat sends it on schedule and the
worker drops it as "unregistered" with no visible error. That silently stopped the daily
at-maturity run (loans.tasks.maturity) and the month-end collection summary in production.
"""
from django.conf import settings
from django.test import SimpleTestCase


class BeatTasksRegisteredTests(SimpleTestCase):

    def test_every_scheduled_task_is_registered(self):
        from lendpoint.celery import app
        app.loader.import_default_modules()
        registered = set(app.tasks.keys())
        missing = sorted({cfg["task"] for cfg in settings.CELERY_BEAT_SCHEDULE.values()} - registered)
        self.assertEqual(missing, [], f"Scheduled but not registered (import them in the app's tasks/__init__.py): {missing}")
