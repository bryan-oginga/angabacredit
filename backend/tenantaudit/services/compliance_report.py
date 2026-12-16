"""
System Audit & Compliance Report — a PDF an institution downloads itself and
hands to CBK, its auditors or its board.

Everything in it is read live from the institution's own workspace for the
chosen period: who has access and how they sign in, login activity, sensitive
loan actions by staff, changes to staff/permissions/settings, and the
portfolio classification. The "Platform controls" section only states
controls that are actually enforced in code/config (see each line's source).
"""
import io
from collections import Counter, defaultdict
from datetime import datetime, time
from decimal import Decimal
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from settings.utils import tenant_localdate

from lendpoint.pdf import brand
from lendpoint.pdf.reportlab_kit import data_table_style, footer_canvas, letterhead, styles as pdf_styles

# Loan audit events that move money or change a borrower's position.
SENSITIVE_EVENTS = [
    ("approved", "Approvals"), ("rejected", "Rejections"), ("disbursed", "Disbursements"),
    ("repayment", "Repayments recorded"), ("stk_push_sent", "M-Pesa prompts sent"),
    ("rolled_over", "Rollovers"), ("penalty_waived", "Penalty waivers"), ("fee_charged", "Manual charges"),
    ("early_repayment_discount", "Early-repayment discounts"), ("status_changed", "Status changes"),
]
CHANGE_AREAS = ("staff", "settings", "integration", "branch", "product")
MAX_CHANGE_ROWS = 300


def _aware(d, end=False):
    return timezone.make_aware(datetime.combine(d, time.max if end else time.min))


def _fmt_dt(dt):
    return timezone.localtime(dt).strftime("%d %b %Y %H:%M") if dt else "Never"


class Raw(str):
    """A table cell that carries intentional ReportLab markup (everything else is escaped)."""


def _money(v):
    return f"{Decimal(v or 0):,.2f}"


class _Doc:
    lh = None  # the issuer's letterhead: table heads follow its brand colours

    def __init__(self):
        st = pdf_styles()
        self.h2 = st["h2"].clone("cr_h2", fontSize=11, leading=14, spaceBefore=16, spaceAfter=6)
        self.body = st["body"]
        self.small = st["small"]
        self.cell = st["cell"]
        self.cell_head = st["head"]
        self.items = []

    def p(self, text, style=None):
        self.items.append(Paragraph(text, style or self.body))

    def space(self, h=0.3):
        self.items.append(Spacer(1, h * cm))

    def table(self, headers, rows, widths, empty="Nothing recorded in this period."):
        if not rows:
            self.p(f"<i>{empty}</i>", self.small)
            return
        data = [[Paragraph(str(h), self.cell_head) for h in headers]]
        data += [[Paragraph(v if isinstance(v, Raw) else escape("" if v is None else str(v)), self.cell)
                  for v in r] for r in rows]
        t = Table(data, colWidths=[w * cm for w in widths], repeatRows=1, hAlign="LEFT")
        style = data_table_style(len(data), grid=True, padding=3.5, lh=self.lh)
        style.add("VALIGN", (0, 0), (-1, -1), "TOP")
        t.setStyle(style)
        self.items.append(t)


