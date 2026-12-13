import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0063_product_extension'),
        ('members', '0025_member_collateral_items'),
    ]

    operations = [
        migrations.AddField(
            model_name='member',
            name='registration_fee_mode',
            field=models.CharField(blank=True, choices=[('', 'Not chosen'), ('upfront', 'Paid upfront'), ('loan', 'Through first loan')], default='', max_length=10),
        ),
        migrations.AddField(
            model_name='member',
            name='registration_fee_loan',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='loans.loanapplication'),
        ),
    ]
