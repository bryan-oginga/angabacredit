from rest_framework import serializers

from commissions.models import Commission, CommissionPayout, EarnerType


def member_brief(member):
    if member is None:
        return None
    return {
        "id": member.pk,
        "name": member.full_name,
        "code": member.membership_number,
        "phone": member.phone_number,
    }


def staff_brief(tu):
    if tu is None:
        return None
    return {
        "id": tu.pk,
        "name": f"{tu.first_name} {tu.last_name}".strip(),
        "code": tu.staff_id,
        "phone": tu.phone_number,
        "role": tu.get_role_display(),
    }


def earner_brief(obj):
    return member_brief(obj.member) if obj.earner_type == EarnerType.CLIENT else staff_brief(obj.staff)


class CommissionSerializer(serializers.ModelSerializer):
    earner = serializers.SerializerMethodField()
    referred_member = serializers.SerializerMethodField()
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    outstanding = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    loan_ref = serializers.CharField(source="loan.application_ref", default="", read_only=True)
    payout_reference = serializers.CharField(source="payout.reference", default="", read_only=True)

    class Meta:
        model = Commission
        fields = [
            "id", "earner_type", "earner", "kind", "kind_display", "referred_member", "loan_ref",
            "period", "amount", "paid_amount", "outstanding", "status", "status_display", "note",
            "created_at", "paid_at", "reversed_at", "payout_reference",
        ]

    def get_earner(self, obj):
        return earner_brief(obj)

    def get_referred_member(self, obj):
        m = obj.referred_member
        return {"id": m.pk, "name": m.full_name, "code": m.membership_number} if m else None


class OwnCommissionSerializer(CommissionSerializer):
    """What an earner sees of their own commissions (no earner block, no contacts)."""

    class Meta(CommissionSerializer.Meta):
        fields = [f for f in CommissionSerializer.Meta.fields if f not in ("earner", "earner_type", "loan_ref")]


class PayoutSerializer(serializers.ModelSerializer):
    earner = serializers.SerializerMethodField()
    method_display = serializers.CharField(source="get_method_display", read_only=True)
    paid_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CommissionPayout
        fields = [
            "id", "earner_type", "earner", "amount", "method", "method_display",
            "reference", "note", "paid_at", "paid_by_name",
        ]

    def get_earner(self, obj):
        return earner_brief(obj)

    def get_paid_by_name(self, obj):
        tu = getattr(obj.paid_by, "tenant_profile", None) if obj.paid_by_id else None
        return f"{tu.first_name} {tu.last_name}".strip() if tu else ""


class PayoutCreateSerializer(serializers.Serializer):
    earner_type = serializers.ChoiceField(choices=EarnerType.choices)
    earner_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    method = serializers.ChoiceField(choices=CommissionPayout.Method.choices)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    note = serializers.CharField(required=False, allow_blank=True, default="")
    # "YYYY-MM": only pay what was earned up to the end of this month.
    period_to = serializers.RegexField(r"^\d{4}-\d{2}$", required=False, allow_blank=True)
