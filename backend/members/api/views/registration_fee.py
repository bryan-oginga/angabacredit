"""
GET  /api/v1/members/<member_id>/registration-fee/   the fee's status (see registration_fee.status)
POST /api/v1/members/<member_id>/registration-fee/
     {"amount"?, "method": "MPESA"|"BANK"|"CASH", "receipt"?, "received_on"?, "note"?}
     records a payment of the client's registration fee as income
     (members.services.registration_fee.record_payment). amount defaults to what's owed.
     A receipt that's on Unmatched payments is taken from there.
GET  /api/v1/members/<member_id>/registration-fee/receipts/<payment_id>/
     a printable receipt for one registration fee payment. The number comes
     from the payment's id, so a reprint gives the same number.
"""
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from lendpoint.common.scoping import BranchScopedQuerysetMixin
from members.models import Member
from members.services import registration_fee as reg
from tenant_accounts.permissions.base import can


class _PaymentSerializer(serializers.Serializer):
    amount      = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    method      = serializers.ChoiceField(choices=reg.METHODS, default="MPESA")
    receipt     = serializers.CharField(required=False, allow_blank=True, max_length=100)
    received_on = serializers.DateField(required=False, allow_null=True)
    note        = serializers.CharField(required=False, allow_blank=True, max_length=300)


class MemberRegistrationFeeView(BranchScopedQuerysetMixin, APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", GET="view", POST="change")]
    branch_lookup = "tenant_user__branch"
    officer_lookup = None
    agent_lookup = "registered_by"
    members_scoped = True

    def _member(self, member_id):
        return get_object_or_404(self.scope_to_branch(Member.objects.all()), pk=member_id)

    def get(self, request, member_id):
        return Response(reg.status(self._member(member_id)))

    def post(self, request, member_id):
        member = self._member(member_id)
        if "mode" in request.data:
            return self._set_mode(member, request.data.get("mode"))
        tenant_user = getattr(request.user, "tenant_profile", None)
        if tenant_user is None or not tenant_user.has_module_perm("members", "registration_fee"):
            return Response({"detail": "You can't receive registration fees. Ask your administrator."},
                            status=status.HTTP_403_FORBIDDEN)
        ser = _PaymentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        by = getattr(tenant_user, "full_name", "") or getattr(request.user, "email", "")
        try:
            reg.record_payment(member, data.get("amount"), method=data["method"],
                               receipt=data.get("receipt", ""), received_on=data.get("received_on"),
                               recorded_by=by, note=data.get("note", ""))
        except ValidationError as e:
            return Response({"detail": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        try:
            from tenantaudit.activity import log_event
            log_event("member", "update", f"Registration fee payment recorded for {member.full_name}")
        except Exception:
            pass
        member.refresh_from_db()
        return Response(reg.status(member), status=status.HTTP_201_CREATED)

    @staticmethod
    def _set_mode(member, mode):
        """{"mode": "upfront" | "loan"} — how this client pays (Settings allowing "Either")."""
        try:
            mode = reg.validate_mode(mode)
        except ValidationError as e:
            return Response({"detail": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        if member.registration_fee_paid:
            return Response({"detail": "The fee is already paid."}, status=status.HTTP_400_BAD_REQUEST)
        loan = member.registration_fee_loan if member.registration_fee_loan_id else None
        if loan is not None and loan.loan_status != "Rejected" and mode != "loan":
            return Response({"detail": f"The fee is already on loan {loan.application_ref}."},
                            status=status.HTTP_400_BAD_REQUEST)
        member.registration_fee_mode = mode
        member.save(update_fields=["registration_fee_mode"])
        return Response(reg.status(member))


class RegistrationFeeReceiptView(MemberRegistrationFeeView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", "view")]

    def get(self, request, member_id, payment_id):
        from loans.services.agreement import currency_symbol, organisation

        member = self._member(member_id)
        payment = get_object_or_404(reg.payments(member), pk=payment_id)
        tu = member.tenant_user
        me = getattr(request.user, "tenant_profile", None)
        return Response({
            "kind": "registration",
            "organisation": organisation(request),
            "currency": currency_symbol(),
            "receipt_number": f"REG-{payment.pk:06d}",
            "date": payment.received_on,
            "amount": payment.amount,
            "method": payment.get_received_into_display(),
            "reference": payment.reference,
            "borrower": {"name": member.full_name, "phone": getattr(tu, "phone_number", "") or "",
                         "membership_number": member.membership_number},
            "fee": {"amount": reg.amount_due(), "paid_to_date": reg.received(member),
                    "paid": member.registration_fee_paid},
            "printed_by": getattr(me, "full_name", "") or payment.recorded_by,
        })

    def post(self, request, *args, **kwargs):
        return Response(status=status.HTTP_405_METHOD_NOT_ALLOWED)
