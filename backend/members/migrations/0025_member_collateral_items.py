import django.db.models.deletion
from django.db import migrations, models

# Old photo categories → collateral type keys (loans.CollateralType).
LEGACY = {"property": "land", "title_deed": "land", "business_asset": "business"}
LABELS = {
    "vehicle": "Vehicle", "property": "Property / land", "title_deed": "Title deed", "household": "Household items",
    "business_asset": "Business asset", "other": "Other",
}


def photos_to_items(apps, schema_editor):
    """Each (client, category, caption) group of photos becomes one collateral item."""
    Photo = apps.get_model("members", "CollateralPhoto")
    Item = apps.get_model("members", "MemberCollateral")
    groups = {}
    for p in Photo.objects.filter(item__isnull=True).order_by("uploaded_at", "id"):
        k = (p.member_id, p.category, (p.caption or "").strip())
        groups.setdefault(k, []).append(p)
    for (member_id, category, caption), photos in groups.items():
        ctype = LEGACY.get(category, category or "other")
        item = Item.objects.create(
            member_id=member_id, type=ctype, name=(caption or LABELS.get(category, "Collateral"))[:200],
            created_by_id=photos[0].uploaded_by_id,
        )
        Photo.objects.filter(pk__in=[p.pk for p in photos]).update(item=item, category=ctype)


class Migration(migrations.Migration):

    dependencies = [
        ("members", "0024_member_sms_promotions_opt_out"),
        ("tenant_accounts", "0012_alter_tenantuser_role"),
    ]

    operations = [
        migrations.CreateModel(
            name="MemberCollateral",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("type", models.CharField(default="other", max_length=20)),
                ("name", models.CharField(max_length=200)),
                ("serial_number", models.CharField(blank=True, default="", max_length=100)),
                ("value_new", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ("value_second_hand", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ("forced_sale_value", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ("status", models.CharField(choices=[
                    ("with_borrower", "With the borrower"), ("held", "Held by us"),
                    ("released", "Released to the borrower"), ("repossessed", "Repossessed"), ("sold", "Sold"),
                ], default="with_borrower", max_length=20)),
                ("condition", models.CharField(blank=True, default="", max_length=50)),
                ("description", models.TextField(blank=True, default="")),
                ("details", models.JSONField(blank=True, default=dict)),
                ("custom_fields", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="+", to="tenant_accounts.tenantuser")),
                ("member", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name="collateral_items", to="members.member")),
            ],
            options={"ordering": ["created_at", "id"]},
        ),
        migrations.AddField(
            model_name="collateralphoto",
            name="item",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name="photos", to="members.membercollateral"),
        ),
        migrations.AlterField(
            model_name="collateralphoto",
            name="category",
            field=models.CharField(default="other", max_length=50),
        ),
        migrations.RunPython(photos_to_items, migrations.RunPython.noop),
    ]
