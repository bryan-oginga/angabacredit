"""
Data migration: rename deprecated currency codes to their ISO 4217 equivalents.

UGS → UGX  (Ugandan Shilling — non-standard code used in v1)
ZK  → ZMW  (Zambian Kwacha   — local abbreviation, not ISO 4217)
"""
from django.db import migrations


def normalize_currency_codes(apps, schema_editor):
    LocalizationSettings = apps.get_model("settings", "LocalizationSettings")
    renames = {"UGS": "UGX", "ZK": "ZMW"}
    for old, new in renames.items():
        LocalizationSettings.objects.filter(currency_code=old).update(currency_code=new)


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0005_add_phone_country_code_and_locale"),
    ]

    operations = [
        migrations.RunPython(normalize_currency_codes, migrations.RunPython.noop),
    ]
