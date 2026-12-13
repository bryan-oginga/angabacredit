from django.db import migrations


def enable_on_starter(apps, schema_editor):
    """
    Collection sheets and reconciliation moved into the Starter plan
    (subscriptions/presets.py, "microfinance"). Workspaces already on Starter
    have both stored as off; switch them on. Other plans already had them.
    """
    with schema_editor.connection.cursor() as cur:
        cur.execute("SELECT plan_slug FROM public.clients_client WHERE schema_name = current_schema()")
        row = cur.fetchone()
    if not row or row[0] != "microfinance":
        return
    TenantFeatures = apps.get_model("settings", "TenantFeatures")
    for tf in TenantFeatures.objects.all():
        features = dict(tf.features or {})
        if not features:
            continue  # empty = fail-open, already shows everything
        features.update({"collection_sheets": True, "reconciliation": True})
        tf.features = features
        tf.save(update_fields=["features"])


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0023_tenantfeatures_reconciliation"),
    ]

    operations = [
        migrations.RunPython(enable_on_starter, migrations.RunPython.noop),
    ]
