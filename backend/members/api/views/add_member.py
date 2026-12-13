import json
import logging

import cloudinary.exceptions
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from django.db import transaction
from tenant_accounts.permissions.members import CanAddMember
from members.api.serializers.add_member_serializer import AddMemberSerializer

logger = logging.getLogger("members")

# Fields sent as JSON strings via FormData
JSON_FIELDS = ["access_channels", "employment", "next_of_kin", "guarantors"]

# Cloudinary error substrings → user-friendly messages
CLOUDINARY_ERRORS = {
    "password-protected": "One or more uploaded files are password-protected. Please remove the password and try again.",
    "invalid image":       "One or more uploaded files are not valid images.",
    "file too large":      "One or more uploaded files exceed the maximum allowed size.",
    "format":              "One or more uploaded files have an unsupported format.",
}


class AddMemberView(APIView):
    # Registering only needs members.add — it used to also demand change AND
    # delete, which locked loan officers (no delete) out of adding clients.
    permission_classes = [IsAuthenticated, HasTenantProfile, CanAddMember]
    throttle_scope = "staff_write"

    def post(self, request):
        logger.info("=" * 60)
        logger.info("📝 ADD MEMBER REQUEST")
        logger.info("=" * 60)
        logger.info(f"User:        {request.user.email}")
        logger.info(f"Tenant:      {request.tenant.schema_name}")
        logger.info(f"TenantUser:  {request.tenant_user.staff_id} (role={request.tenant_user.role})")
        logger.info(f"Content-Type:{request.content_type}")

        data = {}

        # ── Scalar POST fields ─────────────────────────────────────────────────
        # FormData from the web form (a QueryDict), or a plain JSON body from
        # the mobile app, which has no files to send.
        for key in request.data:
            if key in JSON_FIELDS:
                continue
            if hasattr(request.data, "getlist"):
                values = request.data.getlist(key)
                data[key] = values[0] if len(values) == 1 else values
            else:
                data[key] = request.data[key]

        # ── JSON string fields (FormData can only send flat strings) ───────────
        for field in JSON_FIELDS:
            raw = request.data.get(field)
            if raw is None:
                continue
            if isinstance(raw, str):
                try:
                    data[field] = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    return Response(
                        {
                            "success": False,
                            "errors":  {field: [f"Invalid format — could not parse '{field}'."]},
                            "readable": f"Invalid data in '{field}'. Please try again.",
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            else:
                data[field] = raw  # already parsed (application/json body)

        # ── File uploads ───────────────────────────────────────────────────────
        for key in request.FILES:
            data[key] = request.FILES[key]

        # Next-of-kin photos arrive beside the JSON, as next_of_kin_<position>_photo.
        if isinstance(data.get("next_of_kin"), list):
            for i, kin in enumerate(data["next_of_kin"]):
                if isinstance(kin, dict):
                    kin.pop("photo", None)
                    photo = data.pop(f"next_of_kin_{i}_photo", None)
                    if photo is not None:
                        kin["photo"] = photo

        logger.info(f"Parsed data keys: {list(data.keys())}")

        # ── Validate ───────────────────────────────────────────────────────────
        serializer = AddMemberSerializer(data=data, context={"request": request, "full_kin_names": True})

        if not serializer.is_valid():
            logger.error(f"❌ Validation failed: {serializer.errors}")
            return Response(
                {
                    "success":  False,
                    "message":  "Please fix the errors below and try again.",
                    "errors":   serializer.errors,
                    "readable": _flatten_errors(serializer.errors),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Save ───────────────────────────────────────────────────────────────
        try:
            member = serializer.save()
            logger.info(f"✅ Member created: {member.membership_number} — {member.full_name}")

            # New clients wait for the Activate button; tell approvers about a field agent's registration.
            if member.registration_source == "AGENT":
                from members.services.member_approval import notify_approvers
                transaction.on_commit(lambda: notify_approvers(member))

            try:
                from tenantaudit.utils import log_member_action
                log_member_action(
                    user=request.user, action="create", member=member, request=request,
                    metadata={
                        "member_id": member.id,
                        "membership_number": member.membership_number,
                        "full_name": member.full_name,
                        "performed_by_role": getattr(request.tenant_user, "role", "unknown"),
                    },
                )
            except Exception as audit_exc:
                logger.warning("Audit log failed for member creation %s: %s", member.id, audit_exc)

            return Response(
                {
                    "success": True,
                    "message": (
                        f"Client {member.full_name} registered — waiting for approval."
                        if member.registration_source == "AGENT" else
                        f"Client {member.full_name} registered successfully."
                    ),
                    "activated": False,
                    "data":    serializer.to_representation(member),
                },
                status=status.HTTP_201_CREATED,
            )

        except DRFValidationError as exc:
            # Raised deliberately by the serializer (e.g. a real phone/email
            # identity conflict from TenantUserManager) — a 400 with the
            # actual reason, not a generic 500.
            detail = exc.detail
            readable = (
                detail.get("detail")
                if isinstance(detail, dict) and "detail" in detail
                else _flatten_errors(detail) if isinstance(detail, dict) else str(detail)
            )
            logger.warning(f"⚠️ Member creation rejected: {readable}")
            return Response(
                {
                    "success":  False,
                    "message":  readable,
                    "errors":   detail,
                    "readable": readable,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        except cloudinary.exceptions.BadRequest as exc:
            msg = str(exc).lower()
            logger.warning(f"⚠️ Cloudinary rejected file upload: {exc}")
            friendly = next(
                (v for k, v in CLOUDINARY_ERRORS.items() if k in msg),
                f"File upload failed: {exc}",
            )
            return Response(
                {
                    "success":  False,
                    "message":  friendly,
                    "readable": friendly,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        except Exception as exc:
            logger.exception("❌ Unexpected error creating member")
            return Response(
                {
                    "success": False,
                    "message": "Something went wrong on our end. Please try again.",
                    "detail":  str(exc),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# ── Helpers ────────────────────────────────────────────────────────────────────

def _flatten_errors(errors, prefix=""):
    """
    Recursively flatten DRF error dicts into a single readable string.

    Examples
    --------
    {'phone_number': ['Already exists.']}
      → "Phone number: Already exists."

    {'next_of_kin': [{'phone_number': ['Invalid.']}]}
      → "Next of kin #1 - Phone number: Invalid."
    """
    messages = []

    for field, error in errors.items():
        label      = field.replace("_", " ").capitalize()
        full_label = f"{prefix}{label}" if prefix else label

        if isinstance(error, dict):
            messages.extend(_flatten_errors(error, prefix=f"{full_label} - "))

        elif isinstance(error, list):
            for i, item in enumerate(error):
                if isinstance(item, dict):
                    messages.extend(
                        _flatten_errors(item, prefix=f"{full_label} #{i + 1} - ")
                    )
                elif item:  # skip empty ErrorDetail entries
                    messages.append(f"{full_label}: {item}")

        elif error:
            messages.append(f"{full_label}: {error}")

    return " | ".join(messages)