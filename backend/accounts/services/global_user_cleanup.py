import logging
from django.db.utils import DEFAULT_DB_ALIAS

logger = logging.getLogger(__name__)


def _clear_public_dependents(user_ids):
    """
    Null/delete every public-schema row that FKs to GlobalUser.

    Every FK to `users` is created NO ACTION at the actual Postgres
    level (confirmed via pg_constraint.confdeltype) — Django only
    enforces SET_NULL/CASCADE via the ORM delete collector, which a raw
    delete deliberately bypasses (see _raw_delete_global_users). Skipping
    this step leaves a plain DELETE that violates these constraints the
    moment any of them has a matching row.
    """
    if not user_ids:
        return

    from accounts.models import GlobalUser
    from django.contrib.admin.models import LogEntry
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
    from blog.models import Post
    from clients.models import Client
    from publicaudit.models.audit_log import PublicAuditLog
    from leads.models import LeadEvent

    GlobalUser.groups.through.objects.filter(globaluser_id__in=user_ids).delete()
    GlobalUser.user_permissions.through.objects.filter(globaluser_id__in=user_ids).delete()

    # BlacklistedToken FKs to OutstandingToken (also NO ACTION) — clear first.
    BlacklistedToken.objects.filter(token__user_id__in=user_ids).delete()
    OutstandingToken.objects.filter(user_id__in=user_ids).delete()

    LogEntry.objects.filter(user_id__in=user_ids).delete()

    Post.objects.filter(author_id__in=user_ids).update(author=None)
    Client.objects.filter(suspended_by_id__in=user_ids).update(suspended_by=None)
    PublicAuditLog.objects.filter(user_id__in=user_ids).update(user=None)
    LeadEvent.objects.filter(author_id__in=user_ids).update(author=None)


def _raw_delete_global_users(queryset) -> int:
    """
    Raw-deletes a GlobalUser queryset after clearing public dependents.

    Raw rather than QuerySet.delete(): the ORM collector also walks
    TenantUser.user (CASCADE) — but tenant_users only exists inside
    per-tenant schemas, never in public, so a normal delete() raises
    ProgrammingError from the public-schema connection this always runs
    from (same hazard documented on ManageTenant.raw_delete_client for
    Client). Safe to skip that check: every GlobalUser row is
    tenant-exclusive by construction (TenantUserManager._create_auth_user)
    and its tenant schema — along with its own tenant_users rows — is
    handled separately by the caller.
    """
    from accounts.models import GlobalUser

    user_ids = list(queryset.values_list("pk", flat=True))
    if not user_ids:
        return 0

    _clear_public_dependents(user_ids)
    GlobalUser.objects.filter(pk__in=user_ids)._raw_delete(queryset.db or DEFAULT_DB_ALIAS)
    return len(user_ids)


def hard_delete_global_users(queryset) -> int:
    """Public entry point for ad-hoc raw deletes (admin panel, purge command)."""
    return _raw_delete_global_users(queryset)


def delete_global_users_for_schema(schema_name: str) -> int:
    """
    Deletes every GlobalUser exclusively owned by a tenant schema. Call
    this AFTER dropping the Postgres schema — the schema's tenant_users
    rows FK to public.users, so while the schema exists the delete fails
    with IntegrityError (and DROP SCHEMA CASCADE never reaches back into
    public.users, so the users must still be removed here). Pass the
    schema name captured before any rename (e.g. drop_tenant_schema
    renames it to __deleted_<schema> after the drop).
    """
    from accounts.models import GlobalUser

    # filter(tenant_schema=None/"") would match every user with no schema —
    # platform super admins and legacy tenant admins included — and
    # "public" would match platform accounts. Only a real tenant schema
    # owns users; anything else deletes nothing.
    from clients.services.schema_guard import assert_droppable, ProtectedSchemaError
    try:
        assert_droppable(schema_name)
    except ProtectedSchemaError:
        return 0

    count = _raw_delete_global_users(GlobalUser.objects.filter(tenant_schema=schema_name))
    if count:
        logger.info(f"[GlobalUserCleanup] Deleted {count} GlobalUser row(s) for schema '{schema_name}'")
    return count
