from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('automations', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='scheduledjob',
            name='reminder_days_before',
            field=models.JSONField(blank=True, help_text='Days before the due date to remind, e.g. [7, 2]. Null = [days_before_due]; [] = none.', null=True),
        ),
        migrations.AddField(
            model_name='scheduledjob',
            name='remind_on_due_day',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='scheduledjob',
            name='overdue_reminders_enabled',
            field=models.BooleanField(default=False, help_text='Remind clients who are behind on a live loan.'),
        ),
        migrations.AddField(
            model_name='scheduledjob',
            name='overdue_start_days',
            field=models.PositiveSmallIntegerField(default=1, help_text='First missed-payment reminder once the oldest unpaid installment is this many days overdue.'),
        ),
        migrations.AddField(
            model_name='scheduledjob',
            name='overdue_every_days',
            field=models.PositiveSmallIntegerField(default=1, help_text='Then repeat every N days (1 = daily) until the client catches up.'),
        ),
    ]
