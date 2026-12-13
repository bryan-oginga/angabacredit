import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("staff", "0005_staff_town_landmark"),
        ("tenant_accounts", "0010_loans_charge_permission"),
    ]

    operations = [
        migrations.CreateModel(
            name="OfficerTarget",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("month", models.DateField(help_text="First month this applies to (always the 1st).")),
                ("collection_target", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("new_clients_target", models.PositiveIntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("officer", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="officer_targets", to="tenant_accounts.tenantuser")),
                ("set_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="tenant_accounts.tenantuser")),
            ],
            options={
                "ordering": ["officer_id", "-month"],
                "constraints": [models.UniqueConstraint(fields=("officer", "month"), name="unique_officer_target_month")],
            },
        ),
    ]
