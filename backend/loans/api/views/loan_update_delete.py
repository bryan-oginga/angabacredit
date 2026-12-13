# loans/api/views/loan_update_delete.py
import json
import logging

import cloudinary.exceptions
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from loans.models.loan_application import LoanApplication
from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
from loans.api.serializers.loan_list_serializer import LoanApplicationsListSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from tenant_accounts.permissions.loans import (
    LoanViewPermission, LoanChangePermission, LoanDeletePermission,
)

logger = logging.getLogger(__name__)

JSON_FIELDS = ["guarantor", "extra_fees"]

CLOUDINARY_ERRORS = {
    "password-protected": "One of the uploaded files is password-protected. Please remove the password and try again.",
    "invalid image":       "One of the uploaded files is not a valid image.",
    "file too large":      "One of the uploaded files exceeds the maximum allowed size.",
}


class LoanApplicationUpdateDeleteView(APIView):
    """
    GET    /loan-applications/<id>/edit/   — retrieve full detail for the edit form
    PATCH  /loan-applications/<id>/edit/   — partial update (same fields as add)
    DELETE /loan-applications/<id>/edit/   — delete (only allowed on Pending applications)
    """
    permission_classes = [IsAuthenticated, HasTenantProfile]

    _METHOD_PERMISSIONS = {
        "GET": LoanViewPermission,
        "PATCH": LoanChangePermission,
        "DELETE": LoanDeletePermission,
    }

    def get_permissions(self):
        perms = [p() for p in self.permission_classes]
        extra = self._METHOD_PERMISSIONS.get(self.request.method)
        if extra:
            perms.append(extra())
        # Object-level only (has_permission() defaults to True) — enforced
        # via check_object_permissions() in get_object() below.
        perms.append(CanViewLoan())
        return perms

    def get_object(self, pk):
        try:
            loan = LoanApplication.objects.get(pk=pk)
        except LoanApplication.DoesNotExist:
            return None
        # Branch/officer/self scoping — same object-level rule read-only
        # detail views apply, so a staffer can't reach a loan outside their
        # branch/portfolio just because they know its pk.
        self.check_object_permissions(self.request, loan)
        return loan

    # ── GET ────────────────────────────────────────────────────────────────────
    def get(self, request, pk):
        loan = self.get_object(pk)
        if not loan:
            return Response({"detail": "Loan application not found."}, status=status.HTTP_404_NOT_FOUND)

        # Reuse the list serializer for the read — it already has all the detail fields
        serializer = LoanApplicationsListSerializer(loan, context={"request": request})
        # The guarantor the form edits (group members added by group lending aren't).
        from loans.api.serializers.loan_detail_serializer import LoanGuarantorSerializer
        from loans.services.guarantor_rules import group_guarantees, loan_guarantor
        g = loan_guarantor(loan)
        return Response({**serializer.data,
                         # This loan's own term / cycle (null / "" = the product's).
                         "term_override": loan.term_override,
                         "cycle_override": loan.cycle_override,
                         "term_unit_override": loan.term_unit_override,
                         "extra_fees": loan.extra_fees or [],
                         "guarantor": LoanGuarantorSerializer(g, context={"request": request}).data if g else None,
                         "group_guaranteed": group_guarantees(loan.applicant)})

    # ── PATCH ──────────────────────────────────────────────────────────────────
    def patch(self, request, pk):
        loan = self.get_object(pk)
        if not loan:
            return Response({"detail": "Loan application not found."}, status=status.HTTP_404_NOT_FOUND)

        # Only allow editing Pending applications
        if loan.loan_status not in ("Pending", "pending"):
            return Response(
                {
                    "success":  False,
                    "readable": f"Cannot edit a loan that is '{loan.loan_status}'. Only Pending applications can be modified.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Parse multipart if files are attached
        is_multipart = request.content_type and "multipart" in request.content_type
        if is_multipart:
            data = {}
            for key in request.data:
                if key in JSON_FIELDS:
                    continue
                values = request.data.getlist(key)
                data[key] = values[0] if len(values) == 1 else values
            for field in JSON_FIELDS:
                raw = request.data.get(field)
                if raw is None:
                    continue
                if isinstance(raw, str):
                    try:
                        data[field] = json.loads(raw)
                    except (json.JSONDecodeError, TypeError):
                        return Response(
                            {"success": False, "readable": f"Invalid format in '{field}'."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                else:
                    data[field] = raw
            for key in request.FILES:
                data[key] = request.FILES[key]
            # A form can't send null: a blank term means "use the product's".
            if data.get("term_override") == "":
                data["term_override"] = None
        else:
            data = request.data

        serializer = AddLoanApplicationSerializer(loan, data=data, partial=True,
                                                  context={"request": request, "staff_form": True})

        if not serializer.is_valid():
            logger.error(f"❌ Loan update validation failed: {serializer.errors}")
            return Response(
                {
                    "success":  False,
                    "errors":   serializer.errors,
                    "readable": _flatten_errors(serializer.errors),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            loan = serializer.save()
            logger.info(f"✅ Loan {loan.application_ref} updated")
            return Response(
                {
                    "success": True,
                    "message": "Loan application updated successfully.",
                    "data":    {"application_ref": loan.application_ref, "id": loan.id},
                },
                status=status.HTTP_200_OK,
            )
        except cloudinary.exceptions.BadRequest as exc:
            msg      = str(exc).lower()
            friendly = next((v for k, v in CLOUDINARY_ERRORS.items() if k in msg), f"File upload failed: {exc}")
            return Response({"success": False, "readable": friendly}, status=status.HTTP_400_BAD_REQUEST)

        except DjangoValidationError as exc:
            messages = exc.messages if hasattr(exc, "messages") else [str(exc)]
            readable = messages[0] if messages else str(exc)
            return Response({"success": False, "readable": readable}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as exc:
            logger.exception("❌ Unexpected error updating loan")
            return Response({"success": False, "message": "Something went wrong."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # ── DELETE ─────────────────────────────────────────────────────────────────
    def delete(self, request, pk):
        from django.db import transaction as db_transaction
        from loans.models.loan_rollover import LoanRollover

        loan = self.get_object(pk)
        if not loan:
            return Response({"detail": "Loan application not found."}, status=status.HTTP_404_NOT_FOUND)

        tenant_user = getattr(request.user, "tenant_profile", None)
        is_admin    = tenant_user and tenant_user.role == "business_admin"

        if not is_admin:
            # Non-admins: only Pending loans can be deleted
            if loan.loan_status not in ("Pending", "pending"):
                return Response(
                    {
                        "success":  False,
                        "readable": f"Cannot delete a loan with status '{loan.loan_status}'. Only Pending applications can be deleted.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            # Admins: cannot delete Closed loans (already fully repaid / archived)
            if loan.loan_status == "Closed":
                return Response(
                    {
                        "success":  False,
                        "readable": "Closed loans cannot be deleted. They are part of the financial record.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        ref = loan.application_ref
        try:
            with db_transaction.atomic():
                # Remove PROTECT-blocked rollover audit rows first
                LoanRollover.objects.filter(original_loan=loan).delete()
                LoanRollover.objects.filter(new_loan=loan).delete()
                loan.delete()
        except Exception as exc:
            logger.exception("❌ Failed to delete loan %s: %s", ref, exc)
            return Response(
                {"success": False, "readable": f"Could not delete loan {ref}. It may have linked financial records."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        logger.info(f"🗑️ Loan {ref} deleted by {request.user.email} (admin override: {is_admin})")
        return Response(
            {"success": True, "message": f"Loan application {ref} deleted."},
            status=status.HTTP_200_OK,
        )


def _flatten_errors(errors, prefix=""):
    messages = []
    for field, error in errors.items():
        if field == "__all__":
            for item in (error if isinstance(error, list) else [error]):
                messages.append(str(item))
            continue
        label      = field.replace("_", " ").capitalize()
        full_label = f"{prefix}{label}" if prefix else label
        if isinstance(error, dict):
            messages.extend(_flatten_errors(error, prefix=f"{full_label} - "))
        elif isinstance(error, list):
            for i, item in enumerate(error):
                if isinstance(item, dict):
                    messages.extend(_flatten_errors(item, prefix=f"{full_label} #{i+1} - "))
                elif item:
                    messages.append(f"{full_label}: {item}")
        elif error:
            messages.append(f"{full_label}: {error}")
    return " | ".join(messages)