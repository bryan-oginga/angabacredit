from django.contrib.auth import get_user_model
from django.db import connection
from rest_framework.views import APIView
from rest_framework.response import Response

from tenant_accounts.models.tenant_user import TenantUser
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin

User = get_user_model()


class CheckStaffAvailabilityView(APIView):
    """
    GET /api/v1/staff/check-availability/?email=...&phone_number=...

    Lets the Add Staff wizard validate uniqueness before the user
    reaches the final submit step. Only this organisation counts: the
    same person can have a separate login in another organisation, so
    this must match the create step (AddStaffSerializer).
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get(self, request):
        email = (request.query_params.get("email") or "").strip()
        phone_number = (request.query_params.get("phone_number") or "").strip()

        errors = {}
        users = User.objects.filter(tenant_schema=connection.schema_name)

        if email:
            email_taken = (
                users.filter(email__iexact=email).exists()
                or TenantUser.objects.filter(email__iexact=email).exists()
            )
            if email_taken:
                errors["email"] = "A user with this email already exists. Please use a different email."

        if phone_number:
            phone_taken = (
                users.filter(phone_number=phone_number).exists()
                or TenantUser.objects.filter(phone_number=phone_number).exists()
            )
            if phone_taken:
                errors["phone_number"] = "A user with this phone number already exists. Please use a different phone number."

        return Response({"available": not errors, "errors": errors})
