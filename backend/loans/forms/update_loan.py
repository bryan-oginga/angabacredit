from django import forms
from django.core.exceptions import ValidationError
from loans.models.loan_application import LoanApplication


class UpdateLoanForm(forms.ModelForm):

    def __init__(self, *args, **kwargs):
        self.tenant = kwargs.pop("tenant", None)  
        super().__init__(*args, **kwargs)

    class Meta:
        model = LoanApplication
        fields = ["applicant","principal_amount","loan_product", "loan_status",]
        widgets = {
            "applicant": forms.Select(attrs={"class": "form-control radius-8 form-select"}),
            "principal_amount": forms.NumberInput(attrs={"class": "form-control wizard-required", "placeholder": "Enter Principal Amount"}),
            "loan_product": forms.Select(attrs={"class": "form-control radius-8 form-select"}),
            "loan_status": forms.Select(attrs={"class": "form-control radius-8 form-select"}),
        }


    def clean_principal_amount(self):
        principal_amount = self.cleaned_data.get("principal_amount")
        if principal_amount is not None and principal_amount <= 0:
            raise ValidationError("Principal amount must be greater than zero.")
        if principal_amount is None:
            raise ValidationError("This field is required.")
        if principal_amount > self.loan_product.maximum_loan_amount:
            raise ValidationError(f"Principal amount cannot exceed the maximum limit of {self.loan_product.maximum_loan_amount}.")
        if principal_amount < self.loan_product.minimum_loan_amount:
            raise ValidationError(f"Principal amount cannot be less than the minimum limit of {self.loan_product.minimum_loan_amount}.")
        return principal_amount