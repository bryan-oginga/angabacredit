"""
Running and recording CRB checks.

run_check()     ask a bureau for a client's report through the lender's own
                connection. Needs the client's consent (Data Protection Act
                2019, and every bureau's subscriber terms). A successful report
                from the same bureau in the last REUSE_DAYS is returned instead
                of paying for a new one, unless staff force a fresh check.
record_manual() save a result staff read on the bureau's own portal, so the
                loan file and the approver see it the same way.

Either way the check is written to the loan's audit trail (when it is for a
loan), and a stated listing updates the client's CRB status.
"""
import logging
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from crb.models import CRBConnection, CreditCheck
from crb.providers.base import CreditReport, ProviderError, Subject

logger = logging.getLogger("crb")

REUSE_DAYS = 30


def _staff_name(user):
    if not user:
        return "System"
    return f"{user.first_name} {user.last_name}".strip() or getattr(user, "phone_number", "") or "Staff"


def pick_connection(provider: str = "") -> CRBConnection:
    from crb.providers.registry import known_keys
    qs = CRBConnection.objects.filter(is_active=True, provider__in=known_keys())
    if provider:
        conn = qs.filter(provider=provider).first()
        if conn is None:
            raise ValidationError("That credit bureau isn't connected. An admin can add it under Integrations → Credit bureaus.")
        return conn
    conn = qs.order_by("-is_default", "provider").first()
    if conn is None:
        raise ValidationError("No credit bureau is connected yet. An admin can add one under Integrations → Credit bureaus.")
    return conn


def _subject(member, identity_number="", identity_type="national_id", loan=None) -> Subject:
    number = "".join((identity_number or member.id_number or "").split())
    if not number:
        raise ValidationError("This client has no ID number. Add it to their profile before a CRB check.")
    tu = member.tenant_user
    return Subject(
        identity_number=number, identity_type=identity_type or "national_id",
        full_name=f"{tu.first_name} {tu.last_name}".strip(), phone=tu.phone_number or "",
        loan_amount=getattr(loan, "principal_amount", None),
    )


def recent_check(member, provider: str):
    since = timezone.now() - timedelta(days=REUSE_DAYS)
    return (CreditCheck.objects
            .filter(member=member, provider=provider, created_at__gte=since,
                    status__in=[CreditCheck.Status.SUCCESS, CreditCheck.Status.NOT_FOUND])
            .order_by("-created_at").first())


def _apply_report(check: CreditCheck, report: CreditReport, bureau: str):
    check.status = CreditCheck.Status.SUCCESS if report.found else CreditCheck.Status.NOT_FOUND
    check.score = report.score
    check.grade = (report.grade or "")[:20]
    check.listing = report.listing or ""
    check.open_accounts = report.open_accounts
    check.non_performing_accounts = report.non_performing_accounts
    check.total_outstanding = report.total_outstanding
    check.total_arrears = report.total_arrears
    check.bureau_reference = (report.reference or "")[:100]
    check.summary = report.summary(bureau)
    check.raw_response = report.raw or {}


def _after_result(check: CreditCheck, by):
    """Loan audit trail + the client's CRB status, inside the caller's transaction."""
    if check.listing in (CreditCheck.Listing.POSITIVE, CreditCheck.Listing.NEGATIVE):
        status = "Negative" if check.listing == CreditCheck.Listing.NEGATIVE else "Positive"
        if check.member.CRB_status != status:
            check.member.CRB_status = status
            check.member.save(update_fields=["CRB_status"])
    if check.loan_id:
        from loans.models.loan_audit_log import LoanAuditLog
        LoanAuditLog.record(
            loan=check.loan, event_type=LoanAuditLog.EventType.CRB_CHECK,
            description=check.summary or f"{check.provider_name} check: {check.get_status_display()}",
            performed_by=_staff_name(by),
            metadata={"credit_check_id": check.pk, "provider": check.provider, "source": check.source,
                      "score": check.score, "listing": check.listing, "status": check.status},
        )