def build_compliance_report(request, start, end) -> bytes:
    from loans.api.views.loan_reports import _org_name
    from loans.api.views.portfolio_reports import cbk_classification_report
    from loans.models.loan_application import LoanApplication
    from loans.models.loan_audit_log import LoanAuditLog
    from tenant_accounts.models import TenantUser
    from tenantaudit.models.activity_log import ActivityLog
    from tenantaudit.models.audit_log import TenantAuditLog

    from settings.models.organization_profile import OrganizationProfile
    profile = OrganizationProfile.objects.first()
    org = (profile and (profile.organization_name or profile.trading_name)) or _org_name()
    since, until = _aware(start), _aware(end, end=True)
    who = request.user.tenant_profile
    generated_by = f"{who.first_name} {who.last_name}".strip() or request.user.email
    doc = _Doc()

    # ── Cover ────────────────────────────────────────────────────────────────
    lh = brand.tenant_letterhead(org)
    doc.lh = lh
    doc.items += letterhead(lh, "System Audit & Compliance Report", [
        f"Period: <b>{start:%d %b %Y} to {end:%d %b %Y}</b>",
        f"Generated {timezone.localtime():%d %b %Y %H:%M} by {escape(generated_by)}",
        f"Loan management system: {brand.PLATFORM_NAME} ({brand.platform_site()})",
    ], A4[0] - 3 * cm)
    doc.p("This report is generated directly from the institution's live system records. It covers access "
          "controls, user access, login activity, sensitive loan actions by staff and configuration changes "
          "for the period above.", doc.small)

    # ── 1. Platform controls ─────────────────────────────────────────────────
    staff = list(
        TenantUser.objects.exclude(role="member").select_related("user", "branch").order_by("-is_active", "role", "first_name")
    )
    active_staff = [s for s in staff if s.is_active]
    otp_on = sum(1 for s in active_staff if s.otp_login_enabled)
    doc.p("1. Platform security controls", doc.h2)
    doc.table(
        ["Control", "How it is enforced"],
        [
            ["Data segregation", "The institution's data is held in its own separate database schema; no other "
                                 "institution's users can query it. Every login token is bound to this institution."],
            ["Encryption in transit", "All traffic is served over HTTPS only, with HTTP Strict Transport Security."],
            ["Passwords", "Stored only as salted one-way hashes; minimum strength rules apply."],
            ["Two-step login", f"Email/SMS verification code on web login. Enabled for {otp_on} of "
                               f"{len(active_staff)} active staff accounts (see section 2)."],
            ["Session expiry", "Access tokens expire after 1 hour; sessions must be renewed."],
            ["Brute-force protection", "Login and verification requests are rate-limited; repeated wrong PIN or "
                                       "verification-code attempts lock the account temporarily. Failed logins "
                                       "and lockouts are recorded in the access log."],
            ["Access control", "Each staff member has an explicit permission set per module (view, add, "
                               "approve, disburse, etc.); branch and loan-officer scoping limits what staff see."],
            ["Credential protection", "M-Pesa, bank, SMS and USSD integration credentials are encrypted at rest."],
            ["Audit trail", "Logins, staff actions and every loan event are logged with user, time and IP. "
                            "Activity log entries cannot be edited or deleted from the system."],
            ["Financial integrity", "Every money movement (disbursements, repayments, fees, penalties) is posted to "
                                    "a general ledger recording the balance before and after each entry."],
            ["Data protection", "Passwords are hashed, integration secrets are encrypted, and all traffic is served over HTTPS."],
        ],
        [4.2, 12.8],
    )

    # ── 2. User access review ────────────────────────────────────────────────
    doc.p("2. User access review", doc.h2)
    doc.p(f"{len(staff)} staff accounts on record, {len(active_staff)} active.", doc.small)
    doc.table(
        ["Name", "Role", "Branch", "Status", "2-step login", "Last login", "Created"],
        [[
            Raw(f"{escape(s.first_name)} {escape(s.last_name)}<br/><font size=7 color='#666666'>"
                f"{escape(s.email or (s.user.email if s.user_id else ''))}</font>"),
            s.get_role_display(), s.branch.name if s.branch_id else "All",
            "Active" if s.is_active else "Disabled", "On" if s.otp_login_enabled else "Off",
            _fmt_dt(s.user.last_login if s.user_id else None), s.created_at.strftime("%d %b %Y"),
        ] for s in staff],
        [4.0, 2.4, 2.2, 1.6, 1.7, 2.8, 2.3],
        empty="No staff accounts.",
    )

    # ── 3. Login activity ────────────────────────────────────────────────────
    access = TenantAuditLog.objects.filter(created_at__gte=since, created_at__lte=until)
    ok = access.filter(action="login", metadata__success=True)
    failed = access.filter(action="login", metadata__success=False)
    doc.p("3. Login activity", doc.h2)
    doc.table(
        ["Successful logins", "Failed logins", "Account lockouts", "Permission denied", "Data exports"],
        [[ok.count(), failed.count(), access.filter(action="lock").count(),
          access.filter(action="permission_denied").count(), access.filter(action="export").count()]],
        [3.4, 3.4, 3.4, 3.4, 3.4],
    )
    by_user = Counter()
    for row in failed.values("user__email", "metadata"):
        by_user[row["user__email"] or (row["metadata"] or {}).get("email") or "Unknown account"] += 1
    if by_user:
        doc.space(0.2)
        doc.p("Accounts with failed logins in the period:", doc.small)
        doc.table(["Account", "Failed attempts"], [[k, v] for k, v in by_user.most_common(15)], [12.0, 5.0])

    # ── 4. Sensitive loan actions by staff ───────────────────────────────────
    doc.p("4. Sensitive loan actions by staff", doc.h2)
    counts = defaultdict(Counter)
    amounts = defaultdict(lambda: Decimal("0"))
    keys = [k for k, _ in SENSITIVE_EVENTS]
    for r in LoanAuditLog.objects.filter(created_at__gte=since, created_at__lte=until, event_type__in=keys).values(
        "performed_by", "event_type", "amount",
    ):
        who_did = r["performed_by"] or "System (automatic)"
        counts[who_did][r["event_type"]] += 1
        amounts[r["event_type"]] += r["amount"] or 0
    used = [(k, label) for k, label in SENSITIVE_EVENTS if any(c[k] for c in counts.values())]
    if used:
        doc.table(
            ["Performed by"] + [label for _, label in used],
            [[person] + [c[k] or "" for k, _ in used] for person, c in sorted(counts.items())]
            + [[Raw("<b>Total value</b>")] + [_money(amounts[k]) if amounts[k] else "" for k, _ in used]],
            [4.5] + [12.5 / len(used)] * len(used),
        )
    else:
        doc.p("<i>No sensitive loan actions in this period.</i>", doc.small)
    write_offs = LoanApplication.objects.filter(written_off_on__gte=start, written_off_on__lte=end)
    if write_offs.exists():
        doc.space(0.2)
        doc.p("Loans written off in the period:", doc.small)
        doc.table(
            ["Date", "Loan", "Borrower", "Amount written off"],
            [[l.written_off_on.strftime("%d %b %Y"), l.application_ref, l.applicant.full_name,
              _money(l.written_off_amount)] for l in write_offs.select_related("applicant__tenant_user")[:100]],
            [3.0, 3.0, 7.0, 4.0],
        )

    # ── 5. Configuration changes ─────────────────────────────────────────────
    doc.p("5. Staff, permission and configuration changes", doc.h2)
    changes = ActivityLog.objects.filter(
        created_at__gte=since, created_at__lte=until, area__in=CHANGE_AREAS,
    ).order_by("-created_at")
    total_changes = changes.count()
    doc.table(
        ["When", "By", "Area", "What changed"],
        [[_fmt_dt(c.created_at), c.actor_name, c.get_area_display(), c.summary] for c in changes[:MAX_CHANGE_ROWS]],
        [2.9, 3.3, 2.3, 8.5],
        empty="No staff, permission or configuration changes in this period.",
    )
    if total_changes > MAX_CHANGE_ROWS:
        doc.p(f"Showing the latest {MAX_CHANGE_ROWS} of {total_changes} changes. The full list is in "
              "Audit → Activity Log.", doc.small)

    # ── 6. Portfolio classification (only when the lender uses CBK reports) ──
    from loans.services.loan_classification import cbk_reports_enabled
    cbk = cbk_classification_report(request, start, end) if cbk_reports_enabled() else None
    if cbk is not None:
        doc.p("6. Loan portfolio classification", doc.h2)
        doc.p(escape(cbk["subtitle"]), doc.small)
        doc.table(
            ["Classification", "Days in arrears", "Loans", "Outstanding", "% of portfolio", "Provision"],
            [[r["classification"], r["days"], r["loans"], _money(r["outstanding"]), f"{r['pct']}%",
              _money(r["provision"])] for r in cbk["rows"]]
            + [[Raw("<b>Total</b>"), "", cbk["totals"]["loans"], _money(cbk["totals"]["outstanding"]), "100%",
                _money(cbk["totals"]["provision"])]],
            [3.0, 3.0, 1.8, 3.4, 2.6, 3.2],
        )

    doc.space(0.6)
    doc.table(["Reviewed by (name)", "Designation", "Signature", "Date"], [["", "", "", ""]], [5.0, 4.0, 4.5, 3.5])

    buf = io.BytesIO()

    SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=2.2 * cm,
        title=f"{org} System Audit & Compliance Report", author=brand.PLATFORM_NAME,
    ).build(doc.items, canvasmaker=footer_canvas(
        lh, f"System Audit & Compliance Report  ·  {start:%d %b %Y} to {end:%d %b %Y}", side=1.5 * cm,
    ))
    return buf.getvalue()

