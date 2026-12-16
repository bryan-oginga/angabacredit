from rest_framework import serializers

from shareholders.models import (
    DividendAllocation, DividendDeclaration, DividendPayment, DividendPayout, PayMethod, Shareholder, ShareSettings,
)


def _name(user):
    return (f"{user.first_name} {user.last_name}".strip() or user.email) if user else ""


class ShareSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShareSettings
        fields = ["par_value", "authorised_shares", "min_purchase", "default_frequency", "statement_note",
                  "updated_at"]
        read_only_fields = ["updated_at"]

    def validate_par_value(self, value):
        if value < 0:
            raise serializers.ValidationError("The price can't be negative.")
        return value

    def validate_authorised_shares(self, value):
        from shareholders.models import total_shares
        issued = total_shares()
        if value and value < issued:
            raise serializers.ValidationError(f"{issued:,} shares are already issued: the total can't be less.")
        return value

    def validate(self, data):
        total = data.get("authorised_shares", getattr(self.instance, "authorised_shares", None))
        minimum = data.get("min_purchase", getattr(self.instance, "min_purchase", 0))
        if total and minimum and minimum > total:
            raise serializers.ValidationError({"min_purchase": "The minimum purchase can't be more than the total shares."})
        return data


class ShareholderSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    payout_frequency_display = serializers.CharField(source="get_payout_frequency_display", read_only=True)
    payment_method_display = serializers.CharField(source="get_payment_method_display", read_only=True)
    holder_no = serializers.CharField(required=False, allow_blank=True, max_length=20)
    next_payout_date = serializers.DateField(required=False)
    has_login = serializers.SerializerMethodField()
    login_active = serializers.SerializerMethodField()
    # Filled in by the list view (holdings on a date).
    shares = serializers.SerializerMethodField()
    percent = serializers.SerializerMethodField()
    owed = serializers.SerializerMethodField()

    class Meta:
        model = Shareholder
        fields = [
            "id", "holder_no", "kind", "kind_display", "name", "contact_person", "phone", "email", "id_number",
            "tin", "address", "joined_on", "status", "status_display", "payout_frequency",
            "payout_frequency_display", "next_payout_date", "payment_method", "payment_method_display",
            "bank_name", "bank_branch", "bank_account_name", "bank_account_no", "mobile_money_phone", "notes",
            "has_login", "login_active", "shares", "percent", "owed", "created_at", "updated_at",
        ]
        read_only_fields = ["status", "created_at", "updated_at"]

    def get_has_login(self, obj):
        return bool(obj.user_id)

    def get_login_active(self, obj):
        return bool(obj.user_id and obj.user.is_active and obj.user.user.is_active)

    def get_shares(self, obj):
        held = self.context.get("held")
        return held.get(obj.pk, 0) if held is not None else obj.shares_on(None)

    def get_percent(self, obj):
        total = self.context.get("total")
        shares = self.get_shares(obj)
        if total is None:
            from shareholders.models import total_shares
            total = total_shares()
        return f"{shares * 100 / total:.2f}" if total else "0.00"

    def get_owed(self, obj):
        owed = self.context.get("owed")
        return str(owed.get(obj.pk, 0) if owed is not None else obj.owed())

    def validate(self, attrs):
        method = attrs.get("payment_method", getattr(self.instance, "payment_method", "bank"))
        if method == "bank":
            acct = attrs.get("bank_account_no", getattr(self.instance, "bank_account_no", ""))
            if not acct:
                raise serializers.ValidationError({"bank_account_no": "Needed to pay them by bank."})
        if method in ("mobile_money", "airtel"):
            phone = attrs.get("mobile_money_phone", getattr(self.instance, "mobile_money_phone", "")) \
                or attrs.get("phone", getattr(self.instance, "phone", ""))
            if not phone:
                raise serializers.ValidationError({"mobile_money_phone": "Needed to pay them by mobile money."})
        return attrs


class ShareTransactionInputSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["issue", "transfer", "buyback"])
    date = serializers.DateField()
    shares = serializers.IntegerField(min_value=1)
    price_per_share = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=0,
                                               min_value=0)
    method = serializers.ChoiceField(choices=PayMethod.choices, required=False, default="bank")
    to_shareholder = serializers.PrimaryKeyRelatedField(queryset=Shareholder.objects.all(), required=False,
                                                        allow_null=True)
    certificate_no = serializers.CharField(required=False, allow_blank=True, default="", max_length=40)
    reference = serializers.CharField(required=False, allow_blank=True, default="", max_length=100)
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)


class DividendAllocationSerializer(serializers.ModelSerializer):
    shareholder_name = serializers.CharField(source="shareholder.name", read_only=True)
    holder_no = serializers.CharField(source="shareholder.holder_no", read_only=True)
    payout_frequency = serializers.CharField(source="shareholder.get_payout_frequency_display", read_only=True)

    class Meta:
        model = DividendAllocation
        fields = ["id", "shareholder", "shareholder_name", "holder_no", "payout_frequency", "shares", "percent",
                  "amount"]


class DividendDeclarationSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()

    class Meta:
        model = DividendDeclaration
        fields = ["id", "title", "period_start", "period_end", "record_date", "total_amount", "total_shares",
                  "per_share", "status", "status_display", "notes", "created_at", "created_by_name", "approved_at",
                  "approved_by_name", "cancelled_at"]
        read_only_fields = ["total_shares", "per_share", "status", "created_at", "approved_at", "cancelled_at"]

    def get_created_by_name(self, obj):
        return _name(obj.created_by)

    def get_approved_by_name(self, obj):
        return _name(obj.approved_by)

    def validate(self, attrs):
        start = attrs.get("period_start", getattr(self.instance, "period_start", None))
        end = attrs.get("period_end", getattr(self.instance, "period_end", None))
        if start and end and end < start:
            raise serializers.ValidationError({"period_end": "Ends before it starts."})
        amount = attrs.get("total_amount")
        if amount is not None and amount <= 0:
            raise serializers.ValidationError({"total_amount": "Give the amount to share out."})
        return attrs


class DividendPaymentSerializer(serializers.ModelSerializer):
    shareholder_name = serializers.CharField(source="shareholder.name", read_only=True)
    holder_no = serializers.CharField(source="shareholder.holder_no", read_only=True)
    frequency_display = serializers.CharField(source="get_frequency_display", read_only=True)
    payment_method_display = serializers.SerializerMethodField()

    class Meta:
        model = DividendPayment
        fields = ["id", "shareholder", "shareholder_name", "holder_no", "amount", "frequency", "frequency_display",
                  "due_date", "payment_method", "payment_method_display", "pay_to"]

    def get_payment_method_display(self, obj):
        return dict(PayMethod.choices).get(obj.payment_method, obj.payment_method)


class DividendPayoutSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    method_display = serializers.CharField(source="get_method_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    paid_by_name = serializers.SerializerMethodField()
    count = serializers.SerializerMethodField()

    class Meta:
        model = DividendPayout
        fields = ["id", "pay_date", "status", "status_display", "method", "method_display", "reference",
                  "total_amount", "notes", "count", "created_at", "created_by_name", "paid_at", "paid_by_name",
                  "cancelled_at"]

    def get_created_by_name(self, obj):
        return _name(obj.created_by)

    def get_paid_by_name(self, obj):
        return _name(obj.paid_by)

    def get_count(self, obj):
        return obj.payments.count()
