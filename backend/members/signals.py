import logging
from django.db import connection
from django.db.models.signals import post_save, post_delete, pre_save
from django.dispatch import receiver
from django_tenants.utils import get_public_schema_name, schema_context

from clients.models import Client
from indexing.models import PublicMemberIndex
from members.models import Member
from finance.models.member_wallet import MemberWalletAccount

logger = logging.getLogger(__name__)


# -------------------------------------------------
# PRE-SAVE: cache old phone for change detection
# -------------------------------------------------
@receiver(pre_save, sender=Member)
def store_old_phone(sender, instance, **kwargs):
    if connection.schema_name == get_public_schema_name():
        return

    if not instance.pk:
        instance._old_phone_number   = None
        instance._cached_phone_number = None
        return

    try:
        old = (
            Member.objects
            .select_related("tenant_user")
            .get(pk=instance.pk)
        )
        phone = old.tenant_user.phone_number if old.tenant_user else None
        instance._old_phone_number    = phone
        instance._cached_phone_number = phone  # survives into post_delete
    except Member.DoesNotExist:
        instance._old_phone_number    = None
        instance._cached_phone_number = None


# -------------------------------------------------
# POST-SAVE: sync PublicMemberIndex
# -------------------------------------------------
@receiver(post_save, sender=Member)
def add_or_update_member_index(sender, instance, created, **kwargs):
    tenant_schema = connection.schema_name

    if tenant_schema == get_public_schema_name():
        return

    tenant_user  = instance.tenant_user
    phone_number = getattr(tenant_user, "phone_number", None)

    if not phone_number:
        logger.warning("Member %s — missing tenant_user or phone, skipping index", instance.id)
        return

    old_phone = getattr(instance, "_old_phone_number", None)

    # Client lookup is in current (tenant) schema — Client is a shared model
    # so we need public schema for this one query
    with schema_context(get_public_schema_name()):
        client = Client.objects.filter(schema_name=tenant_schema).first()
        if not client:
            logger.warning("No Client found for schema %s — skipping index", tenant_schema)
            return

        # Phone changed — remove old index entry
        if old_phone and old_phone != phone_number:
            PublicMemberIndex.objects.filter(
                phone_number=old_phone,
                tenant_schema=tenant_schema,
            ).delete()

        # Upsert current entry
        PublicMemberIndex.objects.update_or_create(
            phone_number=phone_number,
            tenant_schema=tenant_schema,
            defaults={
                "client":    client,
                "is_active": True,
            },
        )


# -------------------------------------------------
# POST-DELETE: cleanup PublicMemberIndex
# -------------------------------------------------
@receiver(post_delete, sender=Member)
def remove_member_from_index(sender, instance, **kwargs):
    """
    Fallback cleanup.
    TenantUser.delete() already handles this in the normal deletion flow.
    This fires only if Member is deleted directly.
    """
    tenant_schema = connection.schema_name

    if tenant_schema == get_public_schema_name():
        return

    # tenant_user relation may already be gone via cascade — use cached phone
    phone_number = (
        getattr(getattr(instance, "tenant_user", None), "phone_number", None)
        or getattr(instance, "_cached_phone_number", None)
    )

    if not phone_number:
        logger.warning(
            "post_delete Member %s — no phone found, skipping index cleanup",
            instance.pk,
        )
        return

    with schema_context(get_public_schema_name()):
        PublicMemberIndex.objects.filter(
            phone_number=phone_number,
            tenant_schema=tenant_schema,
        ).delete()


# -------------------------------------------------
# POST-SAVE: auto-create MemberWalletAccount
# -------------------------------------------------
@receiver(post_save, sender=Member)
def create_member_wallet(sender, instance, created, **kwargs):
    if connection.schema_name == get_public_schema_name():
        return

    if not created:
        return

    MemberWalletAccount.objects.get_or_create(
        member=instance, account_type=None,
        defaults={"account_number": instance.membership_number},
    )


# -------------------------------------------------
# POST-SAVE: mobile app on by default
# -------------------------------------------------
@receiver(post_save, sender=Member)
def enable_mobile_channel(sender, instance, created, **kwargs):
    """Every new client can use the mobile app (once activated) unless staff
    switch it off. Covers staff add, bulk upload, Partner API, Loandisk
    migration and USSD sign-up alike."""
    if connection.schema_name == get_public_schema_name() or not created:
        return

    from members.models.member_access_channel import AccessChannel, MemberAccessChannel
    MemberAccessChannel.objects.get_or_create(
        member=instance, channel=AccessChannel.MOBILE, defaults={"is_enabled": True},
    )