from rest_framework import serializers
from loans.models.loan_application import LoanApplication

class LoanApplicationUpdateDeleteSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoanApplication
        fields = ['principal_amount', 'interest_rate', 'term_override', 'cycle_override', 'term_unit_override',
                  'due_date', 'loan_status']
        read_only_fields = ['application_ref', 'applicant', 'loan_product', 'application_date',
                            'disbursement_date', 'approval_date', 'outstanding_balance',
                            'loan_yield', 'total_repayment', 'payment_complete',
                            'loan_penalty', 'disbursement_reference', 'disbursement_error_message',
                            'processing_fee', 'principal_amount', 'due_date']

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is not None and {"interest_rate", "term_override", "cycle_override",
                                          "term_unit_override"} & set(attrs):
            errors = self.instance.loan_product.per_loan_errors(
                rate=attrs.get("interest_rate"), term=attrs.get("term_override"),
                cycle=attrs.get("cycle_override") or None, unit=attrs.get("term_unit_override") or None,
            )
            if errors:
                raise serializers.ValidationError(errors)
        return attrs
