from django.views.generic.edit import FormView
from django.urls import reverse_lazy
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.contrib.auth.mixins import LoginRequiredMixin

from loans.forms.loan_application import LoanApplicationForm


class AddLoanApplicationView(LoginRequiredMixin, FormView):
    template_name = "tenants/add_loan.html"
    form_class = LoanApplicationForm
    success_url = reverse_lazy("dashboard:loan_application_list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["tenant"] = connection.tenant
        return context

    def form_valid(self, form):
        try:
            loan_app = form.save(commit=False)

            # Generate reference
            loan_app.generate_application_ref()

            # Default interest rate from product if missing
            if not loan_app.interest_rate and loan_app.loan_product:
                loan_app.interest_rate = getattr(loan_app.loan_product, "interest_rate", None)

            loan_app.save()

            messages.success(
                self.request,
                f"Loan application {loan_app.application_ref} submitted successfully."
            )
            return super().form_valid(form)

        except ValidationError as e:
            if hasattr(e, "message_dict"):
                for field, errors in e.message_dict.items():
                    form.add_error(field if field != "__all__" else None, errors)
            else:
                form.add_error(None, str(e))
            messages.error(self.request, "Validation error. Please check the form.")
            return self.form_invalid(form)

        except IntegrityError:
            form.add_error("application_ref", "Duplicate application reference. Please retry.")
            messages.error(self.request, "A duplicate application reference occurred. Please try again.")
            return self.form_invalid(form)

        except Exception as e:
            form.add_error(None, f"Unexpected error: {str(e)}")
            messages.error(self.request, f"Unexpected error: {str(e)}")
            return self.form_invalid(form)
