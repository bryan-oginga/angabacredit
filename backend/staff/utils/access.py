from tenant_accounts.models.tenant_user import TenantUser


def last_active_admin_guard(tenant_user):
    """Error message if removing/suspending/demoting `tenant_user` (or switching
    off their sign-in) would leave the organization with no Business Admin who
    can sign in; otherwise None."""
    if tenant_user.role != "business_admin":
        return None
    others = TenantUser.objects.filter(role="business_admin", is_active=True, login_enabled=True).exclude(pk=tenant_user.pk)
    if not others.exclude(staff_profile__is_suspended=True).exists():
        return "This is the only active Business Admin — add another one first."
    return None


def apply_suspension(staff, suspended):
    """Make suspension real: an inactive auth user can't log in and its
    existing JWTs are rejected (simplejwt checks is_active), and an inactive
    TenantUser fails HasTenantProfile on every API call."""
    tenant_user = staff.tenant_user
    tenant_user.is_active = not suspended
    tenant_user.save(update_fields=["is_active"])
    if tenant_user.user_id:
        tenant_user.user.is_active = not suspended
        tenant_user.user.save(update_fields=["is_active"])


MANAGE_ADMINS_DENIED = ("Only an admin with the \"Manage other admins\" right can add admins or change, "
                        "suspend or remove another admin.")


def admin_manage_guard(actor, target=None, new_role=None):
    """
    Error message if `actor` may not do this to `target` (an existing
    TenantUser, or None when adding someone) given the role being saved;
    otherwise None.

    Touching another business admin in any way (details, phone, email,
    rights, password, suspension, removal), or making someone an admin,
    needs actor.can_manage_admins. An admin editing their own details
    doesn't. Their own rights and role are blocked by the callers.
    """
    touches_admin = (
        new_role == "business_admin"
        or (target is not None and target.role == "business_admin"
            and (actor is None or target.pk != actor.pk))
    )
    if touches_admin and (actor is None or not actor.can_manage_admins):
        return MANAGE_ADMINS_DENIED
    return None


def last_admin_manager_guard(target, after_role=None, after_restrictions=None, removing=False):
    """
    Error message if this change would leave no active admin who can manage
    admins, which would lock the organisation out of its own admin
    settings; otherwise None.
    """
    if not target.can_manage_admins:
        return None
    role = after_role or target.role
    restrictions = target.admin_restrictions if after_restrictions is None else after_restrictions
    still_manager = not removing and role == "business_admin" and "admins.manage" not in restrictions
    if still_manager:
        return None
    others = (TenantUser.objects.filter(role="business_admin", is_active=True, login_enabled=True).exclude(pk=target.pk)
              .exclude(staff_profile__is_suspended=True))
    if not any(o.can_manage_admins for o in others):
        return "This is the only admin who can manage admins. Give another admin that right first."
    return None
