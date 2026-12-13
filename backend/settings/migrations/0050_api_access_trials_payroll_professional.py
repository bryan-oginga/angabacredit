from django.db import migrations

# Feature key -> plans that now include it (subscriptions/presets.py, 2026-11-30):
#   api_access: Professional and Enterprise, trials included (was paid-only).
#   payroll:    Professional by default (was Enterprise only).
TURN_ON = {
    "api_access": ("professional", "enterprise"),
    "payroll":    ("professional", "enterprise"),
}


def enable(apps, schema_editor):
    """
    Switch the features on for workspaces whose plan now includes them,
    unless an admin-panel override for that key says otherwise.
    """
    with schema_editor.connection.cursor() as cur:
        cur.execute(
            "SELECT plan_slug, feature_overrides FROM public.clients_client "
            "WHERE schema_name = current_schema()"
        )
        row = cur.fetchone()
    if not row:
        return
    plan_slug, overrides = row
    overrides = overrides if isinstance(overrides, dict) else {}
    keys = [k for k, plans in TURN_ON.items() if plan_slug in plans and k not in overrides]
    if not keys:
        return
    TenantFeatures = apps.get_model("settings", "TenantFeatures")
    for tf in TenantFeatures.objects.all():
        features = dict(tf.features or {})
        if not features:
            continue  # empty = fail-open, already shows everything
        if all(features.get(k) is True for k in keys):
            continue
        features.update({k: True for k in keys})
        tf.features = features
        tf.save(update_fields=["features"])


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0049_localization_country"),
    ]

    operations = [
        migrations.RunPython(enable, migrations.RunPython.noop),
    ]
