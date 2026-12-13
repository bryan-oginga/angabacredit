from django.db import migrations


def enable_on_professional(apps, schema_editor):
    """
    CRB checks are part of the Professional and Enterprise plans
    (subscriptions/presets.py), trials included. Workspaces provisioned before
    that have crb_reporting stored as off, so the Credit bureaus tab answered
    "not included in your current plan". Switch it on for those plans, unless
    an admin-panel override says otherwise.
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
    if (plan_slug or "").strip().lower() not in ("professional", "enterprise"):
        return
    if isinstance(overrides, dict) and "crb_reporting" in overrides:
        return
    TenantFeatures = apps.get_model("settings", "TenantFeatures")
    for tf in TenantFeatures.objects.all():
        features = dict(tf.features or {})
        if not features or features.get("crb_reporting") is True:
            continue  # empty = fail-open, already shows everything
        features["crb_reporting"] = True
        tf.features = features
        tf.save(update_fields=["features"])


class Migration(migrations.Migration):

    dependencies = [
        ("settings", "0039_account_manager_position"),
    ]

    operations = [
        migrations.RunPython(enable_on_professional, migrations.RunPython.noop),
    ]
