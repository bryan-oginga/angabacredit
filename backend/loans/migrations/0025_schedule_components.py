from django.db import migrations, models


class Migration(migrations.Migration):
    """Nullable columns only — existing rows stay as they are (NULL)."""

    dependencies = [
        ('loans', '0024_calendarevent'),
    ]

    operations = [
        migrations.AddField(
            model_name='loanrepaymentschedule',
            name='principal_due',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name='loanrepaymentschedule',
            name='interest_due',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name='loanrepaymentschedule',
            name='fee_due',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
    ]
