# members/views/update_member.py
from django.contrib import messages
from django.shortcuts import redirect, render, get_object_or_404
from django.views import View
from loans.forms.update_loan import UpdateLoanForm
from loans.services.loan_update_service import LoanUpdateService
from loans.models.loan_application import LoanApplication


class UpdateLoanView(View):
    template_name = "tenants/update_loan.html"

    def get(self, request, loan_id, *args, **kwargs):
        loan = get_object_or_404(LoanApplication, id=loan_id)
        form = UpdateLoanForm(instance=loan, tenant=request.tenant)
        return render(request, self.template_name, {"form": form, "loan": loan})

    def post(self, request, loan_id, *args, **kwargs):
        member = get_object_or_404(LoanApplication, id=loan_id)
        form = UpdateLoanForm(
            request.POST,
            request.FILES,
            instance=member,
            tenant=request.tenant,
        )
        if form.is_valid():
            try:
                LoanUpdateService.update_from_form(form, tenant=request.tenant)
                messages.success(request, "✅ Loan updated successfully!")
                return redirect("dashboard:loan_application_list")
            except Exception as e:
                form.add_error(None, str(e))
        return render(request, self.template_name, {"form": form, "member": member})
