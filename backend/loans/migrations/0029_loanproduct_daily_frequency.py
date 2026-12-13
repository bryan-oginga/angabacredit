from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0028_per_loan_terms'),
    ]

    operations = [
        migrations.AlterField(
            model_name='loanproduct',
            name='installment_frequency',
            field=models.PositiveIntegerField(choices=[(1, 'Daily'), (7, 'Weekly'), (14, 'Bi-Weekly'), (30, 'Monthly')], default=7),
        ),
    ]
