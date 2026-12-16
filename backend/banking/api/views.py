"""
/api/v1/banking/

  providers/                       every bank, with the setup fields it needs (drives the setup form)
  connections/                     the lender's bank accounts (admin only)
  connections/<id>/test/           check the credentials with the bank
  connections/<id>/rotate-webhook/ new notification password
  connections/<id>/sync/           read new payments now (banks we poll, e.g. Absa)
  transactions/                    money received through banks
  payouts/                         loans sent through banks
  payouts/<id>/resolve/            settle an unconfirmed payout after checking the statement
  payout-options/                  for the disburse dialog: bank accounts that can send, and the bank list
  request-options/                 for the loan page: accounts that can send a payment prompt (MTN MoMo)
  requests/                        send a payment prompt to a client's phone for a loan
  requests/<uuid>/                 its outcome (asks the provider while it's open)
"""
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from banking.api.serializers import BankConnectionSerializer, BankPayoutSerializer, BankTransactionSerializer
from banking.bank_codes import KENYA_BANKS
from banking.models import BankConnection, BankPayout, BankTransaction, _webhook_password
from banking.providers.base import ProviderError
from banking.providers.registry import all_providers, directory_payload
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, requires_feature
from tenant_accounts.permissions.base import can
from tenant_accounts.permissions.staff import IsBusinessAdmin

ADMIN = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin, requires_feature("bank_integrations")]
PAGE = 50


class ProvidersView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        # Live banks first (with their countries), then the rest of Africa's major banks to request.
        live = [{**cls.describe(), "countries": cls.countries} for cls in all_providers()]
        return Response(live + directory_payload())


class ConnectionListView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        qs = BankConnection.objects.all()
        return Response(BankConnectionSerializer(qs, many=True, context={"request": request}).data)

    def post(self, request):
        ser = BankConnectionSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        conn = ser.save(created_by=request.tenant_user)
        return Response(BankConnectionSerializer(conn, context={"request": request}).data,
                        status=status.HTTP_201_CREATED)


