from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('expenses', '0007_expenses_to_main_branch'),
    ]

    operations = [
        migrations.AlterField(
            model_name='otherincome',
            name='received_into',
            field=models.CharField(choices=[('MPESA', 'MTN Mobile Money'), ('AIRTEL', 'Airtel Money'), ('BANK', 'Bank'), ('CASH', 'Cash')], default='MPESA', max_length=10),
        ),
    ]
