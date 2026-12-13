import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404

from members.models.member import Member
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.members import CanEditMember
from tenant_accounts.permissions.staff import IsBusinessAdmin
from tenant_accounts.services.contact_change_service import ContactChangeService

logger = logging.getLogger("tenant_accounts.contact_change")


class RequestMemberContactChangeView(APIView):
    """
    POST /members/<member_id>/contact-change/request/
    Body: {"field": "phone_number" | "email", "value": "<new value>"}

    Sends an OTP to the NEW value — the change is not applied yet.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, CanEditMember]

    def post(self, request, member_id):
        member = get_object_or_404(Member, id=member_id)
        field = request.data.get("field")
        value = request.data.get("value", "")

        try:
            result = ContactChangeService.request_change(member.tenant_user, field, value)
        except ValidationError as e:
            return Response({"success": False, "error": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception("Failed to request contact change for member %s", member_id)
            return Response(
                {"success": False, "error": "Something went wrong. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if result.get("applied"):
            # First email on file — saved directly, no code step.
            return Response({
                "success": True,
                "applied": True,
                "message": "Email address added.",
                "masked_target": result["masked_target"],
            }, status=status.HTTP_200_OK)

        return Response({
            "success": True,
            "message": f"A verification code was sent to {result['masked_target']}.",
            "masked_target": result["masked_target"],
        }, status=status.HTTP_200_OK)


class ConfirmMemberContactChangeView(APIView):
    """
    POST /members/<member_id>/contact-change/confirm/
    Body: {"field": "phone_number" | "email", "code": "123456"}
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, CanEditMember]

    def post(self, request, member_id):
        member = get_object_or_404(Member, id=member_id)
        field = request.data.get("field")
        code = request.data.get("code", "")

        try:
            ContactChangeService.confirm_change(member.tenant_user, field, code)
        except ValidationError as e:
            return Response({"success": False, "error": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception("Failed to confirm contact change for member %s", member_id)
            return Response(
                {"success": False, "error": "Something went wrong. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response({"success": True, "message": "Updated and verified."}, status=status.HTTP_200_OK)


class AdminMemberContactChangeView(APIView):
    """
    POST /members/<member_id>/contact-change/admin/
    Body: {"field": "phone_number" | "email", "value": "<new value>", "reason": "<optional>"}

    Business admin only: applies the change straight away, no code — for a
    number typed wrong at registration or a client who lost the old line.
    Every use is written to the audit log (who, old → new, reason).
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def post(self, request, member_id):
        member = get_object_or_404(Member, id=member_id)
        field = request.data.get("field")
        value = request.data.get("value", "")
        reason = (request.data.get("reason") or "").strip()[:255]

        try:
            old_value = ContactChangeService.admin_change(member.tenant_user, field, value)
        except ValidationError as e:
            return Response({"success": False, "error": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception("Failed admin contact change for member %s", member_id)
            return Response(
                {"success": False, "error": "Something went wrong. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            from tenantaudit.utils import log_audit
            log_audit(
                "member", "update", user=request.user, request=request, content_object=member,
                metadata={"event": "contact_change_admin_override", "field": field,
                          "old_value": old_value, "new_value": getattr(member.tenant_user, field),
                          "reason": reason, "membership_number": member.membership_number},
            )
        except Exception:
            logger.exception("Audit log failed for admin contact change, member %s", member_id)

        label = "Phone number" if field == "phone_number" else "Email address"
        return Response({"success": True, "message": f"{label} updated."}, status=status.HTTP_200_OK)
