from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct


class LoanUpdateService:
    @classmethod
    def update_from_form(cls, form, tenant):
        applicant = form.cleaned_data["applicant"]
        loan_product = form.cleaned_data.get("loan_product")
        loan_status = form.cleaned_data.get("loan_status")
        principal_amount = form.cleaned_data["principal_amount"]

        try:
            with transaction.atomic():
                loan = form.save(commit=False)
                loan.applicant = applicant
                loan.loan_product = loan_product
                loan.loan_status = loan_status
                loan.principal_amount = principal_amount
                loan.save()  # will auto-calc loan details
                return loan
        except IntegrityError:
            raise ValidationError("A loan with similar details already exists.")
