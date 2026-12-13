# loans/views/list_views.py
from django.shortcuts import render
from django.db import connection
from django.contrib.auth.decorators import login_required

from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.forms.loan_application import LoanApplicationForm
from loans.forms.loan_product import LoanProductForm


@login_required
def loan_application_list(request):
    """Display all loan applications with creation form."""
    tenant = getattr(connection, "tenant", None)
    schema_name = tenant.schema_name if tenant else "public"

    loan_applications = LoanApplication.objects.all()
    form = LoanApplicationForm()

    context = {
        "loan_applications": loan_applications,
        "tenant": schema_name,
        "form": form,   # for creating new loan applications
    }
    return render(request, "tenants/loan_application_list.html", context)


@login_required
def loan_product_list(request):
    """Display all loan products with creation form."""
    tenant = getattr(connection, "tenant", None)
    schema_name = tenant.schema_name if tenant else "public"

    loan_products = LoanProduct.objects.all()
    form = LoanProductForm()

    context = {
        "loan_products": loan_products,
        "tenant": schema_name,
        "form": form,   # for creating new loan products
    }
    return render(request, "tenants/loan_product_list.html", context)

@login_required
def pending_loan_applications(request):
    """Display all pending loan applications."""
    tenant = getattr(connection, "tenant", None)
    schema_name = tenant.schema_name if tenant else "public"

    # Was filter(status='pending') — LoanApplication has no 'status' field
    # (it's 'loan_status'), so every real request to this view raised
    # FieldError before rendering anything.
    pending_loans = LoanApplication.objects.filter(loan_status=LoanApplication.LoanStatus.PENDING)

    context = {
        "pending_loans": pending_loans,
        "tenant": schema_name,
    }
    return render(request, "tenants/pending_loans.html", context)

@login_required
def overdue_loans(request):
    """Display all overdue loans."""
    tenant = getattr(connection, "tenant", None)
    schema_name = tenant.schema_name if tenant else "public"

    overdue_loans = LoanApplication.objects.filter(is_overdue=True)

    context = {
        "overdue_loans": overdue_loans,
        "tenant": schema_name,
    }
    return render(request, "tenants/overdue_loans.html", context)
