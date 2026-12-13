from rest_framework.serializers import Serializer, ModelSerializer
from loans.models.loan_application import LoanApplication

class LoanSummarySerializer(ModelSerializer):
    class Meta:
        model = LoanApplication
        fields = ['id', 'principal_amount', 'loan_status', 'disbursed_date']