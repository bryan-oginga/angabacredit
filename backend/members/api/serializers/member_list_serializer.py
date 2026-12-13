from rest_framework import serializers
from members.models import Member
from settings.models.localization_settings import LocalizationSettings


class MemberListSerializer(serializers.ModelSerializer):
    # ✅ Add currency field
    currency_symbol = serializers.SerializerMethodField()

    # Proxy through an authenticated view instead of exposing Cloudinary's
    # raw, permanent, unauthenticated URL directly — see
    # members/api/views/secure_document.py.
    identification_document = serializers.SerializerMethodField()
    financial_statement      = serializers.SerializerMethodField()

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

    # Proxy fields from TenantUser
    first_name      = serializers.CharField(source='tenant_user.first_name', read_only=True)
    middle_name     = serializers.CharField(source='tenant_user.middle_name', read_only=True)
    last_name       = serializers.CharField(source='tenant_user.last_name', read_only=True)
    full_name       = serializers.CharField(source='tenant_user.full_name', read_only=True)
    email           = serializers.EmailField(source='tenant_user.email', read_only=True)
    phone_number    = serializers.CharField(source='tenant_user.phone_number', read_only=True)
    profile_picture = serializers.ImageField(source='tenant_user.profile_picture', read_only=True, allow_null=True)
    branch_id       = serializers.IntegerField(source='tenant_user.branch_id', read_only=True)
    branch_name     = serializers.CharField(source='tenant_user.branch.name', read_only=True, default=None)
    registered_by_name = serializers.CharField(source='registered_by.full_name', read_only=True, default=None)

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

    def get_account_manager(self, obj):
        m = obj.account_manager
        return {"id": m.id, "full_name": m.full_name} if m else None

    class Meta:
        model = Member
        fields = [
            'id', 'membership_number', 'account_manager', 'legacy_position', 'legacy_position_label',
            'first_name', 'middle_name', 'last_name', 'full_name',
            'email', 'phone_number',
            'is_activated', 'created_at',
            'is_kyc_verified', 'activated_at', 'deactivated_at', 'do_not_lend',
            'loan_limit', 'credit_score', 'account_balance', 'CRB_status',
            'city', 'town', 'landmark',
            'identification_document', 'financial_statement', 'profile_picture',
            'registration_fee_paid', 'registration_fee_mode', 'rollover_eligible',
            'registration_source', 'referrer_details', 'registered_by', 'registered_by_name',
            'branch_id', 'branch_name',
            'currency_symbol',  # ✅ MUST be included
        ]