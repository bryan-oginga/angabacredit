"""
Bulk SMS: who a send goes to (audiences), what each person's message says
(placeholders), and how many SMS segments it costs.

Everything runs in the request's tenant schema and is scoped to what the
requesting staffer can see (branch, account manager, field agent's own
recruits, and the navbar branch switcher) — the same rules as the client list.
"""
import re
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import connection

from lendpoint.common.scoping import active_branch_id, branch_q, scope_members, scope_to_branch
from settings.utils import tenant_localdate
from loans.services.payment_accounts import account_number_for

MAX_RECIPIENTS = 20000
PREVIEW_SAMPLES = 3
ZERO = Decimal("0")


# ── Audiences ────────────────────────────────────────────────────────────────
# key → (label, description, number option {key, label, default} or None)

AUDIENCES = {
    "all": ("All clients", "Every client except deactivated ones.", None),
    "active_borrowers": ("Clients with an open loan", "Everyone currently repaying a loan.", None),
    "due": ("Loan due soon", "Clients with an instalment due from today up to N days ahead.",
            {"key": "days", "label": "Due within (days)", "default": 3}),
    "overdue": ("Overdue / in arrears", "Clients behind on an open loan by at least N days.",
                {"key": "min_days", "label": "Late at least (days)", "default": 1}),
    "inactive": ("Inactive borrowers", "Repaid and haven't borrowed again for N days — a win-back list.",
                 {"key": "min_days", "label": "Idle at least (days)", "default": 30}),
    "never_applied": ("Never applied for a loan", "Registered clients who have never taken a loan.", None),
    "not_activated": ("Not yet activated", "Registered clients still waiting for account activation.", None),
    "group": ("A lending group", "Active members of one group.", None),
    "selected": ("Selected clients", "Clients picked from the client list.", None),
}

# placeholder → description shown in the composer
PLACEHOLDERS = {
    "first_name": "Client's first name",
    "full_name": "Client's full name",
    "balance": "Outstanding loan balance",
    "amount_due": "Amount to pay now (arrears + next instalment)",
    "due_date": "Next due date (overdue: oldest missed date)",
    "days_overdue": "Days behind on payments",
    "loan_ref": "Open loan reference",
    "paybill": "Your mobile money merchant code / number (Integrations → Payments)",
    "account_number": "Client's payment account number",
    "org_name": "Your organisation name",
}
LOAN_PLACEHOLDERS = {"balance", "amount_due", "due_date", "days_overdue", "loan_ref"}
PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")


class AudienceError(ValueError):
    pass


def _int(value, default, lo=0, hi=3650):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def scoped_members(request):
    """Members the requesting staffer can see — mirrors MemberListView."""
    from members.models import Member
    tenant_user = getattr(request.user, "tenant_profile", None)
    qs = Member.objects.select_related("tenant_user")
    qs = scope_to_branch(qs, tenant_user, "tenant_user__branch", None, "registered_by")
    qs = scope_members(qs, tenant_user)
    branch_id = active_branch_id(request)
    if branch_id:
        qs = qs.filter(branch_q("tenant_user__branch_id", branch_id))
    return qs


def _open_loans():
    from loans.models.loan_application import LoanApplication
    return LoanApplication.objects.filter(
        loan_status__in=[LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED],
    )


