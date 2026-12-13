from django import forms
from django.core.exceptions import ValidationError
from members.models.member import Member
from tenant_accounts.models.tenant_user import TenantUser
from members.utils.normalize_phone import normalize_phone

class AddMemberForm(forms.ModelForm):
    # --------------------
    # EXTRA FIELDS (not in Member model)
    # --------------------
    first_name = forms.CharField(
        label="First Name",
        widget=forms.TextInput(attrs={
            "class": "form-control wizard-required",
            "placeholder": "Enter First Name"
        })
    )
    last_name = forms.CharField(
        label="Last Name",
        widget=forms.TextInput(attrs={
            "class": "form-control wizard-required",
            "placeholder": "Enter Last Name"
        })
    )
    email = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={
            "class": "form-control wizard-required",
            "placeholder": "Enter Email"
        })
    )
    phone_number = forms.CharField(
        label="Phone Number",
        widget=forms.TextInput(attrs={
            "class": "form-control wizard-required",
            "placeholder": "Enter Phone"
        })
    )

    def __init__(self, *args, **kwargs):
        self.tenant = kwargs.pop("tenant", None)  # ✅ passed from view
        super().__init__(*args, **kwargs)

    class Meta:
        model = Member
        fields = [
            "city", "town", "landmark", "credit_score",
            "loan_limit",
            "identification_document",
            "financial_statement",
        ]
        widgets = {
            "city": forms.TextInput(attrs={"class": "form-control wizard-required", "placeholder": "Enter City"}),
            "town": forms.TextInput(attrs={"class": "form-control wizard-required", "placeholder": "Enter Town"}),
            "landmark": forms.TextInput(attrs={"class": "form-control wizard-required", "placeholder": "Enter Landmark"}),

            "credit_score": forms.NumberInput(attrs={"class": "form-control wizard-required", "placeholder": "Enter Credit Score"}),
            "loan_limit": forms.NumberInput(attrs={"class": "form-control wizard-required", "placeholder": "Enter Loan Limit"}),

            "identification_document": forms.FileInput(attrs={"class": "form-control"}),
            "financial_statement": forms.FileInput(attrs={"class": "form-control"}),
        }

    # --------------------
    # VALIDATION
    # --------------------
    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()

        if Member.objects.filter(
            tenant_user__email=email,
            tenant_user__user__tenant_id=self.tenant.schema_name,
        ).exists():
            raise ValidationError("A member with this email already exists in this tenant.")

        if TenantUser.objects.filter(
            email=email,
            user__tenant_id=self.tenant.schema_name,
        ).exists():
            raise ValidationError("This email is already used in this tenant.")

        return email

    def clean_phone_number(self):
        phone_number = self.cleaned_data["phone_number"].strip()
        
        phone_number = normalize_phone(phone_number)
        if phone_number.startswith("Invalid"):
            raise ValidationError("Invalid phone number format.")

        if Member.objects.filter(
            tenant_user__phone_number=phone_number,
            tenant_user__user__tenant_id=self.tenant.schema_name,
        ).exists():
            raise ValidationError("A member with this phone number already exists in this tenant.")

        if TenantUser.objects.filter(
            phone_number=phone_number,
            user__tenant_id=self.tenant.schema_name,
        ).exists():
            raise ValidationError("This phone number is already used in this tenant.")

        return phone_number
