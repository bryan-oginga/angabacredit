from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0060_payment_account_formats'),
    ]

    operations = [
        migrations.AddField(
            model_name='financialsettings',
            name='registration_fee_collection',
            field=models.CharField(choices=[('upfront', 'Upfront only — paid before activation'), ('loan', "Through the client's first loan"), ('either', 'Either — chosen per client at registration')], default='upfront', max_length=10),
        ),
        migrations.AddField(
            model_name='financialsettings',
            name='registration_fee_loan_recovery',
            field=models.CharField(choices=[('deduct', 'Deduct from the payout (net-payout products)'), ('repay', 'Add to what the client repays')], default='deduct', help_text='Through a loan on a net-payout product. Full-payout products always add it to the repayment.', max_length=10),
        ),
        migrations.AddField(
            model_name='financialsettings',
            name='registration_fee_loan_placement',
            field=models.CharField(choices=[('first', 'With the first installment'), ('spread', 'Spread across all installments')], default='first', help_text='Where the fee sits in the schedule when the client repays it.', max_length=10),
        ),
    ]
