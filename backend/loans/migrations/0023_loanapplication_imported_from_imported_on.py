from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('loans', '0022_loanapplication_approved_by'),
    ]

    operations = [
        migrations.AddField(
            model_name='loanapplication',
            name='imported_from',
            field=models.CharField(blank=True, default='', max_length=30),
        ),
        migrations.AddField(
            model_name='loanapplication',
            name='imported_on',
            field=models.DateField(blank=True, null=True),
        ),
    ]
