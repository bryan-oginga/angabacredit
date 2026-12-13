"""
Platform-wide billing views for the super-admin portal.

These are distinct from billing.api.views, which is tenant-scoped
(request.tenant) for a client's own self-service billing page. Here a
super-admin looks across every client at once — invoices, payment
attempts, and a billing summary for the admin dashboard.

Note on payment records: billing.models.SubscriptionPayment exists but
nothing in the codebase currently creates rows in it, so it's not a usable
data source. Platform billing is Paystack-only going forward — new rows
only ever land in billing.models.PaystackTransaction now — but
billing.models.BillingSTKTransaction (the old M-Pesa STK rail, since
retired) still holds real historical payment history that must stay
visible here, so AdminPaymentListView merges both into one normalized
list rather than dropping the M-Pesa era's records.
"""
import logging
from decimal import Decimal

from django.core.paginator import Paginator
from django.db.models import Q, Sum, Count
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response

from rest_framework.permissions import IsAdminUser
from clients.models.client import Client
from invoicing.models import Invoice
from billing.models import BillingSTKTransaction, PaystackTransaction
from subscriptions.models.client_subscription import ClientSubscription

logger = logging.getLogger("clients")


def _paginate(request, queryset, serialize_fn):
    page_number = int(request.query_params.get("page", 1) or 1)
    page_size = min(int(request.query_params.get("page_size", 20) or 20), 100)

    paginator = Paginator(queryset, page_size)
    page = paginator.get_page(page_number)

    return {
        "success": True,
        "count": paginator.count,
        "page": page.number,
        "num_pages": paginator.num_pages,
        "has_next": page.has_next(),
        "has_previous": page.has_previous(),
        "data": [serialize_fn(obj) for obj in page.object_list],
    }


class AdminInvoiceListView(APIView):
    """
    GET /api/v1/clients/invoices/?status=&client_id=&q=&page=&page_size=

    Every invoice across every tenant — the list the sidebar's Billing
    page has promised since it was stubbed out.
    """
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = (
            Invoice.objects
            .select_related("client", "subscription__plan")
            .order_by("-created_at")
        )

        status_filter = request.query_params.get("status", "").strip()
        if status_filter:
            qs = qs.filter(status=status_filter)

        client_id = request.query_params.get("client_id", "").strip()
        if client_id:
            qs = qs.filter(client_id=client_id)

        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(invoice_number__icontains=q) |
                Q(client__organization_name__icontains=q) |
                Q(client__account_number__icontains=q)
            )

        def serialize(inv):
            return {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "client_id": inv.client_id,
                "organization_name": inv.client.organization_name,
                "account_number": inv.client.account_number,
                "plan_name": inv.subscription.plan.name if inv.subscription else None,
                "invoice_type": inv.invoice_type,
                "description": inv.invoice_description or "",
                "amount_due": str(inv.amount_due),
                "currency": inv.currency or "KES",
                "status": inv.status,
                "is_paid": inv.is_paid,
                "is_overdue": inv.is_overdue,
                "days_until_due": inv.days_until_due,
                "issue_date": inv.issue_date.isoformat() if inv.issue_date else None,
                "due_date": inv.due_date.isoformat() if inv.due_date else None,
                "payment_date": inv.payment_date.isoformat() if inv.payment_date else None,
                "payment_method": inv.payment_method or "",
                "payment_reference": inv.payment_reference or "",
            }

        return Response(_paginate(request, qs, serialize))


class AdminInvoiceDetailView(APIView):
    """
    GET /api/v1/clients/invoices/<int:pk>/

    Single invoice, across any tenant — used by the admin Invoice Detail
    page. Mutations (mark paid) go through the existing per-client
    ClientInvoiceMarkPaidView at /clients/<id>/invoices/<invoice_id>/paid/,
    which this detail payload gives the frontend everything it needs to call.
    """
    permission_classes = [IsAdminUser]

    def get(self, request, pk):
        try:
            inv = Invoice.objects.select_related("client", "subscription__plan").get(pk=pk)
        except Invoice.DoesNotExist:
            return Response({"success": False, "message": "Invoice not found."}, status=404)

        stk_attempts = [
            {
                "method": "M-Pesa",
                "checkout_request_id": t.checkout_request_id,
                "status": t.status,
                "phone_number": t.phone_number,
                "mpesa_receipt": t.mpesa_receipt,
                "result_description": t.result_description,
                "created_at": t.created_at.isoformat(),
            }
            for t in inv.stk_transactions.order_by("-created_at")[:10]
        ] + [
            {
                "method": "Paystack",
                "checkout_request_id": t.reference,
                "status": t.status,
                "phone_number": t.email,
                "mpesa_receipt": t.paystack_receipt,
                "result_description": t.gateway_response,
                "created_at": t.created_at.isoformat(),
            }
            for t in inv.paystack_transactions.order_by("-created_at")[:10]
        ]
        stk_attempts.sort(key=lambda a: a["created_at"], reverse=True)

        return Response({
            "success": True,
            "data": {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "client_id": inv.client_id,
                "organization_name": inv.client.organization_name,
                "account_number": inv.client.account_number,
                "plan_name": inv.subscription.plan.name if inv.subscription else None,
                "invoice_type": inv.invoice_type,
                "description": inv.invoice_description or "",
                "amount_due": str(inv.amount_due),
                "currency": inv.currency or "KES",
                "status": inv.status,
                "is_paid": inv.is_paid,
                "is_overdue": inv.is_overdue,
                "days_until_due": inv.days_until_due,
                "issue_date": inv.issue_date.isoformat() if inv.issue_date else None,
                "due_date": inv.due_date.isoformat() if inv.due_date else None,
                "payment_date": inv.payment_date.isoformat() if inv.payment_date else None,
                "payment_method": inv.payment_method or "",
                "payment_reference": inv.payment_reference or "",
                "stk_attempts": stk_attempts,
            },
        })


