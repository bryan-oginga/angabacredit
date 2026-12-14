"""
Angaba (Uganda): the mobile-money cash account 1020 is MTN Mobile Money, not
M-Pesa, and Airtel Money gets its own cash account (1022). Only touches a
chart that has been seeded; a renamed 1020 is left as the organisation named it.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    Account = apps.get_model("finance", "Account")
    mpesa = Account.objects.filter(code="1020").first()
    if mpesa is None:
        return  # books never set up here: seed_chart_of_accounts creates both later
    if mpesa.name == "M-Pesa":
        mpesa.name = "MTN Mobile Money"
        mpesa.description = "MTN MoMo collections / payout float"
        mpesa.save(update_fields=["name", "description"])
    Account.objects.get_or_create(code="1022", defaults={
        "name": "Airtel Money", "type": "asset", "is_cash": True, "is_system": True,
        "description": "Airtel Money collections / payout float",
    })


def backwards(apps, schema_editor):
    Account = apps.get_model("finance", "Account")
    Account.objects.filter(code="1020", name="MTN Mobile Money").update(name="M-Pesa", description="Paybill / B2C float")


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0019_suspense_to_capital'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
