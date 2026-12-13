from django.db import migrations, models


class Migration(migrations.Migration):
    """
    Membership numbers grow (PR0001, PR0002 …) instead of being random.
    Runs in every tenant schema, so each workspace gets its own sequence.
    """

    dependencies = [
        ("members", "0016_member_registered_by_and_more"),
    ]

    operations = [
        migrations.RunSQL(
            "CREATE SEQUENCE IF NOT EXISTS members_membership_number_seq",
            "DROP SEQUENCE IF EXISTS members_membership_number_seq",
        ),
        migrations.AlterField(
            model_name="member",
            name="membership_number",
            field=models.CharField(blank=True, db_index=True, help_text="Unique auto-generated membership number",
                                   max_length=20, unique=True),
        ),
    ]