class AdminPaymentListView(APIView):
    """
    GET /api/v1/clients/payments/?status=&client_id=&q=&page=&page_size=

    Every payment attempt against a platform subscription — M-Pesa STK
    (historical; the rail was retired in favor of Paystack) and Paystack
    (current, covers card + mobile money) — merged into one normalized,
    chronologically sorted list so reconciliation has a single view
    regardless of which rail was live when a given payment happened.
    """
    permission_classes = [IsAdminUser]

    def get(self, request):
        status_filter = request.query_params.get("status", "").strip().upper()
        client_id = request.query_params.get("client_id", "").strip()
        q = request.query_params.get("q", "").strip()

        stk_qs = BillingSTKTransaction.objects.select_related("client", "invoice").order_by("-created_at")
        paystack_qs = PaystackTransaction.objects.select_related("client", "invoice").order_by("-created_at")

        if status_filter:
            stk_qs = stk_qs.filter(status=status_filter)
            paystack_qs = paystack_qs.filter(status=status_filter)
        if client_id:
            stk_qs = stk_qs.filter(client_id=client_id)
            paystack_qs = paystack_qs.filter(client_id=client_id)
        if q:
            stk_qs = stk_qs.filter(
                Q(mpesa_receipt__icontains=q) |
                Q(checkout_request_id__icontains=q) |
                Q(phone_number__icontains=q) |
                Q(client__organization_name__icontains=q)
            )
            paystack_qs = paystack_qs.filter(
                Q(paystack_receipt__icontains=q) |
                Q(reference__icontains=q) |
                Q(email__icontains=q) |
                Q(client__organization_name__icontains=q)
            )

        def serialize_stk(txn):
            return {
                "id": f"stk-{txn.id}",
                "method": "M-Pesa",
                "client_id": txn.client_id,
                "organization_name": txn.client.organization_name,
                "account_number": txn.client.account_number,
                "invoice_number": txn.invoice.invoice_number if txn.invoice else None,
                "phone_number": txn.phone_number,
                "amount": str(txn.amount),
                "currency": "KES",
                "status": txn.status,
                "checkout_request_id": txn.checkout_request_id,
                "mpesa_receipt": txn.mpesa_receipt,
                "result_description": txn.result_description,
                "is_successful": txn.is_successful,
                "is_terminal": txn.is_terminal,
                "created_at": txn.created_at,
                "updated_at": txn.updated_at,
            }

        def serialize_paystack(txn):
            return {
                "id": f"paystack-{txn.id}",
                "method": "Paystack",
                "client_id": txn.client_id,
                "organization_name": txn.client.organization_name,
                "account_number": txn.client.account_number,
                "invoice_number": txn.invoice.invoice_number if txn.invoice else None,
                "phone_number": txn.email,
                "amount": str(txn.amount),
                "currency": txn.currency or "KES",
                "status": txn.status,
                "checkout_request_id": txn.reference,
                "mpesa_receipt": txn.paystack_receipt,
                "result_description": txn.gateway_response,
                "is_successful": txn.is_successful,
                "is_terminal": txn.is_terminal,
                "created_at": txn.created_at,
                "updated_at": txn.updated_at,
            }

        merged = [serialize_stk(t) for t in stk_qs] + [serialize_paystack(t) for t in paystack_qs]
        merged.sort(key=lambda row: row["created_at"], reverse=True)
        for row in merged:
            row["created_at"] = row["created_at"].isoformat()
            row["updated_at"] = row["updated_at"].isoformat()

        return Response(_paginate(request, merged, lambda row: row))


