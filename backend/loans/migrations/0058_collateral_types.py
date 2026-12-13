from django.db import migrations, models

BUILTIN = [
    ("vehicle", "Vehicle (logbook)"),
    ("land", "Land / title deed"),
    ("electronics", "Electronics"),
    ("household", "Household items"),
    ("business", "Business asset"),
    ("other", "Other"),
]


def seed(apps, schema_editor):
    CollateralType = apps.get_model("loans", "CollateralType")
    for i, (key, label) in enumerate(BUILTIN):
        CollateralType.objects.get_or_create(key=key, defaults={"label": label, "is_builtin": True, "order": i})


class Migration(migrations.Migration):

    dependencies = [
        ("loans", "0057_actionapproval_rollover"),
    ]

    operations = [
        migrations.CreateModel(
            name="CollateralType",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.SlugField(max_length=20, unique=True)),
                ("label", models.CharField(max_length=60)),
                ("is_builtin", models.BooleanField(default=False)),
                ("is_active", models.BooleanField(default=True,
                                                  help_text="Hidden types stay on old records but can't be picked.")),
                ("order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["order", "id"]},
        ),
        migrations.AlterField(
            model_name="loancollateral",
            name="type",
            field=models.CharField(default="other", max_length=20),
        ),
        migrations.AddField(
            model_name="loancollateral",
            name="value_new",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="loancollateral",
            name="forced_sale_value",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AlterField(
            model_name="loancollateral",
            name="valuation",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True,
                                      help_text="Second-hand (current) value."),
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
