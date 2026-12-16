from rest_framework import serializers
from settings.models.organization_profile import OrganizationProfile
from settings.models.localization_settings import LocalizationSettings
from settings.models.financial_settings import FinancialSettings
from settings.models.governance_settings import GovernanceSettings
from settings.models.notification_prefferences import NotificationPreferences


class OrganizationProfileSerializer(serializers.ModelSerializer):
    # No SerializerMethodField — just let ImageField build the URL via request context
    logo = serializers.ImageField(
        use_url=True,
        required=False,
        allow_null=True,
    )

    class Meta:
        model  = OrganizationProfile
        fields = [
            'id', 'organization_name', 'trading_name',
            'registration_number', 'tax_identification_number',
            'primary_email', 'support_email', 'primary_phone', 'support_phone',
            'physical_address', 'postal_address', 'city', 'country', 'website',
            'logo',
            'brand_primary_color', 'brand_secondary_color', 'brand_accent_color',
            'notification_from_name', 'notification_from_email', 'client_sign_in_url',
            'created_at', 'updated_at',
        ]
        read_only_fields = ('id', 'created_at', 'updated_at')

class LocalizationSettingsSerializer(serializers.ModelSerializer):
    currency_symbol = serializers.CharField(read_only=True)
    country_name = serializers.CharField(read_only=True)

    class Meta:
        model = LocalizationSettings
        fields = [
            'id',
            'country_code',
            'country_name',
            'currency_code',
            'currency_symbol',
            'timezone',
            'default_language',
            'phone_country_code',
            'locale',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ('id', 'currency_symbol', 'country_name', 'created_at', 'updated_at')


class FinancialSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinancialSettings
        fields = [
            'id',
            'default_loan_interest_rate',
            'loan_processing_fee',
            'loan_processing_fee_type',
            'membership_registration_fee',
            'late_payment_penalty_rate',
            'late_payment_penalty_type',
            'penalty_grace_period_days',
            'legal_fee_enabled',
            'processing_fee_enabled',
            'registration_fee_enabled',
            'registration_fee_collection',
            'registration_fee_loan_recovery',
            'registration_fee_loan_placement',
            'registration_fee_after_kyc',
            'activate_on_registration_fee',
            'rollover_enabled',
            'grace_period_enabled',
            'guarantor_recovery_enabled',
            'guarantor_recovery_after_days',
            'guarantor_recovery_account_type',
            'default_legal_fee_rate',
            'interest_calculation_method',
            'fiscal_year_start_month',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ('id', 'created_at', 'updated_at')

    def validate(self, attrs):
        attrs = super().validate(attrs)
        fee_type = attrs.get('loan_processing_fee_type', getattr(self.instance, 'loan_processing_fee_type', None))
        fee = attrs.get('loan_processing_fee', getattr(self.instance, 'loan_processing_fee', None))
        if fee_type == FinancialSettings.ProcessingFeeType.PERCENT and fee is not None and fee > 100:
            raise serializers.ValidationError({'loan_processing_fee': 'A percentage processing fee cannot exceed 100%.'})
        pen_type = attrs.get('late_payment_penalty_type', getattr(self.instance, 'late_payment_penalty_type', None))
        pen = attrs.get('late_payment_penalty_rate', getattr(self.instance, 'late_payment_penalty_rate', None))
        if pen_type == FinancialSettings.ProcessingFeeType.PERCENT and pen is not None and pen > 100:
            raise serializers.ValidationError({'late_payment_penalty_rate': 'A percentage penalty cannot exceed 100%.'})
        return attrs


class GovernanceSettingsSerializer(serializers.ModelSerializer):
    # Shown next to "Only lend available funds" so an admin sees what the books
    # hold before switching it on. None when Accounting is off.
    available_funds = serializers.SerializerMethodField()

    def get_available_funds(self, obj):
        try:
            from finance.services.accounting_service import is_enabled as accounting_on
            if not accounting_on():
                return None
            from loans.services.available_funds import available_funds
            return str(available_funds()["available"])
        except Exception:
            return None

    # The CBK/PG/04 bands, so the settings page can show and restore them.
    loan_classification_default = serializers.SerializerMethodField()

    def get_loan_classification_default(self, obj):
        from loans.services.loan_classification import CBK_DEFAULT
        return CBK_DEFAULT

    def validate_payment_account_formats(self, value):
        from settings.models.governance_settings import PAYMENT_ACCOUNT_BUILTINS
        if not isinstance(value, list) or any(v not in PAYMENT_ACCOUNT_BUILTINS for v in value):
            raise serializers.ValidationError(f"Choose from: {', '.join(PAYMENT_ACCOUNT_BUILTINS)}.")
        return [v for v in PAYMENT_ACCOUNT_BUILTINS if v in value]

    def validate_payment_account_custom(self, value):
        from loans.services.payment_accounts import MAX_CUSTOM, validate_template
        if not isinstance(value, list):
            raise serializers.ValidationError("Send a list of formats.")
        if len(value) > MAX_CUSTOM:
            raise serializers.ValidationError(f"Up to {MAX_CUSTOM} custom formats.")
        cleaned = []
        for template in value:
            try:
                template = validate_template(str(template))
            except ValueError as exc:
                raise serializers.ValidationError(f"{template}: {exc}")
            if template.lower() not in (t.lower() for t in cleaned):
                cleaned.append(template)
        return cleaned

    def validate_loan_classification(self, value):
        from loans.services.loan_classification import validate_bands
        try:
            return validate_bands(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        """A % commission is a % of the first loan, so it needs the first-loan trigger and can't pass 100%."""
        attrs = super().validate(attrs)
        current = lambda f: attrs.get(f, getattr(self.instance, f, None))  # noqa: E731
        percent = GovernanceSettings.CommissionType.PERCENT
        trigger = current('commission_trigger')
        errors = {}
        for side in ('client', 'staff'):
            if current(f'{side}_commission_type') != percent:
                continue
            if current(f'{side}_commission_target'):
                errors[f'{side}_commission_target'] = (
                    "A target pays a flat amount for every so many new clients. "
                    "Use a flat amount, or switch the target off."
                )
            if trigger == GovernanceSettings.CommissionTrigger.ACTIVATION:
                errors[f'{side}_commission_type'] = (
                    "A % commission is a share of the client's first loan, so it can only be earned "
                    "when the first loan is disbursed. Use a flat amount, or switch the trigger to first loan."
                )
            amount = current(f'{side}_commission_amount')
            if amount is not None and amount > 100:
                errors[f'{side}_commission_amount'] = 'A percentage commission cannot exceed 100%.'
        if attrs.get('limit_disbursement_to_funds'):
            from finance.services.accounting_service import is_enabled as accounting_on
            if not accounting_on():
                errors['limit_disbursement_to_funds'] = (
                    'Switch on Accounting first — available funds come from your cash, bank and M-Pesa '
                    'balances in the books.')
        # What reminders tell clients to pay with must be a format that's switched on.
        if any(f in attrs for f in ('payment_account_display', 'payment_account_formats', 'payment_account_custom')):
            display = current('payment_account_display') or 'id_number'
            usable = set(current('payment_account_formats') or []) | set(current('payment_account_custom') or [])
            if display not in usable:
                errors['payment_account_display'] = (
                    "Tell clients to pay with a format that's switched on, or add it as a custom format.")
        if current('loan_cleared_commission_type') == percent:
            amount = current('loan_cleared_commission_amount')
            if amount is not None and amount > 100:
                errors['loan_cleared_commission_amount'] = 'A percentage commission cannot exceed 100%.'
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    class Meta:
        model = GovernanceSettings
        fields = [
            'id',
            'allow_multiple_active_loans',
            'repayment_allocation_order',
            'spill_over_repayments',
            'require_repayment_approval',
            'count_release_day',
            'officers_see_own_clients_only',
            'loan_officers_see_branch_loans',
            'credit_admins_own_collection_sheet',
            'require_mpesa_code',
            'approval_required_actions', 'approvers_need_second_person', 'count_due_date',
            'allow_self_registration',
            'kyc_required_for_activation',
            'allow_online_loan_applications',
            'max_loan_amount',
            'min_loan_amount',
            'daily_disbursement_cap',
            'limit_disbursement_to_funds',
            'available_funds',
            'insights_first_loan_cap',
            'insights_monthly_interest_rate',
            'loan_classification',
            'loan_classification_default',
            'cbk_reports_enabled',
            'commission_trigger',
            'client_commissions_enabled',
            'client_commission_amount',
            'client_commission_type',
            'staff_commissions_enabled',
            'staff_commission_amount',
            'staff_commission_type',
            'client_commission_target',
            'staff_commission_target',
            'staff_monthly_client_target',
            'staff_target_bonus',
            'loan_cleared_commission_enabled',
            'loan_cleared_commission_type',
            'loan_cleared_commission_amount',
            'interest_commission_enabled',
            'interest_commission_percent',
            'payment_account_formats',
            'payment_account_custom',
            'payment_account_display',
            'created_at',
            'updated_at',
            'overdue_strategy'
        ]
        read_only_fields = ('id', 'created_at', 'updated_at')


class NotificationPreferencesSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreferences
        fields = [
            'id',
            # ── Channels ──────────────────────────────────
            'email_enabled',
            'sms_enabled',
            # ── Event-driven triggers ──────────────────────
            'notify_on_transaction',
            'notify_on_loan_approval',
            'notify_on_loan_rejection',
            # ── Client app sign-in code ────────────────────
            'client_login_code_required',
            'client_login_code_after_days',
            # ── Welcome email ──────────────────────────────
            'welcome_email_mode',   # "full" | "simple" — never disabled
            'created_at',
            'updated_at',
        ]
        read_only_fields = ('id', 'created_at', 'updated_at')


class CombinedOrganizationSettingsSerializer(serializers.Serializer):
    profile       = OrganizationProfileSerializer()
    localization  = LocalizationSettingsSerializer()
    financial     = FinancialSettingsSerializer()
    governance    = GovernanceSettingsSerializer()
    notifications = NotificationPreferencesSerializer()   # ← added
    is_configured = serializers.SerializerMethodField()

    def get_is_configured(self, obj):
        profile = obj.get('profile') or {}
        return bool(
            profile.get('organization_name')
            and profile.get('primary_email')
            and profile.get('primary_phone')
        )