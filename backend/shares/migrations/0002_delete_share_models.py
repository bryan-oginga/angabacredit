from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('shares', '0001_initial'),
    ]

    operations = [
        migrations.DeleteModel(name='ShareLedger'),
        migrations.DeleteModel(name='ShareAccount'),
    ]
