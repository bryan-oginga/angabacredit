from django import forms
from .models import MpesaStatement

class MpesaUploadForm(forms.ModelForm):
    class Meta:
        model = MpesaStatement
        fields = ["pdf_file"]
