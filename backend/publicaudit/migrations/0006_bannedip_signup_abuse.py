from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('publicaudit', '0005_delivery_log'),
    ]

    operations = [
        migrations.AlterField(
            model_name='bannedip',
            name='reason',
            field=models.CharField(choices=[('scanner', 'Probed for secrets/exploits'), ('repeated_lockout', 'Locked out repeatedly'), ('username_spray', 'Guessed many usernames'), ('signup_abuse', 'Fake sign-ups (bad emails, scripts)'), ('manual', 'Banned by hand')], max_length=30),
        ),
    ]
