from loans.models.loan_application import LoanApplication
from rest_framework import serializers

class LoanApplicationsListSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoanApplication
        fields = ['id', 'application_ref', 'applicant', 'loan_product', 'principal_amount', 'interest_rate',
                  'loan_status', 'application_date', 'due_date', 'is_overdue','application_date',
                                    'outstanding_balance', 'loan_yield', 'total_repayment', 'payment_complete',
                  'loan_penalty', 'disbursement_date', 'approval_date', 'disbursement_reference',
                  'disbursement_error_message', 'processing_fee', 'legal_fee_rate', 'legal_fee',
                  'net_disbursement', 'principal_amount', 'rolled_over_from', 'topup_of',
                  'branch', 'assigned_officer']

        read_only_fields = ['application_ref', 'application_date', 'disbursement_date', 'approval_date','due_date',
                            'outstanding_balance', 'loan_yield', 'total_repayment', 'payment_complete',
                            'loan_penalty', 'disbursement_reference', 'disbursement_error_message','application_date',
                            'processing_fee', 'principal_amount', 'rolled_over_from', 'topup_of']

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        representation['applicant'] = {
            'id': instance.applicant.id,
            'name': instance.applicant.full_name,
            'full_name': instance.applicant.full_name,
            'email': instance.applicant.email,
            'phone': instance.applicant.tenant_user.phone_number if instance.applicant.tenant_user_id else None,
            'do_not_lend': instance.applicant.do_not_lend,
        }
        manager = instance.applicant.account_manager
        representation['account_manager'] = {"id": manager.id, "full_name": manager.full_name} if manager else None
        representation['loan_product'] = {
            'id': instance.loan_product.id,
            'name': instance.loan_product.name,
            'description': instance.loan_product.description
        }
        representation['loan_status'] = instance.get_loan_status_display()
        if 'today' not in self.context:
            from settings.utils import tenant_localdate
            self.context['today'] = tenant_localdate()
        representation['display_status'] = instance.display_status(self.context['today'])
        sub = instance.effective_sub_status
        representation['sub_status'] = sub.as_dict() if sub else None
        representation['principal_amount'] = str(instance.principal_amount)
        # Principal / interest still owed (loans.services.outstanding_split), worked out once
        # for the whole list by the view. None: nothing unpaid on the schedule (or no schedule yet).
        split = self.context.get('outstanding_split')
        if split is not None:
            left = split.get(instance.id)
            representation['principal_outstanding'] = str(left['principal']) if left else None
            representation['interest_outstanding'] = str(left['interest']) if left else None
        # ?card=: this loan's part of the dashboard card's amount (e.g. what is due today).
        amounts = self.context.get('card_amounts')
        if amounts is not None:
            representation['card_amount'] = str(amounts.get(instance.id) or 0)
        representation['total_repayment'] = str(instance.total_repayment)
        representation['rolled_over_from'] = instance.rolled_over_from_id
        representation['branch'] = (
            {"id": instance.branch_id, "name": instance.branch.name} if instance.branch_id else None
        )
        # Words the list page's search box also matches: collateral numbers
        # (registration, logbook, chassis, serial/IMEI) and the loan's own field values.
        refs = [v for c in instance.collateral.all() for v in (c.registration_number, c.logbook_number,
                                                               c.chassis_number, c.serial_number) if v]
        refs += [str(v) for v in (instance.custom_fields or {}).values() if v not in (None, "")]
        representation['search_refs'] = " ".join(refs)
        representation['assigned_officer'] = (
            {"id": instance.assigned_officer_id, "full_name": instance.assigned_officer.full_name}
            if instance.assigned_officer_id else None
        )
        return representation
    
    
  