def run_check(*, member, by=None, consent=False, provider="", loan=None, identity_number="",
              identity_type="national_id", force=False):
    """Returns (CreditCheck, reused). A bureau failure is saved as a FAILED check, not raised."""
    if not consent:
        raise ValidationError("Confirm the client has consented to a credit bureau check.")
    if loan is not None and loan.applicant_id != member.pk:
        raise ValidationError("That loan belongs to another client.")
    conn = pick_connection(provider)
    cls = conn.provider_class
    if cls is None or not cls.available:
        raise ValidationError(f"{conn.display_name} isn't available.")
    subject = _subject(member, identity_number, identity_type, loan)

    if not force:
        prior = recent_check(member, conn.provider)
        if prior is not None:
            if loan is not None and prior.loan_id is None:
                with transaction.atomic():
                    prior.loan = loan
                    prior.save(update_fields=["loan"])
                    _after_result(prior, by)
            return prior, True

    check = CreditCheck.objects.create(
        member=member, loan=loan, connection=conn, provider=conn.provider, source=CreditCheck.Source.API,
        identity_type=subject.identity_type, identity_number=subject.identity_number,
        consent_confirmed=True, requested_by=by,
    )
    try:
        report = conn.client().fetch_report(subject)
    except ProviderError as e:
        check.status = CreditCheck.Status.FAILED
        check.error = str(e)
        check.summary = f"{cls.short_name} check failed: {e}"
        check.save(update_fields=["status", "error", "summary"])
        logger.warning("[CRB] %s check %s failed: %s", conn.provider, check.pk, e)
        return check, False
    except Exception:  # an answer we didn't expect must not 500 the approval screen
        logger.exception("[CRB] %s check %s crashed", conn.provider, check.pk)
        check.status = CreditCheck.Status.FAILED
        check.error = "Unexpected answer from the bureau."
        check.summary = f"{cls.short_name} check failed: unexpected answer from the bureau."
        check.save(update_fields=["status", "error", "summary"])
        return check, False

    with transaction.atomic():
        _apply_report(check, report, cls.short_name)
        check.save()
        _after_result(check, by)
    return check, False


def record_manual(*, member, by=None, provider, consent=False, loan=None, score=None, grade="", listing="",
                  open_accounts=None, non_performing_accounts=None, total_arrears=None, bureau_reference="",
                  note="", identity_number="", identity_type="national_id"):
    from crb.providers.registry import get_provider_class

    if not consent:
        raise ValidationError("Confirm the client has consented to a credit bureau check.")
    cls = get_provider_class(provider)
    if cls is None:
        raise ValidationError("Choose the bureau the report came from.")
    if loan is not None and loan.applicant_id != member.pk:
        raise ValidationError("That loan belongs to another client.")
    if listing not in ("", "positive", "negative"):
        raise ValidationError("Listing must be positive, negative or left blank.")
    subject = _subject(member, identity_number, identity_type, loan)
    report = CreditReport(
        score=score, grade=grade or "", listing=listing or "", open_accounts=open_accounts,
        non_performing_accounts=non_performing_accounts,
        total_arrears=Decimal(str(total_arrears)) if total_arrears not in (None, "") else None,
        reference=bureau_reference or "",
    ).finalise()
    with transaction.atomic():
        check = CreditCheck(
            member=member, loan=loan, connection=CRBConnection.objects.filter(provider=provider).first(),
            provider=provider, source=CreditCheck.Source.MANUAL,
            identity_type=subject.identity_type, identity_number=subject.identity_number,
            consent_confirmed=True, requested_by=by, note=note or "",
        )
        _apply_report(check, report, cls.short_name)
        check.summary = check.summary.rstrip(".") + " (recorded from the bureau's portal)."
        check.save()
        _after_result(check, by)
    return check
