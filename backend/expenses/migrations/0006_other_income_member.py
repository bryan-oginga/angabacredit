import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('expenses', '0005_other_income'),
        ('finance', '0018_member_account_types'),
        ('members', '0026_registration_fee_mode'),
    ]

    operations = [
        migrations.AddField(
            model_name='otherincome',
            name='member',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='other_incomes', to='members.member'),
        ),
        migrations.AddField(
            model_name='otherincome',
            name='c2b_transaction',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='other_income', to='finance.mpesac2btransaction'),
        ),
        migrations.AddField(
            model_name='otherincome',
            name='suspense_item',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='other_income', to='finance.suspenseitem'),
        ),
    ]
