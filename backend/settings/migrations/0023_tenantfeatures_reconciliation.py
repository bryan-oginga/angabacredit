from django.db import migrations


def backfill(apps, schema_editor):
    """
    Reconciliation became its own feature (it was part of accounting_advanced).
    Missing keys fail open, so set it explicitly to what the tenant had before.
    """
    TenantFeatures = apps.get_model("settings", "TenantFeatures")
    for tf in TenantFeatures.objects.all():
        features = dict(tf.features or {})
        if not features or "reconciliation" in features:
            continue
        features["reconciliation"] = bool(features.get("accounting_advanced", True))
        tf.features = features
        tf.save(update_fields=["features"])


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0022_governancesettings_repayment_allocation_order_and_more"),
    ]

    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
