"""
Report emails for the owner: daily (yesterday), weekly (last Mon–Sun) and
monthly (last calendar month).

    build(start, end=None)   → figures for tenant-local days start..end (inclusive)
    workbook(summary)        → .xlsx bytes (collections, disbursements, overdue loans)
    send(period, …, to=None) → emails it to DailySummarySettings recipients (or `to`)
    send_due(now)            → hourly: whichever reports are due go out once

Organisation-wide (no branch or officer scoping): it goes to the owner.
"""
import io
import logging
from datetime import datetime, time, timedelta
from decimal import Decimal
from html import escape
from zoneinfo import ZoneInfo

from django.db.models import Count, Sum

logger = logging.getLogger("reports.daily_summary")

ZERO = Decimal("0.00")


def _bounds(day):
    """Aware [start, end) datetimes of a tenant-local calendar day."""
    from settings.utils import get_tenant_timezone_name
    tz = ZoneInfo(get_tenant_timezone_name())
    start = datetime.combine(day, time.min, tzinfo=tz)
    return start, start + timedelta(days=1)


def _d(v):
    return Decimal(str(v or 0)).quantize(Decimal("0.01"))


PERIODS = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly"}


def period_range(period, today):
    """(start, end) inclusive of the period that ended before `today`."""
    if period == "weekly":
        end = today - timedelta(days=today.weekday() + 1)        # last Sunday
        return end - timedelta(days=6), end
    if period == "monthly":
        end = today.replace(day=1) - timedelta(days=1)            # last day of last month
        return end.replace(day=1), end
    day = today - timedelta(days=1)
    return day, day


def build(day, end_day=None):
    from finance.models.general_ledger import GeneralLedger
    from loans.models.loan_application import BALANCE_REMAINING_EXPR, LoanApplication
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    from members.models import Member

    S = LoanApplication.LoanStatus
    open_statuses = [S.ACTIVE, S.DISBURSED]
    end_day = end_day or day
    start, _ = _bounds(day)
    _, end = _bounds(end_day)
    today = end_day + timedelta(days=1)

    repayment_types = [GeneralLedger.TransactionType.REPAYMENT, GeneralLedger.TransactionType.MANUAL_REPAYMENT]
    collections = (GeneralLedger.objects
                   .filter(transaction_type__in=repayment_types, entry_type=GeneralLedger.EntryType.CREDIT,
                           transaction_date__gte=start, transaction_date__lt=end)
                   .select_related("loan_application", "member__tenant_user")
                   .order_by("transaction_date"))
    collected = collections.aggregate(t=Sum("amount"), n=Count("id"))

    disbursed = (LoanApplication.objects
                 .filter(disbursement_date__gte=start, disbursement_date__lt=end,
                         loan_status__in=[S.ACTIVE, S.DISBURSED, S.CLOSED, S.WRITTEN_OFF])
                 .select_related("applicant__tenant_user", "loan_product")
                 .order_by("disbursement_date"))
    disb = disbursed.aggregate(t=Sum("principal_amount"), n=Count("id"))

    new_clients = Member.objects.filter(created_at__gte=start, created_at__lt=end).count()

    open_loans = LoanApplication.objects.filter(loan_status__in=open_statuses)
    portfolio = open_loans.aggregate(t=Sum("outstanding_balance"), n=Count("id"))

    # Arrears: unpaid installments of open loans that fell due before today.
    late_rows = (LoanRepaymentSchedule.objects
                 .filter(loan__loan_status__in=open_statuses, is_paid=False, due_date__lt=today)
                 .annotate(left=BALANCE_REMAINING_EXPR))
    arrears = late_rows.aggregate(t=Sum("left"))["t"]
    overdue_ids = set(late_rows.values_list("loan_id", flat=True))
    overdue_loans = list(open_loans.filter(pk__in=overdue_ids)
                         .select_related("applicant__tenant_user", "loan_product")
                         .order_by("-outstanding_balance"))
    par_balance = sum((_d(l.outstanding_balance) for l in overdue_loans), ZERO)

    due_today = (LoanRepaymentSchedule.objects
                 .filter(loan__loan_status__in=open_statuses, is_paid=False, due_date=today)
                 .annotate(left=BALANCE_REMAINING_EXPR).aggregate(t=Sum("left"), n=Count("loan", distinct=True)))

    matured_today = LoanApplication.objects.filter(maturity_actioned_on__gte=day, maturity_actioned_on__lte=end_day).count()
    needs_review = open_loans.filter(needs_review=True).count()
    portfolio_total = _d(portfolio["t"])

    return {
        "day": day, "end_day": end_day,
        "collected": _d(collected["t"]), "payments": collected["n"] or 0,
        "disbursed": _d(disb["t"]), "loans_disbursed": disb["n"] or 0,
        "new_clients": new_clients,
        "portfolio": portfolio_total, "open_loans": portfolio["n"] or 0,
        "arrears": _d(arrears), "overdue_loans": len(overdue_loans), "par_balance": par_balance,
        "par_pct": (par_balance / portfolio_total * 100).quantize(Decimal("0.1")) if portfolio_total else ZERO,
        "due_today": _d(due_today["t"]), "due_today_loans": due_today["n"] or 0,
        "matured_actions": matured_today, "needs_review": needs_review,
        "_collections": list(collections), "_disbursed": list(disbursed), "_overdue": overdue_loans,
    }


