from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0055_upfront_processing_fee'),
    ]

    operations = [
        migrations.AddField(
            model_name='loanproduct',
            name='in_duplum',
            field=models.CharField(
                choices=[('statutory', 'Statutory (Banking Act s.44A)'),
                         ('strict', 'Strict: total charges never above the principal'),
                         ('off', 'Off')],
                default='statutory', max_length=10,
                help_text="statutory = after a loan is non-performing, new interest/fees/penalties stop at the principal "
                          "owed then; strict = all charges over the loan's life stop at the principal; off = no cap."),
        ),
        migrations.AddField(
            model_name='loanapplication',
            name='in_duplum_npl_on',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='loanapplication',
            name='in_duplum_principal',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
    ]
