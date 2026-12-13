import pytest
from rest_framework.test import APIClient
from django.urls import reverse

from tenant_accounts.models import TenantUser
from members.models import Member


pytestmark = pytest.mark.django_db


ADD_MEMBER_URL = "/api/v1/members/add/"


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def owner_user(tenant):
    """
    Tenant OWNER
    """
    return TenantUser.objects.create(
        first_name="Admin",
        last_name="User",
        phone_number="0700000001",
        email="admin@test.com",
        role="owner",
    )


@pytest.fixture
def loan_officer_user(tenant):
    return TenantUser.objects.create(
        first_name="Loan",
        last_name="Officer",
        phone_number="0700000002",
        email="loan@test.com",
        role="loan_officer",
    )


@pytest.fixture
def auditor_user(tenant):
    return TenantUser.objects.create(
        first_name="Audit",
        last_name="User",
        phone_number="0700000003",
        email="audit@test.com",
        role="auditor",
    )


@pytest.fixture
def member_payload():
    return {
        "first_name": "John",
        "last_name": "Doe",
        "phone_number": "0712345678",
        "email": "john@example.com",
        "city": "Nairobi",
        "loan_limit": "50000.00",
    }


def test_owner_can_add_member(api_client, owner_user, member_payload):
    api_client.force_authenticate(user=owner_user.global_user)

    response = api_client.post(
        ADD_MEMBER_URL,
        data=member_payload,
        format="json",
    )

    assert response.status_code == 201
    assert response.data["success"] is True

    assert Member.objects.filter(
        tenant_user__phone_number="0712345678"
    ).exists()


def test_auditor_cannot_add_member(api_client, auditor_user, member_payload):
    api_client.force_authenticate(user=auditor_user.global_user)

    response = api_client.post(
        ADD_MEMBER_URL,
        data=member_payload,
        format="json",
    )

    assert response.status_code == 403
