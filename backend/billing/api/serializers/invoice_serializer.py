from django.utils import timezone
from rest_framework import serializers
from invoicing.models import Invoice


def live_invoice_status(invoice):
    """The stored status is only recomputed on save, so an unpaid invoice
    kept saying "Pending" after its due date. Work it out on read instead."""
    if invoice.is_paid:
        return "Paid"
    if invoice.due_date and invoice.due_date < timezone.localdate():
        return "Overdue"
    return "Pending"


class InvoiceListSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    balance_due = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    is_part_paid = serializers.BooleanField(read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    days_until_due = serializers.IntegerField(read_only=True)
    target_plan_name = serializers.CharField(source='target_plan.name', read_only=True, default=None)

    class Meta:
        model = Invoice
        fields = [
            'id', 'invoice_number', 'amount_due', 'issue_date', 'due_date',
            'status', 'is_paid', 'payment_date', 'payment_method', 'payment_reference',
            'is_overdue', 'days_until_due', 'billing_period_months', 'created_at',
            'invoice_description', 'target_plan_name', 'amount_paid', 'balance_due', 'is_part_paid',
            'line_items', 'currency',
        ]

    def get_status(self, obj):
        return live_invoice_status(obj)


class InvoiceDetailSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    balance_due = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    is_part_paid = serializers.BooleanField(read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    days_until_due = serializers.IntegerField(read_only=True)
    plan_name = serializers.SerializerMethodField()
    plan_price = serializers.SerializerMethodField()
    organization_name = serializers.SerializerMethodField()
    billing_address = serializers.SerializerMethodField()
    organization_email = serializers.SerializerMethodField()
    phone_number = serializers.SerializerMethodField()
    contact_name = serializers.SerializerMethodField()
    account_number = serializers.SerializerMethodField()
    period_start = serializers.SerializerMethodField()
    period_end = serializers.SerializerMethodField()
    paybill = serializers.SerializerMethodField()
    issuer = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            'id', 'invoice_number', 'invoice_description', 'invoice_type',
            'amount_due', 'issue_date', 'due_date', 'status', 'is_paid',
            'payment_date', 'payment_method', 'payment_reference',
            'is_overdue', 'days_until_due', 'plan_name', 'plan_price',
            'organization_name', 'billing_address', 'organization_email', 'phone_number',
            'contact_name', 'account_number', 'billing_period_months', 'period_start', 'line_items',
            'period_end', 'paybill', 'issuer', 'created_at', 'updated_at',
            'amount_paid', 'balance_due', 'is_part_paid', 'currency',
        ]

    def get_status(self, obj):
        return live_invoice_status(obj)

    def get_plan_name(self, obj):
        try:
            return obj.subscription.plan.name
        except Exception:
            return None

    def get_plan_price(self, obj):
        try:
            return obj.subscription.monthly_price_for(obj.subscription.plan)
        except Exception:
            return None

    def _client(self, obj):
        return self.context.get('client') or obj.client

    def get_organization_name(self, obj):
        return getattr(self._client(obj), 'organization_name', None)

    def get_billing_address(self, obj):
        return getattr(self._client(obj), 'billing_address', None)

    def get_organization_email(self, obj):
        return getattr(self._client(obj), 'organization_email', None)

    def get_phone_number(self, obj):
        return getattr(self._client(obj), 'phone_number', None)

    def get_contact_name(self, obj):
        c = self._client(obj)
        return f"{getattr(c, 'first_name', '') or ''} {getattr(c, 'last_name', '') or ''}".strip() or None

    def get_account_number(self, obj):
        return getattr(self._client(obj), 'account_number', None)

    def _period(self, obj):
        # Same window the PDF prints, so the page and the download agree.
        if not hasattr(obj, '_period_cache'):
            from invoicing.utils.generate_invoice_pdf import _billing_period
            try:
                obj._period_cache = _billing_period(obj)
            except Exception:
                obj._period_cache = (None, None)
        return obj._period_cache

    def get_period_start(self, obj):
        return self._period(obj)[0]

    def get_period_end(self, obj):
        return self._period(obj)[1]

    def get_paybill(self, obj):
        from django.conf import settings
        return getattr(settings, 'PLATFORM_MPESA_SHORTCODE', '') or None

    def get_issuer(self, obj):
        from lendpoint.pdf import brand
        return {
            'name': brand.PLATFORM_NAME,
            'company': brand.PLATFORM_COMPANY,
            'site': brand.platform_site(),
            'email': brand.platform_email(),
            'phone': brand.PLATFORM_PHONE,
        }
