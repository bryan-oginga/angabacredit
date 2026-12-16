from rest_framework import serializers
from loans.models.loan_product import LoanProduct

# Flexible terms (see LoanProduct / loans.services.terms_engine). All default
# to the original behaviour, so existing API clients are unaffected.
_TERMS_FIELDS = [
    'interest_method',
    'interest_rate_period',
    'repayment_cycle',
    'other_cycles',
    'term_unit',
    'installment_rounding',
    'term_label',
    'term_unit_label',
    'min_interest_rate',
    'max_interest_rate',
    'min_term',
    'max_term',
    'agreement_terms',
]

_FEE_FIELDS = [
    'legal_fee_rate',
    'processing_fee_fixed',
    'processing_fee_rate',
    'processing_fee_min',
    'disbursement_type',
    'deduct_processing_fee',
    'deduct_legal_fee',
    'deduct_interest',
    'fee_placement',
    'charges',
    'collateral_type',
    'collateral_required',
    'collateral_cap',
    'settlement_interest_mode',
    'settlement_fee_mode',
    'daily_interest',
    'min_interest_days',
    'checkoff',
    'affordability_check',
    'allow_multiple_active_loans',
    'early_repayment_discount_rate',
    'early_repayment_min_days',
    'maturity_action',
    'maturity_grace_days',
    'maturity_penalty_basis', 'maturity_penalty_daily', 'extension_days', 'extension_rate', 'cycle_rate', 'cycle_monthly', 'cycle_days',
    'maturity_penalty_value',
    'max_auto_rollovers',
    'rollover_charge_percent',
    'stop_charges_after_days',
    'in_duplum',
    'payee_options',
]


class _BlankDroppingListField(serializers.ListField):
    """A multipart form can't send an empty list: the browser sends one blank
    value instead, which then failed as '"" is not a valid choice' and blocked
    every product without extra cycles. Blanks are dropped; a single
    comma-joined value ("weekly,monthly") is split."""

    def to_internal_value(self, data):
        if isinstance(data, str):
            data = data.split(",")
        data = [v.strip() if isinstance(v, str) else v for v in (data or [])]
        items = []
        for v in data:
            items.extend(v.split(",") if isinstance(v, str) else [v])
        return super().to_internal_value([v for v in items if v not in ("", None)])


