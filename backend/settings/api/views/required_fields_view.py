"""
Client registration form settings.

    GET   /api/v1/settings/required-client-fields/   any staff (the registration form reads it)
    PATCH /api/v1/settings/required-client-fields/   admins, any of:
          {"fields": ["home_pin", ...], "hidden": ["business_name", ...], "employment_types": ["employed", ...],
           "account_types": ["Individual", ...]}
          fields = required, hidden = left off the form; every other detail is optional.
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, IsStaff
from members.services.required_fields import ALWAYS_SHOWN, CATALOG, EMPLOYMENT_TYPES, STEP_KEYS, form_settings
from settings.models.governance_settings import GovernanceSettings
from tenant_accounts.permissions.staff import IsBusinessAdmin


def _choices(data, key, allowed):
    """The sent list in `allowed`'s order; None if not sent; ValueError if it isn't a list from `allowed`."""
    if key not in data:
        return None
    sent = data.get(key)
    if not isinstance(sent, list) or any(not isinstance(v, str) or v not in allowed for v in sent):
        raise ValueError(key)
    return [v for v in allowed if v in sent]


def _account_types(data):
    """The sent labels, tidied, without repeats; None if not sent."""
    if "account_types" not in data:
        return None
    sent = data.get("account_types")
    if not isinstance(sent, list) or len(sent) > 30 or any(not isinstance(v, str) for v in sent):
        raise ValueError
    names = {}
    for v in sent:
        name = " ".join(v.split())
        if not name or len(name) > 60:
            raise ValueError
        names.setdefault(name.lower(), name)
    return list(names.values())


class RequiredClientFieldsView(APIView):

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated(), HasTenantProfile(), IsStaff()]
        return [IsAuthenticated(), HasTenantProfile(), IsBusinessAdmin()]

    def get(self, request):
        return Response(form_settings())

    def patch(self, request):
        try:
            required = _choices(request.data, "fields", [k for k in CATALOG if k not in STEP_KEYS])
            hidden = _choices(request.data, "hidden", [k for k in CATALOG if k not in ALWAYS_SHOWN])
            employment = _choices(request.data, "employment_types", EMPLOYMENT_TYPES)
        except ValueError as e:
            return Response({str(e): "Choose from the listed details."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            accounts = _account_types(request.data)
        except ValueError:
            return Response({"account_types": "Send up to 30 names of 60 characters or fewer."},
                            status=status.HTTP_400_BAD_REQUEST)
        if employment == []:
            return Response({"employment_types": "Keep at least one employment type."},
                            status=status.HTTP_400_BAD_REQUEST)

        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        if required is not None:
            gov.required_client_fields = required
        if hidden is not None:
            gov.hidden_client_fields = hidden
        # A required detail is never hidden.
        gov.hidden_client_fields = [k for k in gov.hidden_client_fields if k not in gov.required_client_fields]
        if employment is not None:
            gov.client_employment_types = employment
        if accounts is not None:
            gov.client_account_types = accounts
        gov.save(update_fields=["required_client_fields", "hidden_client_fields", "client_employment_types",
                                "client_account_types", "updated_at"])
        return Response(form_settings())