def resolve_audience(request, audience, filters):
    """
    → (members queryset, label, cleaned filters). Raises AudienceError on a
    bad audience or missing group/selection.
    """
    from loans.models.loan_application import LoanApplication
    from loans.models.repayment_schedule import LoanRepaymentSchedule

    if audience not in AUDIENCES:
        raise AudienceError("Choose who to send to.")
    filters = filters or {}
    label, _, option = AUDIENCES[audience]
    cleaned = {}
    if option:
        cleaned[option["key"]] = _int(filters.get(option["key"]), option["default"])

    qs = scoped_members(request)
    today = tenant_localdate()

    if audience == "all":
        qs = qs.exclude(is_activated=False, deactivated_at__isnull=False)
    elif audience == "active_borrowers":
        qs = qs.filter(id__in=_open_loans().values("applicant_id"))
    elif audience == "due":
        days = cleaned["days"]
        rows = LoanRepaymentSchedule.objects.filter(
            is_paid=False, due_date__gte=today, due_date__lte=today + timedelta(days=days),
            loan__in=_open_loans(),
        )
        qs = qs.filter(id__in=rows.values("loan__applicant_id"))
        label = "Due today" if days == 0 else f"Due within {days} day{'s' if days != 1 else ''}"
    elif audience == "overdue":
        min_days = max(1, cleaned["min_days"])
        cleaned["min_days"] = min_days
        rows = LoanRepaymentSchedule.objects.filter(
            is_paid=False, due_date__lte=today - timedelta(days=min_days), loan__in=_open_loans(),
        )
        qs = qs.filter(id__in=rows.values("loan__applicant_id"))
        label = f"Overdue {min_days}+ day{'s' if min_days != 1 else ''}"
    elif audience == "inactive":
        from loans.api.views.portfolio_reports import _inactive
        ids = [i["loan"].applicant_id for i in _inactive(request, cleaned["min_days"])]
        qs = qs.filter(id__in=ids)
        label = f"Inactive {cleaned['min_days']}+ days"
    elif audience == "never_applied":
        qs = qs.exclude(id__in=LoanApplication.objects.values("applicant_id")) \
               .exclude(is_activated=False, deactivated_at__isnull=False)
    elif audience == "not_activated":
        qs = qs.filter(is_activated=False, deactivated_at__isnull=True)
    elif audience == "group":
        from group_lending.models import LendingGroup
        group_id = _int(filters.get("group_id"), 0, hi=10 ** 9)
        group = LendingGroup.objects.filter(pk=group_id).first()
        if not group:
            raise AudienceError("Choose a group.")
        cleaned["group_id"] = group.pk
        qs = qs.filter(group_memberships__group=group, group_memberships__is_active=True)
        label = f"Group: {group.name}"
    elif audience == "selected":
        ids = [int(i) for i in (filters.get("member_ids") or []) if str(i).isdigit()]
        if not ids:
            raise AudienceError("Select at least one client.")
        if len(ids) > MAX_RECIPIENTS:
            raise AudienceError(f"At most {MAX_RECIPIENTS:,} clients per send.")
        cleaned["member_ids"] = ids
        qs = qs.filter(id__in=ids)
        label = f"{len(ids)} selected client{'s' if len(ids) != 1 else ''}"

    return qs.distinct(), label, cleaned


# ── Message rendering ────────────────────────────────────────────────────────

GSM7 = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM7_EXT = set("^{}\\[~]|€")


