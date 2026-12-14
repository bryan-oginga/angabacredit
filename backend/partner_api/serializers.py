from decimal import Decimal

from rest_framework import serializers

from finance.models.general_ledger import GeneralLedger
from loans.models.loan_application import LoanApplication
from loans.models.loan_product import LoanProduct
from loans.models.repayment_schedule import LoanRepaymentSchedule
from members.models.member import Member

REPAYMENT_TYPES = [GeneralLedger.TransactionType.REPAYMENT, GeneralLedger.TransactionType.MANUAL_REPAYMENT]


# ── Output ────────────────────────────────────────────────────────────────────

class PartnerMemberSerializer(serializers.ModelSerializer):
    first_name = serializers.CharField(source="tenant_user.first_name", read_only=True)
    last_name = serializers.CharField(source="tenant_user.last_name", read_only=True)
    full_name = serializers.CharField(read_only=True)
    phone_number = serializers.CharField(read_only=True)
    email = serializers.CharField(read_only=True)

    class Meta:
        model = Member
        fields = [
            "id", "membership_number", "external_ref", "first_name", "last_name", "full_name",
            "phone_number", "email", "id_number", "is_activated", "is_kyc_verified", "do_not_lend",
            "credit_score", "loan_limit", "city", "town", "landmark", "address", "county",
            "business_name", "alt_phone", "created_at", "updated_at",
        ]


class PartnerProductSerializer(serializers.ModelSerializer):
    term = serializers.SerializerMethodField()

    class Meta:
        model = LoanProduct
        fields = [
            "id", "name", "interest_rate", "loan_type", "loan_duration", "installment_frequency",
            "term", "min_amount", "max_amount", "minimum_credit_score",
            "interest_rate_period", "daily_interest", "min_interest_days",
        ]

    def get_term(self, obj):
        try:
            return obj.term_label
        except Exception:
            return None


class PartnerScheduleSerializer(serializers.ModelSerializer):
    balance_remaining = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = LoanRepaymentSchedule
        fields = [
            "installment_number", "due_date", "amount_due", "penalty_amount", "amount_paid",
            "balance_remaining", "is_paid", "paid_on", "row_type",
        ]


class PartnerLoanSerializer(serializers.ModelSerializer):
    member_id = serializers.IntegerField(source="applicant_id", read_only=True)
    product_id = serializers.IntegerField(source="loan_product_id", read_only=True)
    product_name = serializers.CharField(source="loan_product.name", read_only=True)

    class Meta:
        model = LoanApplication
        fields = [
            "id", "application_ref", "external_ref", "member_id", "product_id", "product_name",
            "principal_amount", "interest_rate", "processing_fee", "total_repayment",
            "outstanding_balance", "loan_penalty", "loan_status", "is_overdue", "payment_complete",
            "application_date", "approval_date", "disbursement_date", "due_date",
        ]


class PartnerLoanDetailSerializer(PartnerLoanSerializer):
    schedule = serializers.SerializerMethodField()

    class Meta(PartnerLoanSerializer.Meta):
        fields = PartnerLoanSerializer.Meta.fields + ["schedule"]

    def get_schedule(self, obj):
        rows = obj.repayment_schedule.all().order_by("due_date", "installment_number")
        return PartnerScheduleSerializer(rows, many=True).data


class PartnerRepaymentSerializer(serializers.ModelSerializer):
    loan_id = serializers.IntegerField(source="loan_application_id", read_only=True)
    member_id = serializers.IntegerField(read_only=True)
    channel = serializers.SerializerMethodField()

    class Meta:
        model = GeneralLedger
        fields = [
            "id", "loan_id", "member_id", "amount", "channel", "mpesa_receipt", "reference",
            "description", "transaction_date", "created_at",
        ]

    def get_channel(self, obj):
        return "mpesa" if obj.transaction_type == GeneralLedger.TransactionType.REPAYMENT else "manual"


# ── Input ─────────────────────────────────────────────────────────────────────

class PartnerMemberUpdateSerializer(serializers.ModelSerializer):
    """What a partner may change on a client. Name/phone/email changes go
    through LendPoint's verified contact-change flow, not the API."""

    class Meta:
        model = Member
        fields = [
            "external_ref", "id_number", "credit_score", "loan_limit", "city", "town", "landmark",
            "address", "county", "business_name", "alt_phone",
        ]
        extra_kwargs = {"credit_score": {"min_value": 0, "max_value": 100}}


class PartnerRepaymentCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    payment_date = serializers.DateField()
    payment_method = serializers.ChoiceField(choices=["mpesa", "airtel", "bank", "cash"])
    # Required here (optional for staff): it's what makes a retried call safe.
    reference = serializers.CharField(max_length=100)
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
