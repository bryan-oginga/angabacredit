from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('notifications', '0004_alter_inappnotification_event_type'),
    ]

    operations = [
        migrations.AddField(
            model_name='inappnotification',
            name='is_dismissed',
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name='inappnotification',
            name='dismissed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
