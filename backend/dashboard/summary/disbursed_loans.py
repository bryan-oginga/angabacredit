from loans.models.loan_application import LoanApplication
from django.db.models import Sum, F, Q

def get_disbursed_loans():
    disbursed_loans = LoanApplication.objects.filter(status='disbursed').aggregate(summary=Sum('principal_amount'))['summary'] or 0
    return disbursed_loans  