from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('savings', '0002_savingsaccount_total_withdrawals_and_more'),
        # Must run after the data copy so no SavingsAccount/SavingsLedger
        # rows are dropped before they've been copied to
        # finance.MemberWalletAccount/WalletLedgerEntry.
        ('finance', '0009_copy_savings_to_wallet_data'),
    ]

    operations = [
        migrations.DeleteModel(name='SavingsLedger'),
        migrations.DeleteModel(name='SavingsAccount'),
    ]
