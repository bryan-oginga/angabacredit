from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0065_loan_topup'),
    ]

    operations = [
        migrations.AddField(
            model_name='loanapplication',
            name='topup_payoff_mode',
            field=models.CharField(blank=True, default='principal', max_length=10),
        ),
    ]