def sms_parts(text):
    """SMS segments a message takes: 160/153 for GSM-7, 70/67 once any other character appears."""
    if all(c in GSM7 or c in GSM7_EXT for c in text):
        length = sum(2 if c in GSM7_EXT else 1 for c in text)
        single, multi = 160, 153
    else:
        length = len(text.encode("utf-16-le")) // 2
        single, multi = 70, 67
    if length <= single:
        return 1
    return -(-length // multi)


def unknown_placeholders(message):
    return sorted({p for p in PLACEHOLDER_RE.findall(message) if p not in PLACEHOLDERS})


def _money(value):
    return f"{value:,.0f}"


def _loan_context(member_ids, audience, filters):
    """member id → loan placeholder values, from open loans' unpaid schedule rows."""
    from loans.models.loan_application import BALANCE_REMAINING_EXPR
    from loans.models.repayment_schedule import LoanRepaymentSchedule

    today = tenant_localdate()
    window_end = today + timedelta(days=filters.get("days", 0)) if audience == "due" else None
    rows = (LoanRepaymentSchedule.objects
            .filter(is_paid=False, loan__in=_open_loans(), loan__applicant_id__in=member_ids)
            .annotate(bal=BALANCE_REMAINING_EXPR)
            .values_list("loan__applicant_id", "loan__application_ref", "due_date", "bal"))

    by_member = defaultdict(list)
    for member_id, ref, due, bal in rows:
        if bal and bal > 0:
            by_member[member_id].append((due, bal, ref))

    out = {}
    for member_id, items in by_member.items():
        items.sort(key=lambda r: r[0])
        balance = sum((b for _, b, _ in items), ZERO)
        missed = [r for r in items if r[0] < today]
        upcoming = [r for r in items if r[0] >= today]
        arrears = sum((b for _, b, _ in missed), ZERO)
        if audience == "due":
            in_window = [r for r in upcoming if r[0] <= window_end]
            amount_due = arrears + sum((b for _, b, _ in in_window), ZERO)
            due_date = in_window[0][0] if in_window else (upcoming[0][0] if upcoming else None)
        elif audience == "overdue":
            amount_due = arrears
            due_date = missed[0][0] if missed else None
        else:
            nxt = upcoming[0][0] if upcoming else None
            amount_due = arrears + sum((b for d, b, _ in upcoming if d == nxt), ZERO)
            due_date = nxt or (missed[0][0] if missed else None)
        out[member_id] = {
            "balance": _money(balance),
            "amount_due": _money(amount_due),
            "due_date": due_date.strftime("%d %b %Y") if due_date else "",
            "days_overdue": str((today - missed[0][0]).days) if missed else "0",
            "loan_ref": items[0][2] or "",
        }
    return out


def _org_context():
    from loans.services.repayment_reminder_service import payment_instruction
    from settings.models.organization_profile import OrganizationProfile
    profile = OrganizationProfile.objects.filter(id=1).first()
    org = (profile.trading_name or profile.organization_name) if profile else ""
    # The primary payment provider (e.g. MTN MoMo merchant code); a legacy M-Pesa config only if there's none.
    from integrations.models.payment_provider import PaymentProvider
    provider = PaymentProvider.primary()
    number = provider.account_number if provider else payment_instruction(connection.schema_name)[1]
    return {"org_name": org or "", "paybill": number or ""}


def render(message, context):
    return PLACEHOLDER_RE.sub(lambda m: str(context.get(m.group(1), m.group(0))), message).strip()


def build_messages(request, audience, filters, message, kind):
    """
    Everyone the send would reach, with each personalised message.

    → {"label", "filters", "messages": [{member_id, name, phone, text, parts}],
       "skipped": {"no_phone", "invalid_phone", "duplicate", "opted_out"}}
    """
    from notifications.services.sms_service import SMSService

    qs, label, cleaned = resolve_audience(request, audience, filters)
    members = list(qs.order_by("id")[: MAX_RECIPIENTS + 1])
    if len(members) > MAX_RECIPIENTS:
        raise AudienceError(f"That's more than {MAX_RECIPIENTS:,} clients — narrow it down (e.g. by branch).")

    used = set(PLACEHOLDER_RE.findall(message))
    loan_ctx = _loan_context([m.id for m in members], audience, cleaned) if used & LOAN_PLACEHOLDERS else {}
    org_ctx = _org_context() if used & {"org_name", "paybill"} else {}

    sms = SMSService()
    skipped = {"no_phone": 0, "invalid_phone": 0, "duplicate": 0, "opted_out": 0}
    seen, out = set(), []
    for m in members:
        if kind == "promotional" and m.sms_promotions_opt_out:
            skipped["opted_out"] += 1
            continue
        tu = m.tenant_user
        raw = (tu.phone_number if tu else "") or m.alt_phone
        if not raw:
            skipped["no_phone"] += 1
            continue
        try:
            phone = sms.normalize_phone(raw)
        except ValueError:
            skipped["invalid_phone"] += 1
            continue
        if phone in seen:
            skipped["duplicate"] += 1
            continue
        seen.add(phone)
        ctx = {
            **org_ctx,
            "first_name": (tu.first_name if tu else "") or "Client",
            "full_name": (tu.full_name if tu else "") or "Client",
            "account_number": account_number_for(m),
            "balance": "0", "amount_due": "0", "due_date": "", "days_overdue": "0", "loan_ref": "",
            **loan_ctx.get(m.id, {}),
        }
        text = render(message, ctx)
        out.append({"member_id": m.id, "name": ctx["full_name"], "phone": phone,
                    "text": text, "parts": sms_parts(text)})
    return {"label": label, "filters": cleaned, "messages": out, "skipped": skipped}

