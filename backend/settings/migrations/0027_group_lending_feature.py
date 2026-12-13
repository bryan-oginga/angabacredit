from django.db import migrations


def set_group_lending(apps, schema_editor):
    """
    New plan feature "group_lending" (Professional and Enterprise, not during
    trials). A missing feature key reads as on (fail-open), so write it for
    every workspace: on for paid Professional/Enterprise, off for the rest,
    unless an admin-panel override says otherwise.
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
    enabled = plan_slug in ("professional", "enterprise") and trial_ends_at is None
    override = (overrides or {}).get("group_lending") if isinstance(overrides, dict) else None
    if override is not None:
        enabled = bool(override.get("enabled"))
    TenantFeatures = apps.get_model("settings", "TenantFeatures")
    for tf in TenantFeatures.objects.all():
        features = dict(tf.features or {})
        if not features:
            continue  # empty = fail-open, already shows everything
        features["group_lending"] = enabled
        tf.features = features
        tf.save(update_fields=["features"])


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0026_governancesettings_insights_limit_settings"),
    ]

    operations = [
        migrations.RunPython(set_group_lending, migrations.RunPython.noop),
    ]
