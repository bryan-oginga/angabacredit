from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0065_required_guarantor_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='governancesettings',
            name='credit_admins_own_collection_sheet',
            field=models.BooleanField(default=False, help_text="Credit admins' collection sheets show only the loans assigned to them."),
        ),
    ]
