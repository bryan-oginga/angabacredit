import copy

from django.core.exceptions import ValidationError
from rest_framework import serializers
from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from django.urls import reverse
from loans.models.loan_gaurantor import LoanGuarantor
from members.models.member import Member
from finance.models.general_ledger import GeneralLedger


class MemberSerializer(serializers.ModelSerializer):
    full_name       = serializers.SerializerMethodField()
    email           = serializers.SerializerMethodField()
    phone_number    = serializers.SerializerMethodField()
    profile_picture = serializers.ImageField(source='tenant_user.profile_picture', read_only=True, allow_null=True)

    class Meta:
        model = Member
        fields = ['id', 'full_name', 'membership_number', 'email', 'phone_number', 'profile_picture', 'loan_limit', 'credit_score', 'rollover_eligible']

    def get_full_name(self, obj):
        return obj.full_name

    def get_email(self, obj):
        return obj.email

    def get_phone_number(self, obj):
        return obj.phone_number


class LoanPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = GeneralLedger
        # transaction_date = when the money moved (backdated / imported payments);
        # created_at = when it was recorded here.
        fields = ['id', 'created_at', 'transaction_date', 'amount', 'transaction_type', 'balance_after',
                  'reference', 'mpesa_receipt', 'description']


class LoanAuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoanAuditLog
        fields = ['id', 'event_type', 'description', 'amount', 'performed_by', 'metadata', 'created_at']


class LoanGuarantorSerializer(serializers.ModelSerializer):
    id_document_url        = serializers.SerializerMethodField()
    photo_url              = serializers.SerializerMethodField()
    secondary_document_url = serializers.SerializerMethodField()
    other_document_url     = serializers.SerializerMethodField()

    class Meta:
        model = LoanGuarantor
        fields = [
            'id', 'full_name', 'phone_number', 'alt_phone', 'email', 'national_id', 'business_name',
            'guaranteed_amount', 'is_active', 'member', 'member_guarantor', 'photo_url',
            'id_document_url', 'secondary_document_url', 'other_document_url',
            'created_at',
        ]

    def _url(self, obj, field_name):
        f = getattr(obj, field_name, None)
        if not f:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(f.url) if request else f.url

    def _proxy(self, name, **kwargs):
        path = reverse(name, kwargs=kwargs)
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path

    def get_id_document_url(self, obj):
        """Uploaded with the loan, else the one already on the client's / registered guarantor's record."""
        from loans.services.guarantor_rules import member_id_document
        own = self._url(obj, "id_document")
        if own:
            return own
        field = member_id_document(obj.member) if obj.member_id else None
        if field:
            return self._proxy("member-document", member_id=obj.member_id, field_name=field)
        if obj.member_guarantor_id and obj.member_guarantor.id_document:
            return self._proxy("guarantor-document", guarantor_id=obj.member_guarantor_id, field_name="id_document")
        return None

    def get_photo_url(self, obj):
        own = self._url(obj, "photo")
        if own:
            return own
        user = obj.member.tenant_user if obj.member_id else None
        return self._url(user, "profile_picture") if user else None

    def get_secondary_document_url(self, obj): return self._url(obj, "secondary_document")
    def get_other_document_url(self, obj):     return self._url(obj, "other_document")