class AdminSubscriptionListView(APIView):
    """
    GET /api/v1/clients/subscriptions/?status=&is_trial=&q=&page=&page_size=

    Every client's current subscription — the plan-instance view the
    Subscriptions sidebar entry has promised. Plan *definitions* are
    managed separately under subscriptions.api (Plans/Features); this is
    which client is on which plan, and its trial/renewal state. Changing
    a client's plan or extending their period is done from the client's
    own detail page (ClientSubscriptionView), which this list links into.
    """
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = (
            ClientSubscription.objects
            .select_related("client", "plan")
            .order_by("-start_date")
        )

        status_filter = request.query_params.get("status", "").strip()
        if status_filter:
            qs = qs.filter(subscription_status=status_filter)

        is_trial = request.query_params.get("is_trial", "").strip()
        if is_trial:
            qs = qs.filter(is_trial=is_trial.lower() == "true")

        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(client__organization_name__icontains=q) |
                Q(client__account_number__icontains=q) |
                Q(plan__name__icontains=q)
            )

        def serialize(sub):
            return {
                "id": sub.id,
                "client_id": sub.client_id,
                "organization_name": sub.client.organization_name,
                "account_number": sub.client.account_number,
                "client_status": sub.client.status,
                "plan_id": sub.plan_id,
                "plan_name": sub.plan.name,
                "billing_cycle": sub.plan.billing_cycle,
                "monthly_price": str(sub.monthly_price_for(sub.plan)),
                "full_monthly_price": str(sub.plan.monthly_price),
                "discount_active": sub.discount_active,
                "start_date": sub.start_date.isoformat(),
                "end_date": sub.end_date.isoformat(),
                "next_billing_date": sub.next_billing_date.isoformat(),
                "subscription_status": sub.subscription_status,
                "is_trial": sub.is_trial,
                "is_cancelled": sub.is_cancelled,
                "days_remaining": max((sub.end_date - timezone.now().date()).days, 0),
            }

        return Response(_paginate(request, qs, serialize))


class AdminBillingSummaryView(APIView):
    """
    GET /api/v1/clients/billing-summary/

    Platform-wide billing health for the admin dashboard: MRR, collected
    this month, outstanding, overdue count, trials expiring soon.
    """
    permission_classes = [IsAdminUser]

    def get(self, request):
        now = timezone.now()
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        week_from_now = now + timezone.timedelta(days=7)

        # Totals in KES: USD invoices (lenders outside Kenya) are converted at
        # billing.mpesa.KES_PER_USD so the figures add up.
        from billing.mpesa import KES_PER_USD
        invoice_agg = {"outstanding": Decimal("0.00"), "collected_this_month": Decimal("0.00")}
        for row in Invoice.objects.order_by().values("currency").annotate(
            outstanding=Sum("amount_due", filter=Q(is_paid=False)),
            collected_this_month=Sum(
                "amount_due", filter=Q(is_paid=True, payment_date__gte=month_start.date())
            ),
        ):
            rate = KES_PER_USD if row["currency"] == "USD" else 1
            invoice_agg["outstanding"] += (row["outstanding"] or 0) * rate
            invoice_agg["collected_this_month"] += (row["collected_this_month"] or 0) * rate
        invoice_agg["overdue_count"] = Invoice.objects.filter(status="Overdue").count()

        active_subs = ClientSubscription.objects.filter(
            subscription_status="active", is_cancelled=False
        ).select_related("plan")

        mrr = Decimal("0.00")
        for sub in active_subs:
            if sub.is_trial:
                continue
            # What clients actually pay (agreed discounts included), in KES.
            monthly = sub.monthly_price_for(sub.plan) if sub.plan.billing_cycle == "monthly"                 else (sub.yearly_price_for(sub.plan) or Decimal("0.00")) / 12
            mrr += monthly * (KES_PER_USD if sub.currency == "USD" else 1)

        client_counts = Client.objects.aggregate(
            total=Count("id"),
            active=Count("id", filter=Q(status=Client.Status.ACTIVE)),
            suspended=Count("id", filter=Q(status=Client.Status.SUSPENDED)),
            trialing=Count("id", filter=Q(trial_ends_at__isnull=False, trial_ends_at__gte=now)),
        )

        trials_expiring_soon = Client.objects.filter(
            trial_ends_at__isnull=False,
            trial_ends_at__gte=now,
            trial_ends_at__lte=week_from_now,
            status=Client.Status.ACTIVE,
        ).count()

        activity_counts = {
            "active": Client.objects.filter(last_activity_at__gte=now - timezone.timedelta(days=7)).count(),
            "idle": Client.objects.filter(
                last_activity_at__lt=now - timezone.timedelta(days=7),
                last_activity_at__gte=now - timezone.timedelta(days=30),
            ).count(),
        }
        activity_counts["dormant"] = client_counts["total"] - activity_counts["active"] - activity_counts["idle"]

        return Response({
            "success": True,
            "data": {
                "mrr": str(mrr.quantize(Decimal("0.01"))),
                "outstanding": str(invoice_agg["outstanding"] or Decimal("0.00")),
                "collected_this_month": str(invoice_agg["collected_this_month"] or Decimal("0.00")),
                "overdue_invoices": invoice_agg["overdue_count"],
                "trials_expiring_soon": trials_expiring_soon,
                "clients": client_counts,
                "activity": activity_counts,
            },
        })
