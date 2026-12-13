from django.db import migrations

# The starter welcome email (0002) was a few bare paragraphs and never told a
# new tenant where to set up their workspace. Replace it with a fuller body —
# login box, button, and the Organization → Edit Organization steps. The body
# is wrapped in the LendPoint layout by notifications.services.template_loader.
# Only rows still holding the original starter text are touched, so a version
# edited in the platform admin portal is left alone.

OLD_BODY = (
    "<p>Hi {{ admin_name }},</p>"
    "<p><strong>{{ client_name }}</strong> has been set up on Lendpoint. "
    "Here are your login details — please change your password after first login.</p>"
    "<p><strong>Email:</strong> {{ admin_email }}<br>"
    "<strong>Temporary password:</strong> {{ temporary_password }}<br>"
    "<strong>Plan:</strong> {{ subscription_plan }}</p>"
    "<p><a href=\"{{ tenant_dashboard_link }}\">Go to your dashboard</a></p>"
    "<p>Need help? Visit our <a href=\"{{ help_center_link }}\">Help Center</a> "
    "or email {{ support_email }}.</p>"
    "<p>Regards,<br>The {{ platform_name }} Team</p>"
)

NEW_BODY = (
    '<p style="margin:0 0 8px; font-size:12px; font-weight:700; letter-spacing:2px; '
    'text-transform:uppercase; color:#194335;">Welcome aboard</p>'
    '<h1 style="margin:0 0 20px; font-size:26px; line-height:1.25; color:#0f1f1a;">'
    "Your workspace is ready, {{ admin_name }}.</h1>"
    "<p><strong style=\"color:#0f1f1a;\">{{ client_name }}</strong> is now set up on {{ platform_name }}. "
    "Sign in with the details below and change your password after your first login.</p>"

    '<div style="margin:0 0 24px; padding:20px 24px; background-color:#f7faf7; '
    'border:1px solid #d4e6d4; border-radius:6px;">'
    '<p style="margin:0 0 12px; font-size:11px; font-weight:700; letter-spacing:1.5px; '
    'text-transform:uppercase; color:#194335;">Your login</p>'
    '<p style="margin:0 0 8px;"><span style="color:#6b8c7a;">Workspace:</span> '
    '<a href="{{ tenant_dashboard_link }}">{{ tenant_subdomain }}</a></p>'
    '<p style="margin:0 0 8px;"><span style="color:#6b8c7a;">Email:</span> '
    '<strong style="color:#0f1f1a;">{{ admin_email }}</strong></p>'
    '<p style="margin:0;"><span style="color:#6b8c7a;">Temporary password:</span> '
    '<span style="font-family:\'Courier New\', monospace; font-weight:700; color:#194335; '
    'background-color:#e8f2e8; padding:3px 8px; border-radius:3px;">{{ temporary_password }}</span></p>'
    "</div>"

    '<p style="margin:0 0 28px;"><a href="{{ tenant_dashboard_link }}" style="display:inline-block; '
    "background-color:#194335; color:#ffffff; text-decoration:none; font-weight:700; "
    'padding:13px 28px; border-radius:6px;">Sign in to your workspace &rarr;</a></p>'

    '<h2 style="margin:0 0 12px; font-size:16px; color:#0f1f1a;">First, set up your workspace</h2>'
    "<p>Before you add clients and loans, fill in your organisation's details. "
    "After signing in, open the menu under your name at the bottom-left, choose "
    "<strong>Organization</strong>, then click <strong>Edit Organization</strong>.</p>"
    '<ol style="margin:0 0 20px; padding-left:20px;">'
    "<li style=\"margin:0 0 8px;\">Add your <strong>logo, colours and contact details</strong> — they appear on statements and client messages.</li>"
    "<li style=\"margin:0 0 8px;\">Set your <strong>currency, time zone</strong> and how overdue loans are handled.</li>"
    "<li style=\"margin:0 0 8px;\">Create your <strong>loan products</strong>, then add your <strong>staff</strong> and <strong>branches</strong>.</li>"
    "</ol>"
    '<p><a href="{{ tenant_dashboard_link }}/settings">Go straight to Organization settings</a></p>'

    '<p style="margin:24px 0 0; padding:12px 16px; border-left:3px solid #194335; '
    'background-color:#f7faf7; font-size:13px;">'
    "You're on a <strong>{{ subscription_plan }}</strong> plan. Questions? Reply to this email, "
    'visit our <a href="{{ help_center_link }}">Help Center</a> or write to '
    '<a href="mailto:{{ support_email }}">{{ support_email }}</a>.</p>'

    '<p style="margin:24px 0 0;">Regards,<br><strong style="color:#0f1f1a;">The {{ platform_name }} Team</strong></p>'
)

NEW_SUBJECT = "Welcome to LendPoint — your workspace is ready"
OLD_SUBJECT = "Welcome to Lendpoint!"


def forwards(apps, schema_editor):
    MessageTemplate = apps.get_model("communications", "MessageTemplate")
    for row in MessageTemplate.objects.filter(event_key="client_welcome", email_body=OLD_BODY):
        row.email_body = NEW_BODY
        if row.default_subject == OLD_SUBJECT:
            row.default_subject = NEW_SUBJECT
        if "tenant_subdomain" not in (row.merge_fields or []):
            row.merge_fields = list(row.merge_fields or []) + ["tenant_subdomain"]
        row.save()


def backwards(apps, schema_editor):
    MessageTemplate = apps.get_model("communications", "MessageTemplate")
    for row in MessageTemplate.objects.filter(event_key="client_welcome", email_body=NEW_BODY):
        row.email_body = OLD_BODY
        if row.default_subject == NEW_SUBJECT:
            row.default_subject = OLD_SUBJECT
        row.save()


class Migration(migrations.Migration):

    dependencies = [
        ("communications", "0002_seed_starter_templates"),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