class LoanApplicationDetailSerializer(serializers.ModelSerializer):
    applicant              = MemberSerializer(read_only=True)
    payments               = serializers.SerializerMethodField()
    guarantors              = serializers.SerializerMethodField()
    loan_product           = serializers.SerializerMethodField()
    upfront_fee            = serializers.SerializerMethodField()
    audit_logs             = serializers.SerializerMethodField()
    has_rollover           = serializers.SerializerMethodField()
    rolled_over_from       = serializers.SerializerMethodField()
    topup                  = serializers.SerializerMethodField()
    topped_up_by           = serializers.SerializerMethodField()
    topup_options          = serializers.SerializerMethodField()
    can_retry_disbursement = serializers.SerializerMethodField()
    assigned_officer       = serializers.SerializerMethodField()
    branch                 = serializers.SerializerMethodField()
    disbursement_amount    = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    withholds              = serializers.SerializerMethodField()
    term_label             = serializers.CharField(read_only=True)
    interest_rate_period   = serializers.CharField(source="loan_product.interest_rate_period", read_only=True)
    custom_field_definitions = serializers.SerializerMethodField()
    product_category       = serializers.SerializerMethodField()
    sub_status            = serializers.SerializerMethodField()
    product_changeable     = serializers.SerializerMethodField()
    owed                   = serializers.SerializerMethodField()
    display_status         = serializers.SerializerMethodField()
    days_past_due          = serializers.SerializerMethodField()
    in_duplum              = serializers.SerializerMethodField()
    penalty_terms          = serializers.SerializerMethodField()

    class Meta:
        model = LoanApplication
        fields = [
            'id', 'application_ref', 'loan_product',
            'principal_amount', 'interest_rate', 'interest_rate_period', 'term_override', 'cycle_override', 'term_unit_override', 'term_label', 'upfront_fee',
            'loan_yield', 'processing_fee', 'legal_fee_rate', 'legal_fee', 'total_repayment',
            'net_disbursement', 'disbursement_amount', 'interest_withheld', 'withholds', 'extra_fees',
            'outstanding_balance', 'loan_status',
            'application_date', 'due_date', 'disbursement_date',
            'disbursement_error_message', 'disbursement_failed_at', 'disbursement_failure_code',
            'can_retry_disbursement',
            'has_rollover', 'rolled_over_from', 'topup', 'topped_up_by', 'topup_options', 'restructured_on', 'charges_frozen',
            'assigned_officer', 'branch',
            'applicant', 'payments', 'guarantors', 'audit_logs',
            'loan_penalty', 'written_off_on', 'written_off_amount', 'needs_review', 'sub_status', 'sub_status_set_on', 'product_changeable', 'owed', 'display_status', 'days_past_due', 'in_duplum', 'penalty_terms',
            'imported_from', 'imported_on', 'external_ref', 'source_status', 'import_discrepancies',
            'custom_fields', 'custom_field_definitions', 'product_category', 'disbursement_reference',
            'payee_type', 'payee_kind', 'payee_name', 'payee_channel', 'payee_account', 'payee_reference', 'payee_bank',
        ]

    # Money fields that are only stored at approval.
    QUOTED_FIELDS = ('loan_yield', 'processing_fee', 'legal_fee', 'total_repayment', 'net_disbursement',
                     'disbursement_amount', 'interest_withheld', 'extra_fees')

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if obj.loan_status == obj.LoanStatus.PENDING:
            # Show what approval will work out (and what the application form showed), not the
            # zeros stored until then. Worked out on a copy; nothing is saved.
            quote = copy.copy(obj)
            quote.extra_fees = copy.deepcopy(obj.extra_fees)
            try:
                quote._calculate_loan_details()
            except ValidationError:
                return data
            for name in self.QUOTED_FIELDS:
                field = self.fields[name]
                value = field.get_attribute(quote)
                data[name] = None if value is None else field.to_representation(value)
        return data

    def get_days_past_due(self, obj):
        from settings.utils import days_past_due
        if obj.loan_status not in (obj.LoanStatus.ACTIVE, obj.LoanStatus.DISBURSED):
            return 0
        return days_past_due(obj.due_date)

    def get_display_status(self, obj):
        return obj.display_status()

    def get_owed(self, obj):
        """What the client owes now, by component (payments settle penalty → fees → interest → principal)."""
        from decimal import Decimal
        from loans.services.cycle_service import _unpaid
        out = {"principal": Decimal("0"), "interest": Decimal("0"), "fees": Decimal("0"), "penalty": Decimal("0")}
        for row in obj.repayment_schedule.all():
            for k, v in _unpaid(row).items():
                out[k] += v
        return {k: str(v.quantize(Decimal("0.01"))) for k, v in out.items()}

    def get_in_duplum(self, obj):
        """The product's in duplum cap and, on a running loan it applies to, how much is used."""
        from loans.services import in_duplum
        if obj.loan_status not in ("Disbursed", "Active"):
            return {"mode": in_duplum.mode(obj), "active": False}
        try:
            return in_duplum.status(obj)
        except Exception:
            return {"mode": in_duplum.mode(obj), "active": False}

    def get_penalty_terms(self, obj):
        """This loan's penalty in words, for its statement."""
        from loans.services import maturity_service
        product = obj.loan_product
        action = maturity_service.effective_action(obj)
        value = product.maturity_penalty_value or 0
        if value > 0 and action in ("penalty", "rollover_penalty", "cycle"):
            basis = product.maturity_penalty_basis
            text = (f"{value:,.2f} fixed" if basis == "fixed"
                    else f"{float(value):g}% of the principal owed" if basis == "principal"
                    else f"{float(value):g}% of the unpaid balance")
            if action == "cycle" and product.maturity_penalty_daily:
                text += " a day"
            grace = maturity_service.grace_days(obj)
            return f"{text}, after {grace} grace day{'' if grace == 1 else 's'}" if grace else text
        if obj.penalty_waived:
            return "None"
        rules = [r.name for r in product.penalty_rules.filter(is_active=True)]
        return ", ".join(rules) if rules else None

    def get_product_changeable(self, obj):
        from loans.services.change_product import can_change_product
        return can_change_product(obj)

    def get_sub_status(self, obj):
        sub = obj.effective_sub_status
        return sub.as_dict() if sub else None

    def get_product_category(self, obj):
        c = obj.product_category
        return {"id": c.id, "name": c.name} if c else None

    def get_custom_field_definitions(self, obj):
        """The loan fields for this product, plus any field a value is stored under (e.g. imported)."""
        from loans.models import CustomField
        from loans.services.custom_fields import definitions
        defs = {f.key: f for f in definitions("loan", obj.loan_product, None, obj.product_category)}
        extra = set(obj.custom_fields or {}) - set(defs)
        if extra:
            defs.update({f.key: f for f in CustomField.objects.filter(entity="loan", key__in=extra)})
        return [{"key": f.key, "label": f.label, "field_type": f.field_type, "options": f.options,
                 "required": f.required, "help_text": f.help_text} for f in defs.values()]

    def get_withholds(self, obj):
        """Which charges come off the payout (the rest are in total_repayment)."""
        return {c: obj.loan_product.withholds(c) for c in ("processing_fee", "legal_fee", "interest")}

    def get_assigned_officer(self, obj):
        if not obj.assigned_officer_id:
            return None
        return {"id": obj.assigned_officer_id, "full_name": obj.assigned_officer.full_name}

    def get_branch(self, obj):
        if not obj.branch_id:
            return None
        return {"id": obj.branch_id, "name": obj.branch.name}

    def get_can_retry_disbursement(self, obj):
        if obj.loan_status != obj.LoanStatus.DISBURSEMENT_FAILED:
            return False
        from finance.models.b2c_transactions import MpesaB2CTransaction
        return not obj.mpesa_b2c_transactions.filter(
            status__in=[MpesaB2CTransaction.TransactionStatus.INITIATED,
                        MpesaB2CTransaction.TransactionStatus.PROCESSING],
        ).exists()

    def get_loan_product(self, obj):
        from loans.services.collateral_sale import in_default, product_uses_collateral
        return {"id": obj.loan_product_id, "name": obj.loan_product.name,
                "disbursement_type": obj.loan_product.disbursement_type,
                "uses_collateral": product_uses_collateral(obj.loan_product),
                "in_default": in_default(obj),
                "extension_days": obj.loan_product.extension_days,
                "extension_rate": obj.loan_product.extension_rate,
                "installment_frequency": obj.loan_product.installment_frequency}

    def get_payments(self, obj):
        ledger_qs = GeneralLedger.objects.filter(member=obj.applicant, loan_application=obj).order_by('transaction_date')
        return LoanPaymentSerializer(ledger_qs, many=True).data

    def get_upfront_fee(self, obj):
        """Processing fee paid before disbursement — due / received / payments (None if the product doesn't)."""
        from loans.services import upfront_fee
        return upfront_fee.status(obj)

    def get_guarantors(self, obj):
        qs = obj.guarantors.filter(is_active=True).select_related('member__tenant_user', 'member_guarantor')
        return LoanGuarantorSerializer(qs, many=True, context=self.context).data

    def get_audit_logs(self, obj):
        qs = obj.audit_logs.order_by('-created_at')
        return LoanAuditLogSerializer(qs, many=True).data

    def get_has_rollover(self, obj):
        return obj.has_rollover

    def get_topup(self, obj):
        """This loan tops up an earlier one: that loan, the balance it clears, and the payout before it."""
        if not obj.topup_of_id:
            return None
        from loans.services.topup_service import payoff_for
        return {
            "id": obj.topup_of_id,
            "application_ref": obj.topup_of.application_ref,
            "payoff": str(payoff_for(obj)),
            "mode": obj.topup_payoff_mode or "principal",
            "settled": obj.topup_payoff is not None,
            "base_disbursement_amount": str(obj.base_disbursement_amount),
        }

    def get_topup_options(self, obj):
        """For a running loan: what a top-up would clear today — principal + arrears, or the full balance."""
        if obj.loan_status not in ("Active", "Disbursed"):
            return None
        from loans.services.topup_service import payoff_options
        return payoff_options(obj)

    def get_topped_up_by(self, obj):
        """The latest top-up of this loan (in progress or paid out), if any."""
        t = obj.topups.exclude(loan_status=LoanApplication.LoanStatus.REJECTED).order_by("-pk").first()
        return {"id": t.pk, "application_ref": t.application_ref, "loan_status": t.loan_status} if t else None

    def get_rolled_over_from(self, obj):
        if obj.rolled_over_from_id:
            return {
                "id": obj.rolled_over_from_id,
                "application_ref": obj.rolled_over_from.application_ref,
            }
        return None
