from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0009_copy_savings_to_wallet_data'),
    ]

    operations = [
        migrations.AlterField(
            model_name='generalledger',
            name='transaction_type',
            field=models.CharField(choices=[('DISBURSEMENT', 'Loan Disbursement'), ('REPAYMENT', 'Loan Repayment'), ('MANUAL_REPAYMENT', 'Manual Repayment'), ('FEE', 'Fee/Charge'), ('REFUND', 'Refund'), ('ADJUSTMENT', 'Balance Adjustment'), ('REVERSAL', 'Reversal'), ('SAVINGS', 'Wallet Credit'), ('WITHDRAWAL', 'Wallet Debit')], max_length=30),
        ),
    ]
