"""
First-term default alert.

When a client's first loan goes overdue or is written off within FIRST_TERM_DAYS of being
disbursed, tell the staff who brought the client in (Sales: referred_by_staff, else
registered_by) and the client's account manager, so they handle the recovery together.
After the first loan the onboarder is not involved, so later loans never alert them.

Sent once per loan per kind ("overdue", "written_off"); migrated loans and clients are skipped.
"""
import logging

from django.db import connection

from settings.utils import tenant_localdate

logger = logging.getLogger("loans.first_term_alert")

FIRST_TERM_DAYS = 90


def _is_first_term(loan):
    from loans.models import LoanApplication
    member = loan.applicant
    if loan.imported_from or member.legacy_position or not loan.disbursement_date:
        return False
    disbursed = loan.disbursement_date.date() if hasattr(loan.disbursement_date, "date") else loan.disbursement_date
    if (tenant_localdate() - disbursed).days > FIRST_TERM_DAYS:
        return False
    earlier = (LoanApplication.objects.filter(applicant=member, disbursement_date__lt=loan.disbursement_date)
               .exclude(pk=loan.pk))
    return not earlier.exists()


def recipients(member):
    people = [member.referred_by_staff or member.registered_by, member.account_manager]
    seen, out = set(), []
    for tu in people:
        if tu is None or not tu.is_active or tu.role == "member" or tu.pk in seen:
            continue
        seen.add(tu.pk)
        out.append(tu)
    return out


def alert(loan, kind):
    """kind: "overdue" | "written_off". Never raises: an alert must not break the caller."""
    try:
        from loans.models import LoanAuditLog
        if not _is_first_term(loan):
            return 0
        if LoanAuditLog.objects.filter(loan=loan, metadata__first_term_alert=kind).exists():
            return 0
        member = loan.applicant
        people = recipients(member)
        if not people:
            return 0

        what = "is overdue" if kind == "overdue" else "has been written off"
        title = "First-loan default"
        message = (f"{member.full_name}'s first loan {loan.application_ref} {what}. "
                   f"Please work with the account manager on recovery.")
        from notifications.services.push_service import push_notification
        for tu in people:
            push_notification(event_type="loan_overdue", user_id=tu.user_id, title=title, message=message,
                              data={"loan_id": loan.pk, "member_id": member.pk, "kind": "first_term_default"},
                              priority="high", schema_name=connection.schema_name)
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.FLAGGED_FOR_REVIEW,
            description=f"First-loan default alert ({what}) sent to " + ", ".join(t.full_name for t in people) + ".",
            performed_by="System", metadata={"first_term_alert": kind, "to": [t.pk for t in people]},
        )
        return len(people)
    except Exception:
        logger.exception("[FirstTermAlert] failed for loan %s", getattr(loan, "pk", None))
        return 0
