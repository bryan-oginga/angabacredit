"""
Every expense belongs to a branch. Expenses saved with none (recorded by staff
without a branch, or on single-branch plans) move to the Main Branch, along
with their journal entries. Reports already counted them under Main, so no
total changes.
"""
from django.db import migrations

MAIN_BRANCH_CODE = "MAIN"


def forwards(apps, schema_editor):
    Expense = apps.get_model("expenses", "Expense")
    unbranched = Expense.objects.filter(branch__isnull=True)
    ids = [str(pk) for pk in unbranched.values_list("pk", flat=True)]
    if not ids:
        return
    Branch = apps.get_model("branch", "Branch")
    main, _ = Branch.objects.get_or_create(code=MAIN_BRANCH_CODE,
                                           defaults={"name": "Main Branch", "is_active": True})
    unbranched.update(branch=main)
    JournalEntry = apps.get_model("finance", "JournalEntry")
    JournalEntry.objects.filter(source_type="expense", source_id__in=ids, branch__isnull=True).update(branch=main)


class Migration(migrations.Migration):

    dependencies = [
        ("expenses", "0006_other_income_member"),
        ("branch", "0001_initial"),
        ("finance", "0018_member_account_types"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
