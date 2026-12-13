import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("loans", "0058_collateral_types"),
    ]

    operations = [
        migrations.CreateModel(
            name="LoanProductCategory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=60)),
                ("order", models.PositiveIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("product", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="categories",
                                              to="loans.loanproduct")),
            ],
            options={
                "verbose_name": "Loan product item type",
                "ordering": ["product", "order", "id"],
                "constraints": [
                    models.UniqueConstraint(models.F("product"), django.db.models.functions.text.Lower("name"),
                                            name="loanproductcategory_unique_name"),
                ],
            },
        ),
        migrations.AddField(
            model_name="customfield",
            name="categories",
            field=models.ManyToManyField(blank=True, related_name="custom_fields", to="loans.loanproductcategory",
                                         help_text="Only for these item types (none of a product's = all its types)."),
        ),
        migrations.AddField(
            model_name="loanapplication",
            name="product_category",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="loans", to="loans.loanproductcategory"),
        ),
    ]
