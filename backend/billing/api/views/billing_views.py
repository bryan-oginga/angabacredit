import logging
import re

from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

# Billing is the lender's own LendPoint account: business admins only —
# never borrowers, investors or other staff.
from lendpoint.common.permissions.base import HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin

from billing.mpesa import payment_options
from invoicing.models import Invoice
from subscriptions.models.client_subscription import ClientSubscription
from billing.api.serializers.invoice_serializer import InvoiceListSerializer, InvoiceDetailSerializer
from billing.api.serializers.subscription_serializer import SubscriptionInfoSerializer

logger = logging.getLogger('billing')

KES_PRICE_RE = re.compile(r"\s*\b(?:KES|KSh)\.?\s*[\d,]+(?:\s*/\s*\w+)?\.?", re.I)


class BillingPlanListView(APIView):
    """
    Plans a tenant can pick on the paywall / billing pages. Lives under
    /billing/ (tenant schema, reachable while suspended) because
    /subscriptions/plans/ runs in the public schema, where
    TenantJWTAuthentication rightly rejects a tenant token.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request):
        from subscriptions.models.subscription_plans import SubscriptionPlan
        from subscriptions.api.serializers.plans_serializer import SubscriptionPlanListSerializer

        from billing.mpesa import billing_currency
        plans = (SubscriptionPlan.objects.filter(is_active=True, is_trial=False)
                 .prefetch_related("features__feature").order_by("monthly_price"))
        # Prices in what this lender pays in: KES in Kenya, USD elsewhere.
        currency = billing_currency(request.tenant)
        from billing.fx import display_options
        display = display_options(request.tenant, currency)
        data = SubscriptionPlanListSerializer(plans, many=True).data
        for row, plan in zip(data, plans):
            row["monthly_price"] = str(plan.price_in(currency, "monthly"))
            row["yearly_price"] = str(plan.price_in(currency, "yearly"))
            row["currency"] = currency
            row.update(display)
            # Descriptions used to quote the Kenyan price ("… KES 5,000/mo.").
            row["description"] = KES_PRICE_RE.sub("", row.get("description") or "").strip()
        return Response({"success": True, "count": len(plans), "currency": currency, **display, "data": data})


class BillingSubscriptionView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request):
        client = request.tenant
        try:
            subscription = ClientSubscription.objects.select_related('plan', 'pending_plan').get(client=client)
        except ClientSubscription.DoesNotExist:
            return Response({"success": False, "message": "No subscription found.",
                             "data": {"payment": payment_options(client)}}, status=404)

        serializer = SubscriptionInfoSerializer(subscription, context={'client': client})
        from billing.sms_billing import summary, usage
        from clients.services.platform_sms import current_allowance
        # on_platform False: they send on their own SMS account (codes it fails to send still count here).
        sms = {**summary(subscription.client), **usage(subscription.client),
               "on_platform": current_allowance() is not None}
        return Response({"success": True, "data": {**serializer.data, "payment": payment_options(client), "sms": sms}})


class BillingInvoiceListView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request):
        client = request.tenant
        from billing.checkout import align_invoice_currency
        invoices = Invoice.objects.filter(client=client).order_by('-created_at')
        for invoice in invoices.filter(is_paid=False).select_related('subscription__plan', 'subscription__pending_plan', 'target_plan'):
            align_invoice_currency(invoice)
        serializer = InvoiceListSerializer(invoices, many=True)
        return Response({
            "success": True,
            "count": invoices.count(),
            "data": serializer.data,
        })


class BillingInvoiceDetailView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request, pk):
        client = request.tenant
        try:
            invoice = Invoice.objects.select_related('subscription__plan').get(pk=pk, client=client)
        except Invoice.DoesNotExist:
            return Response({"success": False, "message": "Invoice not found."}, status=404)

        from billing.checkout import align_invoice_currency
        align_invoice_currency(invoice)
        serializer = InvoiceDetailSerializer(invoice, context={'client': client})
        return Response({"success": True, "data": serializer.data})


class BillingInvoiceDownloadView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request, pk):
        from invoicing.utils.generate_invoice_pdf import render_invoice_pdf

        client = request.tenant
        try:
            invoice = Invoice.objects.select_related('subscription__plan').get(pk=pk, client=client)
        except Invoice.DoesNotExist:
            return Response({"success": False, "message": "Invoice not found."}, status=404)

        pdf = render_invoice_pdf(invoice)
        if not pdf:
            logger.error(f"[BillingInvoiceDownload] PDF generation failed for invoice={invoice.invoice_number}")
            return Response(
                {"success": False, "message": "Could not generate invoice PDF. Please try again."},
                status=500,
            )

        filename = f"INVOICE-{invoice.invoice_number}.pdf"
        response = HttpResponse(pdf, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
