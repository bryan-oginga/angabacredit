from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0017_kopokopo_provider_fields'),
    ]

    operations = [
        migrations.CreateModel(
            name='MemberAccountType',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=80)),
                ('code', models.CharField(help_text="Typed after '#' on the paybill, e.g. REPO", max_length=10, unique=True)),
                ('description', models.CharField(blank=True, default='', max_length=255)),
                ('is_active', models.BooleanField(default=True, help_text='Inactive: paybill no longer routes to it; balances stay')),
                ('ledger_account_code', models.CharField(blank=True, default='', max_length=10)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'ordering': ['name']},
        ),
        migrations.AddField(
            model_name='memberwalletaccount',
            name='account_type',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='accounts', to='finance.memberaccounttype'),
        ),
        migrations.AddConstraint(
            model_name='memberwalletaccount',
            constraint=models.UniqueConstraint(condition=models.Q(('account_type__isnull', False)),
                                               fields=('member', 'account_type'), name='one_member_account_per_type'),
        ),
        migrations.AddField(
            model_name='reconciliationaction',
            name='from_account_type',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='+', to='finance.memberaccounttype'),
        ),
        migrations.AddField(
            model_name='reconciliationaction',
            name='to_account_type',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='+', to='finance.memberaccounttype'),
        ),
        migrations.AlterField(
            model_name='reconciliationaction',
            name='kind',
            field=models.CharField(choices=[
                ('allocate_to_loan', 'Assign payment to a loan'),
                ('allocate_to_wallet', "Assign payment to a member's balance"),
                ('refund_suspense', 'Refund unmatched payment'),
                ('wallet_to_loan', 'Apply member balance to a loan'),
                ('wallet_to_wallet', 'Transfer member balance'),
                ('wallet_refund', 'Refund member balance'),
                ('reverse_repayment', 'Reverse a repayment'),
                ('move_repayment', 'Move a repayment to another loan'),
                ('repayment_to_account', 'Move a repayment to an account'),
            ], max_length=30),
        ),
    ]