class ConnectionDetailView(APIView):
    permission_classes = ADMIN

    def get(self, request, pk):
        conn = get_object_or_404(BankConnection, pk=pk)
        return Response(BankConnectionSerializer(conn, context={"request": request}).data)

    def patch(self, request, pk):
        conn = get_object_or_404(BankConnection, pk=pk)
        ser = BankConnectionSerializer(conn, data=request.data, partial=True, context={"request": request})
        ser.is_valid(raise_exception=True)
        conn = ser.save()
        return Response(BankConnectionSerializer(conn, context={"request": request}).data)

    def delete(self, request, pk):
        conn = get_object_or_404(BankConnection, pk=pk)
        try:
            conn.delete()
        except ProtectedError:
            # Has money history — keep it for the records, just switch it off.
            conn.is_active = False
            conn.save(update_fields=["is_active"])
            return Response({"detail": "This bank account has transactions, so it was switched off instead."})
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConnectionTestView(APIView):
    permission_classes = ADMIN
    throttle_scope = "staff_write"

    def post(self, request, pk):
        conn = get_object_or_404(BankConnection, pk=pk)
        try:
            message = conn.client().test_connection()
        except ProviderError as e:
            return Response({"ok": False, "detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"ok": True, "detail": message})


class ConnectionSyncView(APIView):
    permission_classes = ADMIN
    throttle_scope = "staff_write"

    def post(self, request, pk):
        from banking.services.polling import poll_connection, polls

        conn = get_object_or_404(BankConnection, pk=pk)
        if not polls(conn):
            return Response({"detail": "This bank sends payments to us itself — nothing to check."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            new = poll_connection(conn)
        except ProviderError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        conn.refresh_from_db()
        data = BankConnectionSerializer(conn, context={"request": request}).data
        data["detail"] = f"{new} new payment{'s' if new != 1 else ''} found." if new else "No new payments."
        return Response(data)


class ConnectionRotateWebhookView(APIView):
    permission_classes = ADMIN

    def post(self, request, pk):
        conn = get_object_or_404(BankConnection, pk=pk)
        conn.webhook_password = _webhook_password()
        conn.save(update_fields=["webhook_password", "updated_at"])
        return Response(BankConnectionSerializer(conn, context={"request": request}).data)


class TransactionListView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        qs = BankTransaction.objects.select_related("connection", "loan")
        if request.query_params.get("connection"):
            qs = qs.filter(connection_id=request.query_params["connection"])
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return Response(BankTransactionSerializer(qs[:PAGE], many=True).data)


class PayoutListView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        qs = BankPayout.objects.select_related("connection", "loan")
        if request.query_params.get("open") == "1":
            qs = qs.filter(status__in=BankPayout.OPEN_STATUSES)
        return Response(BankPayoutSerializer(qs[:PAGE], many=True).data)


class PayoutResolveView(APIView):
    permission_classes = ADMIN
    throttle_scope = "staff_write"

    def post(self, request, pk):
        from banking.services.payouts import resolve
        payout = get_object_or_404(BankPayout, pk=pk)
        try:
            payout = resolve(
                payout, outcome=request.data.get("outcome"), by=request.tenant_user,
                bank_reference=(request.data.get("bank_reference") or "").strip(),
                note=(request.data.get("note") or "").strip(),
            )
        except ValidationError as e:
            return Response({"detail": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(BankPayoutSerializer(payout).data)


class PayoutOptionsView(APIView):
    """Disburse dialog — any staff allowed to disburse, not only admins."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "disburse"),
                          requires_feature("bank_integrations")]

    def get(self, request):
        options = []
        for conn in BankConnection.objects.filter(is_active=True, payouts_enabled=True):
            cls = conn.provider_class
            if cls is None or not cls.available:
                continue
            options.append({
                "id": conn.pk, "name": conn.display_name, "account_number": conn.account_number,
                "can_send_mobile": "payout_mobile" in cls.capabilities,
                "can_send_bank": "payout_bank" in cls.capabilities,
            })
        return Response({"connections": options, "banks": [{"code": c, "name": n} for c, n in KENYA_BANKS]})


REPAY = [IsAuthenticated, HasTenantProfile, can("loans", "repay"), requires_feature("bank_integrations")]


class RequestOptionsView(APIView):
    """Loan page — staff who can take repayments."""
    permission_classes = REPAY

    def get(self, request):
        from banking.services.collection_requests import request_connections
        return Response({"connections": [
            {"id": c.pk, "name": c.display_name, "wallet_name": c.provider_class.wallet_name}
            for c in request_connections()
        ]})


class RequestCreateView(APIView):
    permission_classes = REPAY
    throttle_scope = "staff_stk_push"

    def post(self, request):
        from banking.services import collection_requests as cr
        from loans.api.permissions.loan_permissions import CanViewLoan
        from loans.models.loan_application import LoanApplication

        loan = get_object_or_404(LoanApplication.objects.select_related("applicant"), pk=request.data.get("loan"))
        if not CanViewLoan().has_object_permission(request, self, loan):
            return Response({"detail": "Loan not found."}, status=status.HTTP_404_NOT_FOUND)
        options = cr.request_connections()
        conn_id = request.data.get("connection")
        conn = next((c for c in options if str(c.pk) == str(conn_id)), None) if conn_id else \
            (options[0] if options else None)
        if conn is None:
            return Response({"detail": "No mobile money account is set up for payment prompts."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            req = cr.start(conn, loan, amount=request.data.get("amount"), phone=request.data.get("phone") or "",
                           requested_by=getattr(request, "tenant_user", None))
        except ValidationError as e:
            return Response({"detail": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        return Response({**cr.status_payload(req), "expires_in": conn.provider_class.request_expiry_minutes * 60},
                        status=status.HTTP_202_ACCEPTED)


class RequestStatusView(APIView):
    permission_classes = REPAY

    def get(self, request, pk):
        from banking.models import CollectionRequest
        from banking.services import collection_requests as cr
        from loans.api.permissions.loan_permissions import CanViewLoan

        req = CollectionRequest.objects.select_related("connection", "loan", "transaction").filter(pk=pk).first()
        if req is None or (req.loan and not CanViewLoan().has_object_permission(request, self, req.loan)):
            return Response({"detail": "Payment request not found."}, status=status.HTTP_404_NOT_FOUND)
        # Ask the provider while it's open — sandbox never calls back, and a callback can be missed.
        if req.status in (CollectionRequest.Status.PENDING, CollectionRequest.Status.EXPIRED) and (
                req.checked_at is None or (timezone.now() - req.checked_at).total_seconds() >= 3):
            req = cr.refresh(req)
        return Response(cr.status_payload(req))
