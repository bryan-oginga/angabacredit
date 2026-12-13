import importlib

from django.db import migrations

# A shorter welcome email: login, sign-in button, one line pointing to
# Settings → Organization, and the setup video + Google Play links side by
# side. The body lives in shared/emails/_client_welcome_body.html (also used
# by the file template). Only rows still holding the 0003 body are touched,
# so a version edited in the platform admin portal is left alone.

OLD_BODY = importlib.import_module(
    "communications.migrations.0003_welcome_email_setup_steps"
).NEW_BODY

NEW_BODY = '{% include "shared/emails/_client_welcome_body.html" %}'
NEW_FIELDS = ["play_store_link", "setup_video_link"]


def forwards(apps, schema_editor):
    MessageTemplate = apps.get_model("communications", "MessageTemplate")
    for row in MessageTemplate.objects.filter(event_key="client_welcome", email_body=OLD_BODY):
        row.email_body = NEW_BODY
        row.merge_fields = list(row.merge_fields or []) + [
            f for f in NEW_FIELDS if f not in (row.merge_fields or [])
        ]
        row.save()


def backwards(apps, schema_editor):
    MessageTemplate = apps.get_model("communications", "MessageTemplate")
    for row in MessageTemplate.objects.filter(event_key="client_welcome", email_body=NEW_BODY):
        row.email_body = OLD_BODY
        row.save()


class Migration(migrations.Migration):

    dependencies = [
        ("communications", "0003_welcome_email_setup_steps"),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
