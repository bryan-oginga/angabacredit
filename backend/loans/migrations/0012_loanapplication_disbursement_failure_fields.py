from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0011_loanproduct_processing_fee_loanapplication_processing_fee_nullable'),
    ]

    operations = [
        migrations.AddField(
            model_name='loanapplication',
            name='disbursement_failed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='loanapplication',
            name='disbursement_failure_code',
            field=models.CharField(blank=True, default='', max_length=50),
        ),
    ]
