from finance.models.b2c_transactions import MpesaB2CTransaction
from finance.models.c2b_transactions import MpesaC2BTransaction as  MpesaTransaction
from django.db import models
from expenses.models import Expense
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from loans.models.loan_application import LoanApplication


def get_loan_portfolio_report():
    total_loans_disbursed = MpesaB2CTransaction.objects.filter(
        status=MpesaB2CTransaction.TransactionStatus.COMPLETED
    ).count()
    
    total_loan_amount_disbursed = MpesaB2CTransaction.objects.filter(
        status=MpesaB2CTransaction.TransactionStatus.COMPLETED
    ).aggregate(models.Sum('amount'))['amount__sum'] or 0.00
    
    return {
        "total_loans_disbursed": total_loans_disbursed,
        "total_loan_amount_disbursed": total_loan_amount_disbursed,
    }
    
def get_collection_report():
    total_collections = MpesaTransaction.objects.filter(
        transaction_type=MpesaTransaction.TransactionType.C2B,
        status=MpesaTransaction.TransactionStatus.COMPLETED
    ).count()
    
    total_collection_amount = MpesaTransaction.objects.filter(
        transaction_type=MpesaTransaction.TransactionType.C2B,
        status=MpesaTransaction.TransactionStatus.COMPLETED
    ).aggregate(models.Sum('amount'))['amount__sum'] or 0.00
    
    return {
        "total_collections": total_collections,
        "total_collection_amount": total_collection_amount,
    }
    
def get_expense_report():
    total_expenses = Expense.objects.count()
    
    total_expense_amount = Expense.objects.aggregate(models.Sum('amount'))['amount__sum'] or 0.00
    
    return {
        "total_expenses": total_expenses,
        "total_expense_amount": total_expense_amount,
    }
    
def get_financial_summary():
    loan_report = get_loan_portfolio_report()
    collection_report = get_collection_report()
    expense_report = get_expense_report()
    
    return {
        "loan_report": loan_report,
        "collection_report": collection_report,
        "expense_report": expense_report,
    }
    
def get_revenue_report():
    total_revenue = MpesaTransaction.objects.filter(
        transaction_type=MpesaTransaction.TransactionType.C2B,
        status=MpesaTransaction.TransactionStatus.COMPLETED
    ).aggregate(models.Sum('amount'))['amount__sum'] or 0.00
    
    return {
        "total_revenue": total_revenue,
    }
    
def get_overall_financial_health():
    financial_summary = get_financial_summary()
    revenue_report = get_revenue_report()
    
    total_income = financial_summary['collection_report']['total_collection_amount'] + revenue_report['total_revenue']
    total_expenses = financial_summary['expense_report']['total_expense_amount'] + financial_summary['loan_report']['total_loan_amount_disbursed']
    
    net_profit = total_income - total_expenses
    
    return {
        "total_income": total_income,
        "total_expenses": total_expenses,
        "net_profit": net_profit,
    }
    
# Example usage in a view
@login_required
def dashboard_report_view(request):
    financial_health = get_overall_financial_health()
    context = {
        "financial_health": financial_health,
        "financial_summary": get_financial_summary(),
        "revenue_report": get_revenue_report(),
    }
    return render(request, 'tenants/dashboard.html', context)

@login_required
def loan_portfolio_view(request):
    report = get_loan_portfolio_report()
    context = {
        "report": report,
    }
    return render(request, 'reports/loan_portfolio.html', context)


@login_required
def revenue_report_view(request):
    report = get_revenue_report()
    context = {
        "report": report,
    }
    return render(request, 'reports/revenue_report.html', context)

@login_required
def expense_report_view(request):
    report = get_expense_report()
    context = {
        "report": report,
    }
    return render(request, 'reports/expense_report.html', context)