def _org():
    from settings.models.localization_settings import LocalizationSettings
    from settings.models.organization_profile import OrganizationProfile
    profile = OrganizationProfile.objects.filter(id=1).first()
    loc = LocalizationSettings.objects.filter(id=1).first()
    return (profile.organization_name if profile else "Your organisation"), (getattr(loc, "currency_code", "") or "KES")


def workbook(summary) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    name, cur = _org()
    wb = Workbook()
    head_fill, head_font = PatternFill("solid", fgColor="0B5D3B"), Font(bold=True, color="FFFFFF")

    def sheet(ws, title, headers, rows, money_cols=()):
        ws.title = title
        ws.append(headers)
        for c in ws[1]:
            c.fill, c.font = head_fill, head_font
        for r in rows:
            ws.append(r)
        for col in money_cols:
            for cell in ws.iter_cols(min_col=col, max_col=col, min_row=2):
                for c in cell:
                    c.number_format = "#,##0.00"
        for i, h in enumerate(headers, start=1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(14, len(h) + 4)

    ws = wb.active
    day = summary["day"]
    sheet(ws, "Summary", ["Item", "Value"], [
        ["Organisation", name], ["Period", _span(summary)],
        [f"Collected ({cur})", float(summary["collected"])], ["Payments", summary["payments"]],
        [f"Disbursed ({cur})", float(summary["disbursed"])], ["Loans disbursed", summary["loans_disbursed"]],
        ["New clients", summary["new_clients"]],
        [f"Outstanding portfolio ({cur})", float(summary["portfolio"])], ["Open loans", summary["open_loans"]],
        [f"Arrears ({cur})", float(summary["arrears"])], ["Loans in arrears", summary["overdue_loans"]],
        ["PAR %", float(summary["par_pct"])],
        [f"Due today ({cur})", float(summary["due_today"])],
    ])
    sheet(wb.create_sheet(), "Collections", ["Time", "Client", "Loan", f"Amount ({cur})", "Reference", "Channel"], [
        [e.transaction_date.astimezone(_bounds(day)[0].tzinfo).strftime("%d %b %H:%M"),
         e.member.full_name if e.member_id else "", e.loan_application.application_ref if e.loan_application_id else "",
         float(e.amount), e.mpesa_receipt or e.reference or "", e.get_transaction_type_display()]
        for e in summary["_collections"]], money_cols=(4,))
    sheet(wb.create_sheet(), "Disbursements", ["Loan", "Client", "Product", f"Principal ({cur})"], [
        [l.application_ref, l.applicant.full_name, l.loan_product.name if l.loan_product_id else "",
         float(l.principal_amount)] for l in summary["_disbursed"]], money_cols=(4,))
    sheet(wb.create_sheet(), "In arrears", ["Loan", "Client", "Phone", "Product", f"Outstanding ({cur})"], [
        [l.application_ref, l.applicant.full_name, l.applicant.phone_number or "",
         l.loan_product.name if l.loan_product_id else "", float(l.outstanding_balance or 0)]
        for l in summary["_overdue"]], money_cols=(5,))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _span(summary):
    a, b = summary["day"], summary.get("end_day") or summary["day"]
    return f"{a:%a %d %b %Y}" if a == b else f"{a:%d %b} – {b:%d %b %Y}"


def html(summary, title="Daily report") -> str:
    name, cur = _org()
    m = lambda v: f"{cur} {v:,.2f}"
    rows = [
        ("Collected", f"{m(summary['collected'])} <span style='color:#6b7280'>({summary['payments']} payments)</span>"),
        ("Disbursed", f"{m(summary['disbursed'])} <span style='color:#6b7280'>({summary['loans_disbursed']} loans)</span>"),
        ("New clients", str(summary["new_clients"])),
        ("Outstanding portfolio", f"{m(summary['portfolio'])} <span style='color:#6b7280'>({summary['open_loans']} open loans)</span>"),
        ("In arrears", f"{m(summary['arrears'])} <span style='color:#6b7280'>({summary['overdue_loans']} loans, PAR {summary['par_pct']}%)</span>"),
        ("Due today", f"{m(summary['due_today'])} <span style='color:#6b7280'>({summary['due_today_loans']} loans)</span>"),
    ]
    if summary["needs_review"]:
        rows.append(("Flagged for review", str(summary["needs_review"])))
    body = "".join(
        f"<tr><td style='padding:8px 12px;border-bottom:1px solid #e5e7eb;color:#374151'>{escape(k)}</td>"
        f"<td style='padding:8px 12px;border-bottom:1px solid #e5e7eb;font-weight:600;text-align:right'>{v}</td></tr>"
        for k, v in rows)
    return (
        "<div style='font-family:Arial,sans-serif;max-width:560px;margin:0 auto'>"
        f"<h2 style='color:#0b5d3b;margin-bottom:4px'>{escape(name)}: {escape(title.lower())}</h2>"
        f"<p style='color:#6b7280;margin-top:0'>{_span(summary)}</p>"
        f"<table style='width:100%;border-collapse:collapse;font-size:14px'>{body}</table>"
        "<p style='color:#6b7280;font-size:12px;margin-top:16px'>The attached Excel file lists the period's collections "
        "and disbursements, and every loan in arrears. Sent by LendPoint; change it under Settings → "
        "Automations → Manage Schedules → Reports.</p></div>"
    )


def send(period="daily", today=None, to=None):
    """Email the report for the period that ended before `today`. Returns the addresses it went to."""
    from notifications.services.email_service import EmailService
    from settings.models.daily_summary_settings import DailySummarySettings
    from settings.utils import tenant_localdate

    today = today or tenant_localdate()
    recipients = to or DailySummarySettings.get().recipient_list
    if not recipients:
        return []
    first, last = period_range(period, today)
    summary = build(first, last)
    name, _ = _org()
    title = f"{PERIODS[period]} report"
    subject = f"{name} {title.lower()}: {_span(summary)}"
    attachment = (f"{period}-report-{first:%Y-%m-%d}.xlsx", workbook(summary),
                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    body, sent = html(summary, title), []
    service = EmailService()
    for email in recipients:
        try:
            service.send_raw(subject, body, email, attachments=[attachment])
            sent.append(email)
        except Exception:
            logger.exception("[Reports] couldn't send the %s report to %s", period, email)
    return sent


# period → (enabled field, last-sent field, is it the day to send?)
_SCHEDULE = {
    "daily":   ("enabled", "last_sent_on", lambda d: True),
    "weekly":  ("weekly_enabled", "last_weekly_sent_on", lambda d: d.weekday() == 0),
    "monthly": ("monthly_enabled", "last_monthly_sent_on", lambda d: d.day == 1),
}


def send_due(now=None):
    """Hourly: each report that's on, due today and past the send hour goes out once. Returns {period: sent}."""
    from django.utils import timezone
    from settings.models.daily_summary_settings import DailySummarySettings
    from settings.utils import get_tenant_timezone_name

    cfg = DailySummarySettings.objects.filter(pk=1).first()
    if cfg is None or not cfg.recipient_list:
        return None
    local = (now or timezone.now()).astimezone(ZoneInfo(get_tenant_timezone_name()))
    today = local.date()
    if local.hour < cfg.send_hour:
        return None
    out = {}
    for period, (on_field, sent_field, is_day) in _SCHEDULE.items():
        if not getattr(cfg, on_field) or not is_day(today) or getattr(cfg, sent_field) == today:
            continue
        # Claim it first so two overlapping runs can't both send.
        if DailySummarySettings.objects.filter(pk=1).exclude(**{sent_field: today}).update(**{sent_field: today}):
            out[period] = send(period, today)
    return out or None
