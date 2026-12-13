# loans/api/serializers/approve_loan_serializer.py
from rest_framework import serializers
from loans.models.loan_application import LoanApplication

class ApproveLoanSerializer(serializers.ModelSerializer):
   
    class Meta:
        model = LoanApplication
        fields = ["id", "loan_status", "approval_date", "due_date"]
        read_only_fields = ["id", "loan_status", "approval_date","due_date"]
