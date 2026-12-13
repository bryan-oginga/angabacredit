from django.db import migrations


def enable_on_paid_professional(apps, schema_editor):
    """
    API access moved into the Professional and Enterprise plans
    (subscriptions/presets.py), kept off during trials. Paid workspaces on
    those plans have it stored as off; switch it on, unless an admin-panel
    override says otherwise.
    """
    with schema_editor.connection.cursor() as cur:
        cur.execute(
            "SELECT plan_slug, trial_ends_at, feature_overrides FROM public.clients_client "
            "WHERE schema_name = current_schema()"
        )
        row = cur.fetchone()
    if not row:
        return
    plan_slug, trial_ends_at, overrides = row
    if plan_slug not in ("professional", "enterprise") or trial_ends_at is not None:
        return
    if isinstance(overrides, dict) and "api_access" in overrides:
        return
    TenantFeatures = apps.get_model("settings", "TenantFeatures")
    for tf in TenantFeatures.objects.all():
        features = dict(tf.features or {})
        if not features:
            continue  # empty = fail-open, already shows everything
        features["api_access"] = True
        tf.features = features
        tf.save(update_fields=["features"])


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0024_starter_collection_sheets_reconciliation"),
    ]

    operations = [
        migrations.RunPython(enable_on_paid_professional, migrations.RunPython.noop),
    ]
