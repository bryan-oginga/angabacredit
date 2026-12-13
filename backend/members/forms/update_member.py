from django import forms
from django.core.exceptions import ValidationError

from members.models.member import Member
from tenant_accounts.models.tenant_user import TenantUser


class UpdateMemberForm(forms.ModelForm):
    # --------------------
    # EXTRA FIELDS (from TenantUser, not Member)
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

        # ✅ Prepopulate extra fields from related TenantUser
        if self.instance and self.instance.pk and self.instance.tenant_user:
            user = self.instance.tenant_user
            self.fields["first_name"].initial = user.first_name
            self.fields["last_name"].initial = user.last_name
            self.fields["email"].initial = user.email
            self.fields["phone_number"].initial = user.phone_number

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
        # No tenant filter needed — TenantUser rows are already schema-isolated
        # (this queryset can only ever see the current tenant's own rows).
        # The old filter referenced a nonexistent 'global_user' field
        # (TenantUser's FK to GlobalUser is named 'user'), so every real
        # submission through this view raised FieldError before reaching
        # any actual validation.
        user_qs = TenantUser.objects.filter(email=email)

        # exclude current user when editing
        if self.instance and self.instance.tenant_user_id:
            user_qs = user_qs.exclude(id=self.instance.tenant_user_id)

        if user_qs.exists():
            raise ValidationError("This email is already used in this tenant.")
        return email

    def clean_phone_number(self):
        phone_number = self.cleaned_data["phone_number"].strip()

        # Same fix as clean_email() above — no tenant filter needed.
        user_qs = TenantUser.objects.filter(phone_number=phone_number)

        # exclude current user when editing
        if self.instance and self.instance.tenant_user_id:
            user_qs = user_qs.exclude(id=self.instance.tenant_user_id)

        if user_qs.exists():
            raise ValidationError("This phone number is already used in this tenant.")
        return phone_number

 
