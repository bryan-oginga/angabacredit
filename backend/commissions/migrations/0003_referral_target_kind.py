from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commissions', '0002_loan_cleared_commission'),
    ]

    operations = [
        migrations.AlterField(
            model_name='commission',
            name='kind',
            field=models.CharField(choices=[('referral', 'New client'), ('target_bonus', 'Monthly target bonus'), ('loan_cleared', 'Loan cleared'), ('referral_target', 'Referral target reached')], default='referral', max_length=20),
        ),
    ]
