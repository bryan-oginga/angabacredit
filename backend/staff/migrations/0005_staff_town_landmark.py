from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("staff", "0004_staff_identity_fields"),
    ]

    operations = [
        # Replaced by town + landmark before 0004 ever shipped, so no data to carry over.
        migrations.RemoveField(
            model_name="staff",
            name="address",
        ),
        migrations.AddField(
            model_name="staff",
            name="town",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="staff",
            name="landmark",
            field=models.CharField(blank=True, default="", help_text="Nearest landmark, to help find them.", max_length=150),
        ),
    ]
