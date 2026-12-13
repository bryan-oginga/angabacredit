from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("clients", "0004_add_plan_slug"),
        ("finance", "0003_alter_generalledger_transaction_type"),
    ]

    operations = [
        migrations.AlterField(
            model_name="mpesab2ctransaction",
            name="tenant",
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name="b2c_transactions",
                to="clients.client",
            ),
        ),
    ]
