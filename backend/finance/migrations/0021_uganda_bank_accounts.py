"""
Angaba (Uganda): a cash account for each of its banks: Equity (1040), KCB (1041),
Centenary (1042) and Stanbic (1043). Only touches a chart that has been seeded,
and never overwrites an account already using one of these codes.
"""
from django.db import migrations

BANKS = [
    ("1040", "Equity Bank", "Equity Bank Uganda account"),
    ("1041", "KCB Bank", "KCB Bank Uganda account"),
    ("1042", "Centenary Bank", "Centenary Bank account"),
    ("1043", "Stanbic Bank", "Stanbic Bank Uganda account"),
]


def forwards(apps, schema_editor):
    Account = apps.get_model("finance", "Account")
    if not Account.objects.filter(code="1030").exists():
        return  # books never set up here: seed_chart_of_accounts creates them later
    for code, name, description in BANKS:
        Account.objects.get_or_create(code=code, defaults={
            "name": name, "type": "asset", "is_cash": True, "is_system": True, "description": description,
        })


def backwards(apps, schema_editor):
    Account = apps.get_model("finance", "Account")
    for code, name, _ in BANKS:
        # Only an untouched, unused account: one with postings stays.
        acc = Account.objects.filter(code=code, name=name).first()
        if acc is not None and not apps.get_model("finance", "JournalLine").objects.filter(account=acc).exists():
            acc.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0020_mtn_airtel_accounts'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
