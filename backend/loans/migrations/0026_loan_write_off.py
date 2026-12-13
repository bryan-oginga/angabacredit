from django.db import migrations, models


class Migration(migrations.Migration):
    """New status choice (no DB change) + two nullable columns — existing rows untouched."""

    dependencies = [
        ('loans', '0025_schedule_components'),
    ]

    operations = [
        migrations.AlterField(
            model_name='loanapplication',
            name='loan_status',
            field=models.CharField(choices=[('Pending', 'Pending'), ('Approved', 'Approved'), ('Disbursing', 'Disbursing'), ('Disbursed', 'Disbursed'), ('Active', 'Active'), ('Rejected', 'Rejected'), ('Closed', 'Closed'), ('Disbursement_Failed', 'Disbursement Failed'), ('Written_Off', 'Written Off')], db_index=True, default='Pending', max_length=30),
        ),
        migrations.AddField(
            model_name='loanapplication',
            name='written_off_on',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='loanapplication',
            name='written_off_amount',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
    ]
