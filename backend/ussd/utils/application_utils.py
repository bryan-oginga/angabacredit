from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct

def check_pending_application(applicant):
    """Check if the member has any pending loan applications."""
    return LoanApplication.objects.filter(
        loan_status=LoanApplication.LoanStatus.PENDING, applicant=applicant
    ).exists()

def check_active_loan(applicant):
    return LoanApplication.objects.filter(
        applicant=applicant,
        loan_status__in=LoanApplication.ACTIVE_STATUSES,
    ).exclude(loan_status=LoanApplication.LoanStatus.PENDING).exists()

def update_member_loan_limit(applicant):
    """Update the member's loan limit based on active loans."""
    active_loans = LoanApplication.objects.filter(
        applicant=applicant,
        loan_status__in=LoanApplication.ACTIVE_STATUSES,
    ).exclude(loan_status=LoanApplication.LoanStatus.PENDING)
    total_active_loan_amount = sum(loan.principal_amount for loan in active_loans)
    applicant.loan_limit = max(0, applicant.loan_limit - total_active_loan_amount)
    applicant.save(update_fields=['loan_limit'])