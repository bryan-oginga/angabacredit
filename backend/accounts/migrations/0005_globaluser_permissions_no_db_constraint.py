from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("accounts", "0004_globaluser_tenant_schema"),
    ]

    operations = [
        migrations.AlterField(
            model_name="globaluser",
            name="user_permissions",
            field=models.ManyToManyField(
                blank=True,
                db_constraint=False,
                help_text="Specific permissions for this user.",
                related_name="user_set",
                related_query_name="user",
                to="auth.permission",
                verbose_name="user permissions",
            ),
        ),
    ]
