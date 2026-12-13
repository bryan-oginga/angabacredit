from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('commissions', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='commission',
            name='kind',
            field=models.CharField(choices=[('referral', 'New client'), ('target_bonus', 'Monthly target bonus'), ('loan_cleared', 'Loan cleared')], default='referral', max_length=20),
        ),
        migrations.AddConstraint(
            model_name='commission',
            constraint=models.UniqueConstraint(condition=models.Q(('kind', 'loan_cleared')), fields=('loan',), name='commission_once_per_cleared_loan'),
        ),
    ]
