# ussd/utils/registration_utils.py
from members.utils.normalize_phone import normalize_phone, is_valid_phone
from members.models.member import Member
from indexing.models import PublicMemberIndex
from django_tenants.utils import schema_context


def check_member_exists(phone_number: str):
    try:
        return Member.objects.get(tenant_user__phone_number=phone_number)
    except Member.DoesNotExist:
        return None


def is_member_activated(phone_number: str) -> bool:
    return Member.objects.filter(
        tenant_user__phone_number=phone_number,
        is_activated=True,
    ).exists()


def get_tenant_by_phone(phone_number: str):
    """
    Fast public-index lookup: phone → tenant schema + client + member.
    Phone must already be normalized before calling this.
    """
    index = (
        PublicMemberIndex.objects
        .filter(phone_number=phone_number, is_active=True)
        .select_related("client")
        .first()
    )
    if not index:
        return None

    with schema_context(index.tenant_schema):
        member = (
            Member.objects
            .filter(tenant_user__phone_number=phone_number)
            .select_related("tenant_user")
            .first()
        )

    return {
        "schema": index.tenant_schema,
        "client": index.client,
        "member": member,
    }