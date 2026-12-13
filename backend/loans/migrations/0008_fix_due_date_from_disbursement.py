"""
Data migration: recompute due_date for all disbursed/active/closed loans
using the authoritative formula:
    due_date = disbursement_date.date() + timedelta(days=loan_product.loan_duration)

Loans without a disbursement_date are left untouched.
"""
from datetime import timedelta
from django.db import migrations


def fix_due_dates(apps, schema_editor):
    LoanApplication = apps.get_model("loans", "LoanApplication")

    disbursed_statuses = {"Disbursed", "Active", "Closed"}

    qs = (
        LoanApplication.objects
        .filter(loan_status__in=disbursed_statuses)
        .exclude(disbursement_date__isnull=True)
        .select_related("loan_product")
    )

    updated = 0
    for loan in qs.iterator(chunk_size=200):
        correct_due = loan.disbursement_date.date() + timedelta(
            days=loan.loan_product.loan_duration
        )
        if loan.due_date != correct_due:
            loan.due_date = correct_due
            loan.save(update_fields=["due_date"])
            updated += 1

    if updated:
        print(f"\n  [fix_due_dates] Updated due_date on {updated} loan(s).")


def reverse_fix(apps, schema_editor):
    pass  # non-destructive — no safe reverse


class Migration(migrations.Migration):

    dependencies = [
        ("loans", "0007_loanproduct_loan_type"),
    ]

    operations = [
        migrations.RunPython(fix_due_dates, reverse_code=reverse_fix),
    ]
