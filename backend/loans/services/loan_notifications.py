"""
Tell the people who can approve a loan that a new application is waiting:
in-app bell + live web update + phone push (push_notification does all three).

Who: active staff holding loans.approve (business admins always), limited to
the client's branch for branch-scoped roles — the same rule as approving new
clients (members.services.member_approval.approvers_for). The person who
entered the application isn't told about their own.
"""
import logging

from django.db import transaction

logger = logging.getLogger("loans.notifications")


def loan_approvers(loan):
    from lendpoint.common.scoping import BRANCH_SCOPED_ROLES
    from tenant_accounts.models.tenant_user import TenantUser

    branch_id = loan.applicant.branch_id
    out = []
    for tu in TenantUser.objects.filter(is_active=True).exclude(role__in=("member", "investor")):
        if not tu.user_id or not tu.has_module_perm("loans", "approve"):
            continue
        if tu.role in BRANCH_SCOPED_ROLES and tu.branch_id and branch_id and tu.branch_id != branch_id:
            continue
        out.append(tu)
    return out


def notify_new_application(loan, created_by=None, source=""):
    """Queue the alert for after the application is committed. Never raises."""

    def send():
        try:
            from notifications.models.in_app import InAppNotification
            from notifications.services.push_service import push_notification

            member = loan.applicant
            by = f" Entered by {created_by.full_name}." if created_by is not None and created_by.role != "member" else ""
            title = f"New loan application{f' ({source})' if source else ''}"
            message = (
                f"{member.full_name} applied for {loan.principal_amount:,.0f} "
                f"({loan.loan_product.name}). Ref {loan.application_ref}.{by}"
            )
            for tu in loan_approvers(loan):
                if created_by is not None and tu.pk == created_by.pk:
                    continue
                push_notification(
                    event_type=InAppNotification.EventType.LOAN_APPLIED,
                    user_id=tu.user_id, title=title, message=message,
                    data={"loan_id": loan.pk, "application_ref": loan.application_ref},
                    priority="high",
                )
        except Exception:
            logger.exception("[LoanNotify] could not notify approvers of %s", loan.pk)

    transaction.on_commit(send)
