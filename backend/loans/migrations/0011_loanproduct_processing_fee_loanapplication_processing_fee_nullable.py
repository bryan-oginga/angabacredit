from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0010_alter_loanproduct_loan_duration'),
    ]

    operations = [
        # Add optional processing_fee to LoanProduct
        migrations.AddField(
            model_name='loanproduct',
            name='processing_fee',
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text='Flat processing fee charged per loan. Overrides the tenant-wide default when set.',
                max_digits=14,
                null=True,
            ),
        ),
        # Make LoanApplication.processing_fee nullable so None means "use default"
        migrations.AlterField(
            model_name='loanapplication',
            name='processing_fee',
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                default=None,
                max_digits=14,
                null=True,
            ),
        ),
    ]
