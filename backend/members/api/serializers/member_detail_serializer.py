from rest_framework.serializers import ModelSerializer
from settings.models.localization_settings import LocalizationSettings
from settings.models.localization_settings import LocalizationSettings
from members.models.member import Member
from rest_framework import serializers
from loans.models.loan_application import LoanApplication
from members.api.serializers.gaurantor_serializer import GuarantorReadSerializer
from members.api.serializers.next_of_kin_serializer import NextOfKinReadSerializer

# Nested serializer for detailed member information
class MembersLoansSerializer(ModelSerializer):
    display_status = serializers.SerializerMethodField()

    def get_display_status(self, obj):
        if 'today' not in self.context:
            from settings.utils import tenant_localdate
            self.context['today'] = tenant_localdate()
        return obj.display_status(self.context['today'])

    class Meta:
        model = LoanApplication
        fields =  ['id', 'application_ref', 'applicant', 'loan_product', 'principal_amount', 'interest_rate',
                  'loan_status', 'application_date', 'due_date', 'is_overdue', 'outstanding_balance', 'loan_yield', 'total_repayment', 'payment_complete',
                  'loan_penalty', 'disbursement_date', 'approval_date', 'disbursement_reference',
                  'disbursement_error_message', 'processing_fee', 'principal_amount', 'display_status']



class MemberDetailSerializer(ModelSerializer):

    currency_symbol = serializers.SerializerMethodField()
    loans = MembersLoansSerializer(many=True, read_only=True)
    guarantors = GuarantorReadSerializer(many=True, read_only=True)
    next_of_kin = NextOfKinReadSerializer(many=True, read_only=True)

    # Proxy through an authenticated view instead of exposing Cloudinary's
    # raw, permanent, unauthenticated URL directly — see
    # members/api/views/secure_document.py.
    identification_document = serializers.SerializerMethodField()
    financial_statement      = serializers.SerializerMethodField()
    id_document_front        = serializers.SerializerMethodField()
    id_document_back         = serializers.SerializerMethodField()

    def _document_url(self, obj, field_name):
        if not getattr(obj, field_name, None):
            return None
        from django.urls import reverse
        path = reverse("member-document", kwargs={"member_id": obj.id, "field_name": field_name})
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path

    def get_identification_document(self, obj):
        return self._document_url(obj, "identification_document")

    def get_financial_statement(self, obj):
        return self._document_url(obj, "financial_statement")

    def get_id_document_front(self, obj):
        return self._document_url(obj, "id_document_front")

    def get_id_document_back(self, obj):
        return self._document_url(obj, "id_document_back")

    house_photo     = serializers.SerializerMethodField()
    missing_details = serializers.SerializerMethodField()

    def get_house_photo(self, obj):
        return self._document_url(obj, "house_photo")

    def get_missing_details(self, obj):
        """The organisation's required details this client still lacks (activation is blocked until none)."""
        from members.services.required_fields import missing
        return missing(obj)

    # fields from tenant_user
    first_name      = serializers.CharField(source='tenant_user.first_name', required=False)
    middle_name     = serializers.CharField(source='tenant_user.middle_name', required=False)
    last_name       = serializers.CharField(source='tenant_user.last_name', required=False)
    full_name       = serializers.CharField(source='tenant_user.full_name', read_only=True)
    email           = serializers.EmailField(source='tenant_user.email', required=False)
    phone           = serializers.CharField(source='tenant_user.phone_number', required=False)
    profile_picture = serializers.ImageField(source='tenant_user.profile_picture', read_only=True, allow_null=True)
    branch_id       = serializers.IntegerField(source='tenant_user.branch_id', read_only=True)
    branch_name     = serializers.CharField(source='tenant_user.branch.name', read_only=True, default=None)
    registered_by_name = serializers.CharField(source='registered_by.full_name', read_only=True, default=None)
    # Who brought them in (commissions) — {id, name, code} or null.
    referred_by_info       = serializers.SerializerMethodField()
    referred_by_staff_info = serializers.SerializerMethodField()

    def get_referred_by_info(self, obj):
        m = obj.referred_by
        return {"id": m.pk, "name": m.full_name, "code": m.membership_number} if m else None

    def get_referred_by_staff_info(self, obj):
        s = obj.referred_by_staff
        return {"id": s.pk, "name": s.full_name, "code": s.staff_id} if s else None

    def get_currency_symbol(self, obj):
        """
        Fetch currency symbol from tenant-scoped LocalizationSettings.
        Cached per serializer instance to avoid N+1 queries.
        """
        if not hasattr(self, "_currency_symbol"):
            try:
                localization = LocalizationSettings.objects.first()
                if localization:
                    self._currency_symbol = localization.get_currency_symbol_display_value()
                else:
                    self._currency_symbol = "KSh"
            except Exception:
                self._currency_symbol = "KSh"

        return self._currency_symbol



    
    # Account manager and position in the system the client was migrated from.
    account_manager = serializers.SerializerMethodField()
    legacy_position_label = serializers.CharField(source="get_legacy_position_display", read_only=True)

    registration_fee = serializers.SerializerMethodField()

    def get_registration_fee(self, obj):
        from members.services.registration_fee import status
        return status(obj)

    def get_account_manager(self, obj):
        m = obj.account_manager
        return {"id": m.id, "full_name": m.full_name} if m else None

    class Meta:
        model = Member
        fields = [
            'id', 'membership_number', 'account_manager', 'legacy_position', 'legacy_position_label',
            'credit_score', 'account_balance', 'loan_limit',
            'CRB_status', 'is_activated', 'activated_at', 'deactivated_at',
            'do_not_lend', 'do_not_lend_reason', 'do_not_lend_on', 'do_not_lend_by', 'city', 'town', 'landmark',
            'id_number', 'title', 'gender', 'date_of_birth', 'business_name', 'account_type', 'address', 'county', 'postal_code',
            'district', 'sub_county', 'parish', 'village',
            'alt_phone', 'kra_pin_number', 'extra_fields', 'external_ref', 'employer', 'payroll_number',
            'home_latitude', 'home_longitude', 'business_latitude', 'business_longitude',
            'house_photo', 'missing_details', 'maturity_action', 'sms_promotions_opt_out',

            'identification_document', 'id_document_front', 'id_document_back',
            'financial_statement', 'profile_picture',
            'registration_fee_paid', 'registration_fee_mode', 'registration_fee', 'rollover_eligible', 'overdue_strategy',
            'registration_source', 'referrer_details', 'registered_by', 'registered_by_name',
            'referred_by', 'referred_by_staff', 'referred_by_info', 'referred_by_staff_info',

            'first_name', 'middle_name', 'last_name', 'full_name', 'email', 'phone', 'currency_symbol',
            'branch_id', 'branch_name',

            'loans', 'guarantors', 'next_of_kin',
        ]
        read_only_fields = ['id', 'membership_number', 'full_name', 'tenant_user', 'created_at', 'updated_at',
                            'registration_fee_paid', 'rollover_eligible',
                            'registration_source', 'referrer_details', 'registered_by', 'extra_fields', 'external_ref',
                            'referred_by', 'referred_by_staff',
                            'do_not_lend', 'do_not_lend_reason', 'do_not_lend_on', 'do_not_lend_by']