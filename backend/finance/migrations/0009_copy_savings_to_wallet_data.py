from django.db import migrations


def copy_savings_to_wallet(apps, schema_editor):
    """
    One-time copy of every existing SavingsAccount/SavingsLedger row into the
    new MemberWalletAccount/WalletLedgerEntry tables, preserving member,
    account_number, balances, and MpesaC2BTransaction links. The old
    savings.* tables are dropped in a later migration, only after this copy
    has run — see savings/migrations/0003_delete_savings_models.py.
    """
    SavingsAccount = apps.get_model('savings', 'SavingsAccount')
    SavingsLedger = apps.get_model('savings', 'SavingsLedger')
    MemberWalletAccount = apps.get_model('finance', 'MemberWalletAccount')
    WalletLedgerEntry = apps.get_model('finance', 'WalletLedgerEntry')

    account_id_map = {}
    for old in SavingsAccount.objects.all():
        new = MemberWalletAccount.objects.create(
            member_id=old.member_id,
            account_number=old.account_number,
            balance=old.balance,
            total_credits=old.total_deposits,
            total_debits=old.total_withdrawals,
        )
        account_id_map[old.id] = new.id

    for old in SavingsLedger.objects.all():
        WalletLedgerEntry.objects.create(
            account_id=account_id_map[old.account_id],
            transaction_type=old.transaction_type,
            amount=old.amount,
            balance_before=old.balance_before,
            balance_after=old.balance_after,
            description=old.description,
            transaction_date=old.transaction_date,
            mpesa_receipt=old.mpesa_receipt,
            c2b_transaction_id=old.c2b_transaction_id,
            reference=old.reference,
        )


def noop_reverse(apps, schema_editor):
    # Irreversible by design: reversing would need to distinguish rows
    # copied by this migration from any real wallet activity that happened
    # afterward. Rollback for this pass relies on the pre-flight database
    # backup, not a migration-level reverse.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0008_create_member_wallet'),
        ('savings', '0002_savingsaccount_total_withdrawals_and_more'),
    ]

    operations = [
        migrations.RunPython(copy_savings_to_wallet, noop_reverse),
    ]
