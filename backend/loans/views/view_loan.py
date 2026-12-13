  
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import DetailView
from django.shortcuts import get_object_or_404
from loans.models import LoanApplication

class ViewLoanApplicationView(LoginRequiredMixin, DetailView):
    model = LoanApplication
    template_name = "tenants/view_loan.html"
    context_object_name = "loan_application"

    def get_object(self):
        loan_id = self.kwargs.get("loan_id")
        return get_object_or_404(LoanApplication, id=loan_id)
    
    
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        loan = self.get_object()
        context["title"] = "View Loan Application"
        context["member"] = loan.applicant
        context["loan"] = loan
        return context
