"""
Who may sign up, and who approves new clients.

Every new client waits as pending until someone with members.activate
approves them (the Activate button, with its KYC and fee checks), however
they were registered: by staff, a field agent, bulk upload, the partner API,
the public sign-up link, the mobile app or USSD. allow_self_registration
decides whether the public sign-up channels are open at all.

Approvers get an in-app alert for each pending field-agent registration
(notify_approvers).
"""
import logging

logger = logging.getLogger("members.approval")


def _governance():
    from settings.models.governance_settings import GovernanceSettings
    return GovernanceSettings.objects.first()


def self_registration_enabled():
    gov = _governance()
    # No row yet = model defaults, where allow_self_registration is True.
    return gov.allow_self_registration if gov else True


def approvers_for(member):
    """Active staff who can approve `member`: business admins, plus anyone
    holding members.activate whose branch scope covers the client's branch."""
    from tenant_accounts.models.tenant_user import TenantUser
    from lendpoint.common.scoping import BRANCH_SCOPED_ROLES

    out = []
    for tu in TenantUser.objects.filter(is_active=True).exclude(role__in=("member", "investor")):
        if not tu.has_module_perm("members", "activate"):
            continue
        if tu.role in BRANCH_SCOPED_ROLES and tu.branch_id and member.branch_id                 and tu.branch_id != member.branch_id:
            continue
        out.append(tu)
    return out


def notify_approvers(member):
    """In-app + push alert that a field agent registered a client who is
    waiting for approval. Best-effort — never raises."""
    from notifications.models.in_app import InAppNotification
    from notifications.services.push_service import push_notification

    agent = member.registered_by
    agent_name = agent.full_name if agent else "A field agent"
    for tu in approvers_for(member):
        if agent is not None and tu.pk == agent.pk:
            continue
        try:
            push_notification(
                event_type=InAppNotification.EventType.MEMBER_REGISTERED,
                user_id=tu.user_id,
                title="New client waiting for approval",
                message=f"{agent_name} registered {member.full_name} — review and activate.",
                data={"member_id": member.pk},
                priority="normal",
            )
        except Exception:
            logger.exception("[Approval] could not notify user %s about member %s", tu.user_id, member.pk)
