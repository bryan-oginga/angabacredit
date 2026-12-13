"""
Payment receipt for one repayment.

  GET  /api/v1/loans/receipts/<ledger_id>/

A repayment is a GeneralLedger credit (REPAYMENT / MANUAL_REPAYMENT) on a
loan. The receipt number is derived from the ledger id, so reprinting gives
the same number. "Paid to date" counts this loan's repayments up to and
including this one; the balance shown is the loan's balance today.
"""
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models.general_ledger import GeneralLedger
from lendpoint.common.permissions.base import HasTenantProfile
from loans.api.views.loan_records import _loan
from loans.services.agreement import currency_symbol, organisation
from tenant_accounts.permissions.base import can

REPAYMENT_TYPES = (GeneralLedger.TransactionType.REPAYMENT, GeneralLedger.TransactionType.MANUAL_REPAYMENT)


def receipt_number(entry):
    return f"RCT-{entry.pk:06d}"


class PaymentReceiptView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request, ledger_id):
        entry = get_object_or_404(GeneralLedger.objects.select_related("member__tenant_user"), pk=ledger_id)
        if entry.transaction_type not in REPAYMENT_TYPES or entry.loan_application_id is None:
            raise NotFound("Receipts are only issued for loan repayments.")
        loan = _loan(request, self, entry.loan_application_id)   # same visibility as the loan itself

        paid_to_date = GeneralLedger.objects.filter(
            Q(transaction_date__lt=entry.transaction_date) | Q(transaction_date=entry.transaction_date, pk__lte=entry.pk),
            loan_application=loan, transaction_type__in=REPAYMENT_TYPES,
        ).aggregate(s=Sum("amount"))["s"] or 0

        tu = entry.member.tenant_user
        me = request.user.tenant_profile
        return Response({
            "organisation": organisation(request),
            "currency": currency_symbol(),
            "receipt_number": receipt_number(entry),
            "date": entry.transaction_date,
            "amount": entry.amount,
            "method": "Mobile money" if entry.mpesa_receipt else "Manual",
            "reference": entry.mpesa_receipt or entry.reference or "",
            "description": entry.description,
            "borrower": {"name": tu.full_name, "phone": tu.phone_number or "",
                         "membership_number": entry.member.membership_number},
            "loan": {"id": loan.pk, "ref": loan.application_ref, "product": loan.loan_product.name,
                     "total_repayment": loan.total_repayment, "outstanding_balance": loan.outstanding_balance,
                     "status": loan.loan_status},
            "paid_to_date": paid_to_date,
            "printed_by": me.full_name,
        })
