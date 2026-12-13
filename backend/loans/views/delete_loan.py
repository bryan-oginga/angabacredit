from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import get_object_or_404,redirect
from loans.models.loan_application import LoanApplication


@csrf_exempt
@require_POST
def delete_loan_view(request, loan_id):
    loan = get_object_or_404(LoanApplication, id=loan_id)
    loan.delete()
    return redirect('dashboard:loan_application_list')
