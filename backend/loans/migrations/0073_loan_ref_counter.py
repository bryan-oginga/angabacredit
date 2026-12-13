from django.db import migrations, models


def seed(apps, schema_editor):
    """Start from the numbers in use, so a loan deleted later doesn't free its number."""
    from loans.models.loan_ref_counter import highest_ref
    LoanApplication = apps.get_model("loans", "LoanApplication")
    Counter = apps.get_model("loans", "LoanRefCounter")
    years = {ref[2:4] for ref in LoanApplication.objects.filter(
        application_ref__regex=r"^LN[0-9]{5,8}$").values_list("application_ref", flat=True)}
    for year in years:
        Counter.objects.get_or_create(year=year, defaults={"last": highest_ref(LoanApplication, year)})


class Migration(migrations.Migration):

    dependencies = [("loans", "0072_loan_charges_frozen")]

    operations = [
        migrations.CreateModel(
            name="LoanRefCounter",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("year", models.CharField(max_length=2, unique=True)),
                ("last", models.PositiveIntegerField(default=0)),
            ],
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
