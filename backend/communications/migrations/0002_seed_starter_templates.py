from django.db import migrations

# Starter template library required by the Communications module brief.
# Content for client_welcome / trial_expiring_soon / payment_overdue /
# account_suspended / account_reactivated mirrors the existing file-based
# templates (now editable here — DB rows take priority over the files).
# payment_received and system_downtime previously pointed at EMPTY files
# (0 bytes) despite being wired to real triggers — payment_received fires
# on every completed M-Pesa/Paystack/manual payment, so every "payment
# received" email/SMS sent to clients was blank. Seeding real content here
# fixes that. dormant_re_engagement is new — no file template existed.

TEMPLATES = [
    {
        "event_key": "client_welcome",
        "name": "Welcome / Onboarding",
        "description": "Sent immediately after a new tenant workspace is provisioned, with admin login credentials.",
        "default_subject": "Welcome to Lendpoint!",
        "email_body": (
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
        ),
        "sms_body": (
            "Welcome to {{ platform_name }}, {{ admin_name }}! {{ client_name }} is now live. "
            "Login: {{ admin_email }} / {{ temporary_password }}. Dashboard: {{ tenant_dashboard_link }}"
        ),
        "merge_fields": [
            "admin_name", "client_name", "admin_email", "temporary_password",
            "subscription_plan", "tenant_dashboard_link", "help_center_link",
            "support_email", "platform_name",
        ],
        "is_automated": True,
    },
    {
        "event_key": "trial_expiring_soon",
        "name": "Trial Expiring",
        "description": "Sent a few days before a trial workspace's trial period ends.",
        "default_subject": "Your Lendpoint trial expires in 2 days",
        "email_body": (
            "<p>Hi {{ first_name }},</p>"
            "<p>Your Lendpoint trial for <strong>{{ organization_name }}</strong> will expire on "
            "<strong>{{ trial_end_date }}</strong>.</p>"
            "<p>To keep your workspace ({{ subdomain }}) active with no interruption, choose a plan "
            "and pay before then — by M-Pesa or bank transfer, right from your dashboard.</p>"
            "<p><strong>Account reference:</strong> {{ account_number }}</p>"
            "<p>Kind regards,<br>The Lendpoint Team</p>"
        ),
        "sms_body": (
            "Hi {{ first_name }}, your Lendpoint trial for {{ organization_name }} expires on "
            "{{ trial_end_date }}. Log in and choose a plan to avoid interruption. Ref: {{ account_number }}."
        ),
        "merge_fields": ["first_name", "organization_name", "subdomain", "trial_end_date", "account_number"],
        "is_automated": True,
    },
    {
        "event_key": "payment_overdue",
        "name": "Invoice Overdue",
        "description": "Sent when a subscription payment is overdue and the workspace enters its grace period.",
        "default_subject": "Payment overdue — action required",
        "email_body": (
            "<p>Hi {{ first_name }},</p>"
            "<p>Your Lendpoint subscription payment for <strong>{{ organization_name }}</strong> "
            "({{ subdomain }}) was due on <strong>{{ due_date }}</strong> and hasn't been received yet.</p>"
            "<p>You have a {{ grace_days }}-day grace period to settle this before your workspace is "
            "automatically paused. Please pay by M-Pesa or bank transfer from your dashboard.</p>"
            "<p><strong>Account reference:</strong> {{ account_number }}</p>"
            "<p>Kind regards,<br>The Lendpoint Team</p>"
        ),
        "sms_body": (
            "Hi {{ first_name }}, your Lendpoint payment for {{ organization_name }} was due {{ due_date }} "
            "and is unpaid. You have {{ grace_days }} days to pay before your workspace is paused. "
            "Ref: {{ account_number }}."
        ),
        "merge_fields": ["first_name", "organization_name", "subdomain", "due_date", "grace_days", "account_number"],
        "is_automated": True,
    },
    {
        "event_key": "payment_received",
        "name": "Payment Received",
        "description": "Sent immediately after a subscription payment is confirmed (M-Pesa, Paystack, or manual reconciliation).",
        "default_subject": "Payment received – thank you!",
        "email_body": (
            "<p>Hi {{ client_name }},</p>"
            "<p>We've received your payment for <strong>{{ organization_name }}</strong> — thank you!</p>"
            "<p><strong>Amount:</strong> KES {{ amount }}<br>"
            "<strong>Invoice:</strong> {{ invoice_number }}<br>"
            "<strong>Receipt:</strong> {{ mpesa_receipt }}<br>"
            "<strong>Date:</strong> {{ payment_date }}</p>"
            "<p>Your workspace remains fully active. Kind regards,<br>The Lendpoint Team</p>"
        ),
        "sms_body": (
            "Hi {{ client_name }}, we've received your payment of KES {{ amount }} for "
            "{{ organization_name }} (invoice {{ invoice_number }}). Receipt: {{ mpesa_receipt }}. Thank you!"
        ),
        "merge_fields": ["client_name", "organization_name", "amount", "invoice_number", "mpesa_receipt", "payment_date"],
        "is_automated": True,
    },
    {
        "event_key": "account_suspended",
        "name": "Account Suspended",
        "description": "Sent when a workspace is suspended (trial expired, non-payment, or admin action).",
        "default_subject": "Your Lendpoint workspace has been paused",
        "email_body": (
            "<p>Hi {{ first_name }},</p>"
            "<p>Your Lendpoint workspace for <strong>{{ organization_name }}</strong> ({{ subdomain }}) "
            "has been paused because your subscription payment is overdue.</p>"
            "<p>You can still log in — you'll be taken straight to a page where you can choose a plan "
            "and pay by M-Pesa or bank transfer to restore full access immediately.</p>"
            "<p><strong>Account reference:</strong> {{ account_number }}</p>"
            "<p>Kind regards,<br>The Lendpoint Team</p>"
        ),
        "sms_body": (
            "Hi {{ first_name }}, your Lendpoint workspace for {{ organization_name }} has been paused "
            "due to an overdue payment. Log in to pay and restore access. Ref: {{ account_number }}."
        ),
        "merge_fields": ["first_name", "organization_name", "subdomain", "account_number"],
        "is_automated": True,
    },
    {
        "event_key": "account_reactivated",
        "name": "Account Reactivated",
        "description": "Sent immediately when a platform admin reactivates a suspended workspace.",
        "default_subject": "Your Lendpoint account has been reactivated",
        "email_body": (
            "<p>Dear {{ contact_name }},</p>"
            "<p>Your account has been reactivated. Log in to explore.</p>"
            "<p><strong>Organization:</strong> {{ organization_name }}<br>"
            "<strong>Account reference:</strong> {{ account_number }}</p>"
            "<p>— The Lendpoint Team</p>"
        ),
        "sms_body": "Dear {{ contact_name }}, your account has been reactivated. Log in to explore. — The Lendpoint Team",
        "merge_fields": ["contact_name", "organization_name", "subdomain", "account_number"],
        "is_automated": True,
    },
    {
        "event_key": "system_downtime",
        "name": "Scheduled Maintenance / Downtime Notice",
        "description": "Manual broadcast — sent to a tenant segment ahead of planned platform maintenance.",
        "default_subject": "Planned system maintenance",
        "email_body": (
            "<p>Hi {{ first_name|default:\"there\" }},</p>"
            "<p>We'll be performing scheduled maintenance on Lendpoint during "
            "<strong>{{ maintenance_window }}</strong>. Your workspace ({{ organization_name }}) may be "
            "briefly unavailable during this window.</p>"
            "<p>We apologize for any inconvenience and appreciate your patience.</p>"
            "<p>Kind regards,<br>The Lendpoint Team</p>"
        ),
        "sms_body": (
            "Lendpoint maintenance notice: scheduled downtime during {{ maintenance_window }}. "
            "Your workspace may be briefly unavailable. Thanks for your patience."
        ),
        "merge_fields": ["first_name", "organization_name", "maintenance_window"],
        "is_automated": False,
    },
    {
        "event_key": "dormant_re_engagement",
        "name": "Dormant Re-engagement",
        "description": "Sent to workspaces with no login activity for 30/60/90 days, nudging them to come back.",
        "default_subject": "We miss you at Lendpoint",
        "email_body": (
            "<p>Hi {{ first_name }},</p>"
            "<p>It's been a while since anyone at <strong>{{ organization_name }}</strong> logged in to "
            "Lendpoint — {{ dormant_days }} days, to be exact.</p>"
            "<p>Your workspace and data are still there, ready whenever you are. "
            "If you're running into any issues or have questions, just reply to this email.</p>"
            "<p><strong>Account reference:</strong> {{ account_number }}</p>"
            "<p>Kind regards,<br>The Lendpoint Team</p>"
        ),
        "sms_body": (
            "Hi {{ first_name }}, it's been {{ dormant_days }} days since your last login to Lendpoint. "
            "Your {{ organization_name }} workspace is ready whenever you are. Ref: {{ account_number }}."
        ),
        "merge_fields": ["first_name", "organization_name", "subdomain", "account_number", "dormant_days"],
        "is_automated": True,
    },
]


def seed_templates(apps, schema_editor):
    MessageTemplate = apps.get_model("communications", "MessageTemplate")
    for tpl in TEMPLATES:
        MessageTemplate.objects.get_or_create(event_key=tpl["event_key"], defaults=tpl)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("communications", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_templates, noop_reverse),
    ]
