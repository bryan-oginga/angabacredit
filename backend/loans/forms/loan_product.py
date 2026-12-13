from loans.models.loan_product import LoanProduct
from django import forms
from django.core.exceptions import ValidationError

class LoanProductForm(forms.ModelForm):
    class Meta:
        model = LoanProduct
        fields = [
            'name',
            'interest_rate',
            'max_amount',
            'min_amount',
            'minimum_credit_score',
            'loan_duration',   # ✅ include here
            'description',     # also if it’s a model field
        ]

        
    name = forms.CharField(required=False, max_length=200)
    interest_rate = forms.DecimalField(max_digits=6, decimal_places=2)
    max_amount = forms.DecimalField(max_digits=10, decimal_places=2)
    min_amount = forms.DecimalField(max_digits=10, decimal_places=2)
    minimum_credit_score = forms.IntegerField()
    description = forms.CharField(widget=forms.Textarea, required=False)
    loan_duration = forms.ChoiceField(choices=LoanProduct.LOAN_DURATION_CHOICES)

    def clean_interest_rate(self):
        interest_rate = self.cleaned_data.get('interest_rate')
        if interest_rate is not None and (interest_rate < 0 or interest_rate > 1000):
            raise ValidationError("Interest rate must be between 0 and 1000.")
        return interest_rate

    def clean_max_amount(self):
        max_amount = self.cleaned_data.get('max_amount')
        min_amount = self.cleaned_data.get('min_amount')
        if max_amount is not None and min_amount is not None and max_amount < min_amount:
            raise ValidationError("Max amount must be greater than or equal to min amount.")
        return max_amount

    def clean(self):
        cleaned_data = super().clean()
        minimum_credit_score = cleaned_data.get('minimum_credit_score')
        if minimum_credit_score is not None and minimum_credit_score <= 0:
            self.add_error('minimum_credit_score', "Minimum credit score must be a positive integer.")
        return cleaned_data