import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("clients", "0009_alter_client_plan_slug"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Lead",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("organization_name", models.CharField(blank=True, max_length=255)),
                ("contact_name", models.CharField(blank=True, max_length=255)),
                ("email", models.EmailField(blank=True, db_index=True, max_length=254)),
                ("phone", models.CharField(blank=True, max_length=32)),
                ("registered_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("status", models.CharField(
                    choices=[("new", "New"), ("trial", "On trial"), ("contacted", "Contacted"),
                             ("qualified", "Qualified"), ("not_ready", "Not ready"),
                             ("converted", "Converted"), ("lost", "Lost")],
                    db_index=True, default="new", max_length=20)),
                ("source", models.CharField(
                    choices=[("signup", "Signup"), ("manual", "Added manually"), ("import", "Imported")],
                    default="manual", max_length=20)),
                ("follow_up_at", models.DateTimeField(blank=True, null=True)),
                ("schema_name", models.CharField(blank=True, max_length=63)),
                ("subdomain", models.CharField(blank=True, max_length=63)),
                ("plan_slug", models.CharField(blank=True, max_length=20)),
                ("tenant_deleted_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("client", models.OneToOneField(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="lead", to="clients.client")),
            ],
            options={"ordering": ["-registered_at"]},
        ),
        migrations.CreateModel(
            name="LeadEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(
                    choices=[("note", "Note"), ("status", "Status change"), ("system", "System")],
                    default="note", max_length=10)),
                ("body", models.TextField(blank=True)),
                ("from_status", models.CharField(blank=True, max_length=20)),
                ("to_status", models.CharField(blank=True, max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("author", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="lead_events", to=settings.AUTH_USER_MODEL)),
                ("lead", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="events", to="leads.lead")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
