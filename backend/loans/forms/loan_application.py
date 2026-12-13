# loans/forms/loan_application.py
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from decimal import Decimal, ROUND_HALF_UP
from loans.models import LoanApplication
from members.models import Member
from loans.models.loan_product import LoanProduct
from settings.utils import tenant_currency_code as _cur

class LoanApplicationForm(forms.ModelForm):
    class Meta:
        model = LoanApplication
        fields = [
            "applicant",
            "loan_product", 
            "principal_amount",
        ]
        widgets = {
            "applicant": forms.Select(attrs={"class": "form-control"}),
            "loan_product": forms.Select(attrs={"class": "form-control"}),
            "principal_amount": forms.NumberInput(attrs={
                "class": "form-control",
                "step": "0.01",
                "min": "1",
                "placeholder": "Enter loan amount"
            }),
        }

    def __init__(self, *args, **kwargs):
        # Remove tenant parameter if passed - not needed in form
        self.tenant = kwargs.pop('tenant', None)
        super().__init__(*args, **kwargs)
        
        # Filter only activated members with proper validation
        self.fields['applicant'].queryset = Member.objects.filter(
            is_activated=True,
            tenant_user__is_active=True
        ).select_related('tenant_user')
        
        # Filter only active loan products
        self.fields['loan_product'].queryset = LoanProduct.objects.filter(
            is_active=True
        )
 
    def clean_principal_amount(self):
        amount = self.cleaned_data.get("principal_amount")
        
        if not amount:
            raise ValidationError("Principal amount is required.")
            
        if amount <= 0:
            raise ValidationError("Principal amount must be greater than zero.")
        
        # Convert to Decimal for consistency
        if not isinstance(amount, Decimal):
            amount = Decimal(str(amount))
            
        return amount

    def clean_loan_product(self):
        loan_product = self.cleaned_data.get("loan_product")
        
        if not loan_product:
            raise ValidationError("Please select a loan product.")
            
        if not getattr(loan_product, "is_active", True):
            raise ValidationError("Selected loan product is not active.")
            
        return loan_product

    def clean_applicant(self):
        applicant = self.cleaned_data.get("applicant")
        
        if not applicant:
            raise ValidationError("Please select an applicant.")
            
        # Check if member is activated
        if not applicant.is_activated:
            raise ValidationError("Client account is not activated.")

        # Check if tenant_user is active
        if not applicant.tenant_user.is_active:
            raise ValidationError("Client's user account is not active.")

        # Check if member has required information
        if not applicant.phone_number:
            raise ValidationError("Client must have a valid phone number.")
            
        return applicant

    def clean(self):
        cleaned_data = super().clean()
        applicant = cleaned_data.get("applicant")
        amount = cleaned_data.get("principal_amount")
        loan_product = cleaned_data.get("loan_product")
        
        if not applicant or not amount:
            return cleaned_data
            
        # 1. Check loan limit
        if amount > applicant.loan_limit:
            raise ValidationError(
                f"Amount {_cur()} {amount:,.2f} exceeds client's loan limit of {_cur()} {applicant.loan_limit:,.2f}."
            )
        
        # 2. Check for existing active loans
        active_loans = LoanApplication.objects.filter(
            applicant=applicant,
            loan_status__in=[
                LoanApplication.LoanStatus.APPROVED,
                LoanApplication.LoanStatus.DISBURSED,
                LoanApplication.LoanStatus.ACTIVE
            ]
        ).count()
        
        if active_loans > 0:
            raise ValidationError(
                f"Client {applicant} already has {active_loans} active loan(s). "
                "Please clear existing loans before applying for a new one."
            )
        
        # 3. Check for pending applications
        pending_loans = LoanApplication.objects.filter(
            applicant=applicant,
            loan_status=LoanApplication.LoanStatus.PENDING
        ).count()
        
        if pending_loans > 0:
            raise ValidationError(
                f"Client {applicant} already has a pending loan application. "
                "Please wait for approval or rejection before applying again."
            )
        
        # 4. Check credit score (if applicable)
        min_credit_score = getattr(loan_product, 'minimum_credit_score', 0) if loan_product else 0
        if min_credit_score > 0 and applicant.credit_score < min_credit_score:
            raise ValidationError(
                f"Client's credit score ({applicant.credit_score}) is below the minimum "
                f"required score ({min_credit_score}) for this loan product."
            )
        
        # 5. Check loan product limits
        if loan_product:
            min_amount = getattr(loan_product, 'minimum_amount', 0)
            max_amount = getattr(loan_product, 'maximum_amount', None)
            
            if min_amount > 0 and amount < min_amount:
                raise ValidationError(
                    f"Amount {_cur()} {amount:,.2f} is below the minimum amount "
                    f"{_cur()} {min_amount:,.2f} for {loan_product.name}."
                )
                
            if max_amount and amount > max_amount:
                raise ValidationError(
                    f"Amount {_cur()} {amount:,.2f} exceeds the maximum amount "
                    f"{_cur()} {max_amount:,.2f} for {loan_product.name}."
                )
        
        return cleaned_data

    def save(self, commit=True):
        """Override save to set interest rate from loan product"""
        loan_app = super().save(commit=False)
        
        # Set interest rate from loan product if available
        if loan_app.loan_product and hasattr(loan_app.loan_product, 'interest_rate'):
            loan_app.interest_rate = loan_app.loan_product.interest_rate
        
        if commit:
            loan_app.save()
        
        return loan_app