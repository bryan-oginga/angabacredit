from django.db import migrations, models


def _coord():
    return models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)


class Migration(migrations.Migration):

    dependencies = [
        ("members", "0018_member_referral_fields"),
    ]

    operations = [
        migrations.AddField(model_name="member", name="home_latitude", field=_coord()),
        migrations.AddField(model_name="member", name="home_longitude", field=_coord()),
        migrations.AddField(model_name="member", name="business_latitude", field=_coord()),
        migrations.AddField(model_name="member", name="business_longitude", field=_coord()),
    ]