class _FeeFieldsMixin(serializers.ModelSerializer):
    """
    Shared fee/disbursement fields for all LoanProduct serializers.

    processing_fee_fixed is an alias for the model's `processing_fee` column —
    the frontend loan-product forms (Add/UpdateLoanProduct.jsx) read and write
    this exact key, so the alias lives here rather than renaming the model field.

    loan_duration is declared explicitly as a plain IntegerField rather than
    left to ModelSerializer's auto-generation — the model field has `choices`
    (used for admin dropdowns and get_loan_duration_display()), which DRF
    would otherwise turn into a ChoiceField and reject any custom duration
    the staff types in that isn't one of the presets.
    """
    processing_fee_fixed = serializers.DecimalField(
        source='processing_fee',
        max_digits=14, decimal_places=2,
        required=False, allow_null=True,
    )
    loan_duration = serializers.IntegerField(min_value=1)
    term_label = serializers.CharField(read_only=True)
    term_unit_label = serializers.CharField(read_only=True)
    installment_rounding = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)
    charges = serializers.JSONField(required=False)
    payee_options = _BlankDroppingListField(child=serializers.CharField(), required=False)
    other_cycles = _BlankDroppingListField(
        child=serializers.ChoiceField(choices=[c for c in LoanProduct.RepaymentCycle.values if c]),
        required=False, allow_empty=True,
    )

    def validate_charges(self, value):
        from loans.services.product_charges import validate_product_charges
        try:
            return validate_product_charges(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_payee_options(self, value):
        from loans.services.payee import clean_payee_options
        try:
            return clean_payee_options(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_collateral_type(self, value):
        from loans.models import CollateralType
        unchanged = self.instance is not None and self.instance.collateral_type == value
        if value and not unchanged and not CollateralType.valid_key(value):
            raise serializers.ValidationError("Unknown collateral type.")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get("maturity_penalty_basis") not in (None, "percent", "principal", "fixed"):
            raise serializers.ValidationError({"maturity_penalty_basis": "Choose percent, principal or fixed."})
        if attrs.get("maturity_penalty_value") is not None and attrs["maturity_penalty_value"] < 0:
            raise serializers.ValidationError({"maturity_penalty_value": "The penalty can't be negative."})
        # Flexible terms: the term, cycle and unit must fit together — check
        # on an unsaved copy so the user gets a 400 with a message, not a 500.
        from django.core.exceptions import ValidationError as DjangoValidationError
        probe = LoanProduct(**{
            f.name: getattr(self.instance, f.name)
            for f in LoanProduct._meta.concrete_fields if self.instance is not None and f.name != "id"
        })
        for key, value in attrs.items():
            setattr(probe, key, value)
        for low, high, label in (("min_interest_rate", "max_interest_rate", "rate"), ("min_term", "max_term", "term")):
            lo, hi = getattr(probe, low), getattr(probe, high)
            if lo is not None and hi is not None and lo > hi:
                raise serializers.ValidationError({high: f"The maximum {label} can't be below the minimum."})
        if probe.min_interest_rate is not None and probe.interest_rate is not None and probe.interest_rate < probe.min_interest_rate                 or probe.max_interest_rate is not None and probe.interest_rate is not None and probe.interest_rate > probe.max_interest_rate:
            raise serializers.ValidationError({"interest_rate": "The default rate must be inside the rate limits."})
        if not probe.uses_flexible_terms and probe.interest_rate_period != LoanProduct.RatePeriod.LOAN:
            raise serializers.ValidationError({
                "interest_rate_period": "A per-period rate needs a repayment cycle (flexible terms)."
            })
        if probe.daily_interest and not probe.is_lump_sum:
            raise serializers.ValidationError({
                "daily_interest": "Daily interest works on loans repaid in one lump sum."
            })
        if probe.min_interest_days and not probe.daily_interest:
            raise serializers.ValidationError({
                "min_interest_days": "A minimum number of interest days needs daily interest switched on."
            })
        if probe.uses_flexible_terms:
            try:
                probe.derive_installments()
            except DjangoValidationError as exc:
                raise serializers.ValidationError({"loan_duration": exc.messages})
            return attrs
        duration_unit = attrs.get(
            'duration_unit',
            getattr(self.instance, 'duration_unit', LoanProduct.DurationUnit.DAYS),
        )
        loan_type = attrs.get(
            'loan_type',
            getattr(self.instance, 'loan_type', LoanProduct.LoanType.INSTALLMENT),
        )
        if duration_unit == LoanProduct.DurationUnit.CALENDAR_MONTH and loan_type != LoanProduct.LoanType.BULLET:
            raise serializers.ValidationError({
                'duration_unit': "Calendar-month duration is only available for bullet loans."
            })
        return attrs


class AddLoanProductSerializer(_FeeFieldsMixin):
    installments = serializers.IntegerField(read_only=True)

    class Meta:
        model = LoanProduct
        fields = [
            'id',
            'name',
            'loan_type',
            'interest_rate',
            'loan_duration',
            'duration_unit',
            'installment_frequency',
            'installments',
            'description',
            'max_amount',
            'min_amount',
            'minimum_credit_score',
            'is_active',
        ] + _FEE_FIELDS + _TERMS_FIELDS
        read_only_fields = ('id', 'installments', 'term_label', 'created_at', 'updated_at')


class LoanProductListViewSerializer(_FeeFieldsMixin):
    installments = serializers.IntegerField(read_only=True)
    # Active item types (TV, Laptop…) — loans.LoanProductCategory.
    item_types = serializers.SerializerMethodField()

    def get_item_types(self, obj):
        return [{"id": c.id, "name": c.name} for c in obj.categories.all() if c.is_active]

    class Meta:
        model = LoanProduct
        fields = [
            'id',
            'name',
            'item_types',
            'loan_type',
            'interest_rate',
            'loan_duration',
            'duration_unit',
            'installment_frequency',
            'installments',
            'description',
            'max_amount',
            'min_amount',
            'minimum_credit_score',
            'is_active',
            'created_at',
            'updated_at',
        ] + _FEE_FIELDS + _TERMS_FIELDS
        read_only_fields = ('id', 'installments', 'term_label', 'created_at', 'updated_at')


class LoanProductDetailSerializer(_FeeFieldsMixin):
    installments = serializers.IntegerField(read_only=True)
    # Active item types (TV, Laptop…) — loans.LoanProductCategory.
    item_types = serializers.SerializerMethodField()

    def get_item_types(self, obj):
        return [{"id": c.id, "name": c.name} for c in obj.categories.all() if c.is_active]

    class Meta:
        model = LoanProduct
        fields = [
            'id',
            'name',
            'item_types',
            'loan_type',
            'interest_rate',
            'loan_duration',
            'duration_unit',
            'installment_frequency',
            'installments',
            'description',
            'max_amount',
            'min_amount',
            'minimum_credit_score',
            'is_active',
            'created_at',
            'updated_at',
        ] + _FEE_FIELDS + _TERMS_FIELDS
        read_only_fields = ('id', 'installments', 'term_label', 'created_at', 'updated_at')


class UpdateLoanProductSerializer(_FeeFieldsMixin):
    installments = serializers.IntegerField(read_only=True)

    class Meta:
        model = LoanProduct
        fields = [
            'id',
            'name',
            'loan_type',
            'interest_rate',
            'loan_duration',
            'duration_unit',
            'installment_frequency',
            'installments',
            'description',
            'max_amount',
            'min_amount',
            'minimum_credit_score',
            'is_active',
        ] + _FEE_FIELDS + _TERMS_FIELDS
        read_only_fields = ('id', 'installments', 'term_label', 'created_at', 'updated_at')
