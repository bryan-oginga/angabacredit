from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0039_alter_loanauditlog_event_type'),
    ]

    operations = [
        migrations.AlterField(
            model_name='loanauditlog',
            name='event_type',
            field=models.CharField(choices=[('approved', 'Approved'), ('rejected', 'Rejected'), ('disbursed', 'Disbursed'), ('rolled_over', 'Rolled Over'), ('early_repayment_discount', 'Early Repayment Discount'), ('penalty_applied', 'Penalty Applied'), ('penalty_waived', 'Penalty Waived'), ('fee_charged', 'Fee Charged'), ('repayment', 'Repayment'), ('status_changed', 'Status Changed'), ('flagged_for_review', 'Flagged For Review'), ('stk_push_sent', 'M-Pesa Prompt Sent')], db_index=True, max_length=50),
        ),
    ]
