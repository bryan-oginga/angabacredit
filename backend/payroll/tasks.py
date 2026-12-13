import logging

from celery import shared_task
from django.utils import timezone
from django_tenants.utils import schema_context

logger = logging.getLogger("payroll")


def payslip_email(p):
    from settings.models.organization_profile import OrganizationProfile
    org = getattr(OrganizationProfile.objects.first(), "organization_name", "") or "Your employer"
    first = (p.employee_name or "").split(" ")[0]
    subject = f"Your payslip for {p.run.period:%B %Y}"
    body = (
        f"<p>Hi {first},</p>"
        f"<p>Your payslip for <strong>{p.run.period:%B %Y}</strong> from {org} is attached.</p>"
        f"<p>Net pay: <strong>KSh {p.net_pay:,.2f}</strong></p>"
        "<p style='color:#6b7280;font-size:12px'>Keep it safe. If something on it looks wrong, "
        "speak to the person who runs payroll.</p>"
    )
    return subject, body


@shared_task(ignore_result=True)
def email_payslips(schema_name, run_id, only_unsent=True):
    """Email each payslip in a paid payroll to its employee as a PDF. Never sends the same one twice."""
    from notifications.services.email_service import EmailService
    from payroll.models import PayrollRun
    from payroll.services.documents import payslip_pdf

    with schema_context(schema_name):
        run = PayrollRun.objects.filter(pk=run_id, status=PayrollRun.Status.PAID).first()
        if run is None:
            return
        service = EmailService()
        slips = run.payslips.select_related("employee", "run")
        if only_unsent:
            slips = slips.filter(emailed_at__isnull=True)
        sent = 0
        for p in slips:
            to = p.employee.email or (p.employee.staff.email if p.employee.staff_id else "")
            if not to:
                p.email_error = "No email address"
                p.save(update_fields=["email_error"])
                continue
            try:
                subject, body = payslip_email(p)
                pdf = payslip_pdf(p)
                service.send_raw(subject, body, to, attachments=[
                    (f"payslip-{run.period:%Y-%m}-{p.employee_no}.pdf", pdf, "application/pdf"),
                ])
                p.emailed_at, p.email_error = timezone.now(), ""
                sent += 1
            except Exception as exc:
                logger.exception("[Payroll] payslip email failed for payslip %s", p.pk)
                p.email_error = str(exc)[:255]
            p.save(update_fields=["emailed_at", "email_error"])
        run.payslips_emailed_at = timezone.now()
        run.save(update_fields=["payslips_emailed_at"])
        logger.info("[Payroll] emailed %s payslips for run %s in %s", sent, run_id, schema_name)
