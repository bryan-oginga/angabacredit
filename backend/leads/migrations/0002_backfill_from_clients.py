"""One lead per existing Client, so the pipeline starts with everyone already onboarded."""
from django.db import migrations


def backfill(apps, schema_editor):
    if schema_editor.connection.schema_name != "public":
        return
    Client = apps.get_model("clients", "Client")
    Lead = apps.get_model("leads", "Lead")
    LeadEvent = apps.get_model("leads", "LeadEvent")

    for c in Client.objects.exclude(schema_name="public"):
        if Lead.objects.filter(client_id=c.pk).exists():
            continue
        lead = Lead.objects.create(
            client_id=c.pk,
            organization_name=c.organization_name or "",
            contact_name=" ".join(p for p in [c.first_name, c.last_name] if p),
            email=c.organization_email or "",
            phone=c.phone_number or "",
            schema_name=c.schema_name or "",
            subdomain=c.subdomain or "",
            plan_slug=c.plan_slug or "",
            registered_at=c.created_at,
            source="signup",
            status="trial",
        )
        LeadEvent.objects.create(lead=lead, kind="system", body="Imported from existing workspace")


class Migration(migrations.Migration):

    dependencies = [("leads", "0001_initial")]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
