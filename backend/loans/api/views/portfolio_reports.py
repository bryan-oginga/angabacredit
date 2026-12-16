"""
Portfolio reports — the Loandisk-style report pack, served by one endpoint.

Each report returns its own column definitions alongside the rows, so a single
frontend page renders any of them and the Excel/PDF exports use the exact same
columns:

    {"title", "subtitle", "columns": [{"key", "label", "type"}], "rows", "totals"}

column type: text | int | money | pct | date

Plan split: borrowers, disbursements and par are basic (reports_basic, every
plan); the rest need reports_advanced (Professional and up), and the CBK
reports need cbk_reporting (Professional and up) plus the organisation's switch. Every query is
branch/officer scoped via lendpoint.common.scoping, like the other reports.
"""
from collections import Counter, defaultdict
from functools import lru_cache
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, F, Max, Min, Q, Sum
from django.db.models.functions import TruncDay, TruncMonth
from django.http import Http404
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models.general_ledger import GeneralLedger
from settings.utils import tenant_localdate
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from lendpoint.common.scoping import GL_LOOKUPS, SCHEDULE_LOOKUPS, scope_request
from loans.api.views.loan_reports import (
    _ExcelRenderer, _PDFRenderer, _d, _excel_response, _parse_dates, _pdf_response, _subtitle,
)
from loans.models.loan_application import BALANCE_REMAINING_EXPR, LoanApplication
from loans.models.loan_product import LoanProduct
from loans.models.repayment_schedule import LoanRepaymentSchedule
from members.models import Member
from settings.models.tenant_features import TenantFeatures
from tenant_accounts.models import TenantUser
from settings.utils import tenant_localdate
from tenant_accounts.permissions.base import CanExportReport, can
from tenant_accounts.policy.role_policy import REPORT_KEYS, report_key

ZERO = Decimal("0.00")
OPEN = [LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED]
EVER_DISBURSED = OPEN + [LoanApplication.LoanStatus.CLOSED]
REPAYMENT_TYPES = [GeneralLedger.TransactionType.REPAYMENT, GeneralLedger.TransactionType.MANUAL_REPAYMENT]


def C(key, label, type_="text", ratio=None, subtotal=True):
    """
    A column. A pct column's `ratio` ([part key, whole key]) lets subtotals
    recompute it; subtotal=False leaves a figure out of group subtotals
    (a per-instalment amount means nothing summed).
    """
    col = {"key": key, "label": label, "type": type_}
    if ratio:
        col["ratio"] = list(ratio)
    if not subtotal:
        col["subtotal"] = False
    return col


def _officer_filter(qs, request, lookup):
    officer_id = request.query_params.get("officer_id")
    if officer_id and officer_id.isdigit():
        qs = qs.filter(**{lookup: int(officer_id)})
    return qs


def _loans(request):
    return _officer_filter(scope_request(LoanApplication.objects.all(), request), request, "assigned_officer_id")


def _collections(request, start, end):
    qs = GeneralLedger.objects.filter(
        transaction_type__in=REPAYMENT_TYPES, entry_type=GeneralLedger.EntryType.CREDIT,
        transaction_date__date__gte=start, transaction_date__date__lte=end,
    )
    return _officer_filter(scope_request(qs, request, **GL_LOOKUPS), request, "loan_application__assigned_officer_id")


def _disbursed_in(request, start, end):
    return _loans(request).filter(
        loan_status__in=EVER_DISBURSED, disbursement_date__isnull=False,
        disbursement_date__date__gte=start, disbursement_date__date__lte=end,
    )


def _days_overdue_by_loan(request, today):
    """Loan id → days since its oldest unpaid past-due installment."""
    qs = _officer_filter(
        scope_request(
            LoanRepaymentSchedule.objects.filter(is_paid=False, due_date__lt=today, loan__loan_status__in=OPEN),
            request, **SCHEDULE_LOOKUPS,
        ), request, "loan__assigned_officer_id",
    )
    from settings.utils import counts_due_date, days_past_due
    inclusive = counts_due_date()
    return {r["loan_id"]: days_past_due(r["oldest"], today, inclusive)
            for r in qs.values("loan_id").annotate(oldest=Min("due_date"))}


def _sum(rows, keys):
    return {k: sum((_d(r.get(k)) for r in rows), ZERO) for k in keys}


def _pct(part, whole):
    return (Decimal(part) / Decimal(whole) * 100).quantize(Decimal("0.01")) if whole else ZERO


# ── Reports ───────────────────────────────────────────────────────────────────

def borrowers_report(request, start, end):
    """Snapshot of every borrower with at least one loan (date range not applied)."""
    loans = _loans(request).filter(loan_status__in=EVER_DISBURSED)
    per = loans.values("applicant_id").annotate(
        loans=Count("id"),
        open_loans=Count("id", filter=Q(loan_status__in=OPEN)),
        borrowed=Sum("principal_amount"),
        outstanding=Sum("outstanding_balance", filter=Q(loan_status__in=OPEN)),
        last_loan=Max("disbursement_date"),
    )
    per = {r["applicant_id"]: r for r in per}
    repaid = dict(
        GeneralLedger.objects.filter(
            loan_application__in=loans, transaction_type__in=REPAYMENT_TYPES,
            entry_type=GeneralLedger.EntryType.CREDIT,
        ).values("member_id").annotate(t=Sum("amount")).values_list("member_id", "t")
    )
    members = Member.objects.filter(id__in=list(per)).select_related("tenant_user__branch")
    rows = []
    for m in members:
        r = per[m.id]
        rows.append({
            "member_name": m.full_name, "membership_number": m.membership_number, "phone": m.phone_number,
            "branch": m.branch.name if m.branch else "",
            "loans": r["loans"], "open_loans": r["open_loans"],
            "borrowed": _d(r["borrowed"]), "repaid": _d(repaid.get(m.id)),
            "outstanding": _d(r["outstanding"]),
            "last_loan": tenant_localdate(r["last_loan"]) if r["last_loan"] else None,
            "status": "Active borrower" if r["open_loans"] else "No open loan",
        })
    rows.sort(key=lambda r: -r["outstanding"])
    return {
        "title": "Borrower Report", "subtitle": f"As at {tenant_localdate():%d %b %Y} · {len(rows)} borrowers",
        "columns": [
            C("member_name", "Borrower"), C("membership_number", "Membership #"), C("phone", "Phone"),
            C("branch", "Branch"), C("loans", "Loans", "int"), C("open_loans", "Open", "int"),
            C("borrowed", "Total Borrowed", "money"), C("repaid", "Total Repaid", "money"),
            C("outstanding", "Outstanding", "money"), C("last_loan", "Last Loan", "date"), C("status", "Status"),
        ],
        "rows": rows, "totals": _sum(rows, ["borrowed", "repaid", "outstanding"]),
    }


def disbursements_report(request, start, end):
    qs = _disbursed_in(request, start, end).select_related(
        "applicant__tenant_user", "loan_product", "assigned_officer",
    ).order_by("disbursement_date")
    rows = []
    for l in qs:
        fees = _d(l.processing_fee) + _d(l.legal_fee)
        rows.append({
            "date": tenant_localdate(l.disbursement_date), "member_name": l.applicant.full_name,
            "application_ref": l.application_ref, "product": l.loan_product.name if l.loan_product_id else "",
            "officer": f"{l.assigned_officer.first_name} {l.assigned_officer.last_name}" if l.assigned_officer_id else "",
            "principal": _d(l.principal_amount), "fees": fees,
            # A top-up's payout less the earlier loan it paid off.
            "cleared": _d(l.topup_payoff) if l.topup_of_id else ZERO, "paid_out": _d(l.disbursement_amount),
            "interest": _d(l.loan_yield), "total_due": _d(l.total_repayment), "status": l.loan_status,
            "type": "Top-up" if l.topup_of_id else "Rollover" if l.rolled_over_from_id else "",
        })
    return {
        "title": "Disbursement Report", "subtitle": f"{_subtitle(start, end)} · {len(rows)} loans",
        "columns": [
            C("date", "Released", "date"), C("member_name", "Borrower"), C("application_ref", "Loan Ref"),
            C("product", "Product"), C("officer", "Officer"), C("type", "Type"), C("principal", "Principal", "money"),
            C("fees", "Fees", "money"), C("cleared", "Old Loan Cleared", "money"), C("paid_out", "Paid Out", "money"),
            C("interest", "Interest", "money"), C("total_due", "Total Due", "money"), C("status", "Status"),
        ],
        "rows": rows, "totals": _sum(rows, ["principal", "fees", "cleared", "paid_out", "interest", "total_due"]),
    }


def topups_report(request, start, end):
    """Top-ups paid out in the period: the loan each one cleared, how much of it, and the cash the client got."""
    qs = _disbursed_in(request, start, end).filter(topup_of__isnull=False).select_related(
        "applicant__tenant_user", "loan_product", "assigned_officer", "topup_of",
    ).order_by("disbursement_date")
    rows = []
    for l in qs:
        rows.append({
            "date": tenant_localdate(l.disbursement_date), "member_name": l.applicant.full_name,
            "application_ref": l.application_ref, "old_ref": l.topup_of.application_ref if l.topup_of_id else "",
            "product": l.loan_product.name if l.loan_product_id else "",
            "officer": f"{l.assigned_officer.first_name} {l.assigned_officer.last_name}" if l.assigned_officer_id else "",
            "old_principal": _d(l.topup_of.principal_amount) if l.topup_of_id else ZERO,
            "principal": _d(l.principal_amount), "cleared": _d(l.topup_payoff),
            "fees": _d(l.processing_fee) + _d(l.legal_fee) + sum(
                (_d(f.get("amount")) for f in (l.extra_fees or []) if not f.get("skip")), ZERO),
            "paid_out": _d(l.disbursement_amount), "interest_rate": _d(l.interest_rate),
            "term": l.term_label, "interest": _d(l.loan_yield), "status": l.loan_status,
        })
    return {
        "title": "Top-ups", "subtitle": f"{_subtitle(start, end)} · {len(rows)} top-ups",
        "columns": [
            C("date", "Released", "date"), C("member_name", "Borrower"), C("application_ref", "Top-up Ref"),
            C("old_ref", "Loan Topped Up"), C("product", "Product"), C("officer", "Officer"),
            C("old_principal", "Previous Principal", "money"), C("principal", "New Principal", "money"),
            C("cleared", "Old Balance Cleared", "money"), C("fees", "Fees & Charges", "money"),
            C("paid_out", "Cash Paid Out", "money"), C("interest_rate", "Rate %", "pct", subtotal=False),
            C("term", "Term"), C("interest", "Interest", "money"), C("status", "Status"),
        ],
        "rows": rows,
        "totals": _sum(rows, ["old_principal", "principal", "cleared", "fees", "paid_out", "interest"]),
        "summary": {"cards": [
            {"label": "Top-ups", "value": len(rows), "type": "int"},
            {"label": "New principal", "value": sum((r["principal"] for r in rows), ZERO), "type": "money"},
            {"label": "Old balances cleared", "value": sum((r["cleared"] for r in rows), ZERO), "type": "money"},
            {"label": "Cash paid out", "value": sum((r["paid_out"] for r in rows), ZERO), "type": "money"},
        ]},
    }


def fees_report(request, start, end):
    qs = _disbursed_in(request, start, end).filter(
        Q(processing_fee__gt=0) | Q(legal_fee__gt=0) | Q(loan_penalty__gt=0),
    ).select_related("applicant__tenant_user", "loan_product").order_by("disbursement_date")
    rows = [{
        "date": tenant_localdate(l.disbursement_date), "member_name": l.applicant.full_name,
        "application_ref": l.application_ref, "product": l.loan_product.name if l.loan_product_id else "",
        "processing_fee": _d(l.processing_fee), "legal_fee": _d(l.legal_fee), "penalty": _d(l.loan_penalty),
        "total": _d(l.processing_fee) + _d(l.legal_fee) + _d(l.loan_penalty),
    } for l in qs]
    return {
        "title": "Fees Report",
        "subtitle": f"Fees and penalties on loans released {_subtitle(start, end)}",
        "columns": [
            C("date", "Released", "date"), C("member_name", "Borrower"), C("application_ref", "Loan Ref"),
            C("product", "Product"), C("processing_fee", "Processing Fee", "money"),
            C("legal_fee", "Legal Fee", "money"), C("penalty", "Penalties", "money"), C("total", "Total", "money"),
        ],
        "rows": rows, "totals": _sum(rows, ["processing_fee", "legal_fee", "penalty", "total"]),
    }


def _grouped_report(request, start, end, *, group_key, label_of, names_for, title, group_label):
    """Shared by the product and officer reports: activity in range + portfolio now."""
    today = tenant_localdate()
    late = _days_overdue_by_loan(request, today)
    groups = defaultdict(lambda: {
        "disbursed_count": 0, "disbursed": ZERO, "interest": ZERO, "fees": ZERO, "collected": ZERO,
        "open_loans": 0, "outstanding": ZERO, "par30": ZERO,
    })
    names = {}

    for l in _disbursed_in(request, start, end).select_related("loan_product", "assigned_officer"):
        g = groups[getattr(l, group_key)]
        names[getattr(l, group_key)] = label_of(l)
        g["disbursed_count"] += 1
        g["disbursed"] += _d(l.principal_amount)
        g["interest"] += _d(l.loan_yield)
        g["fees"] += _d(l.processing_fee) + _d(l.legal_fee)

    for l in _loans(request).filter(loan_status__in=OPEN).select_related("loan_product", "assigned_officer"):
        g = groups[getattr(l, group_key)]
        names[getattr(l, group_key)] = label_of(l)
        g["open_loans"] += 1
        g["outstanding"] += _d(l.outstanding_balance)
        if late.get(l.id, 0) > 30:
            g["par30"] += _d(l.outstanding_balance)

    collected = _collections(request, start, end).values(f"loan_application__{group_key}").annotate(t=Sum("amount"))
    for r in collected:
        groups[r[f"loan_application__{group_key}"]]["collected"] += _d(r["t"])
    # Groups seen only through collections (e.g. a product with no loans released in range).
    missing = [k for k in groups if k is not None and k not in names]
    if missing:
        names.update(names_for(missing))

    rows = []
    for key, g in groups.items():
        rows.append({"id": key, "name": names.get(key) or "Unassigned", **g,
                     "par30_pct": _pct(g["par30"], g["outstanding"])})
    rows.sort(key=lambda r: -r["outstanding"])
    totals = _sum(rows, ["disbursed", "interest", "fees", "collected", "outstanding", "par30"])
    totals.update({
        "disbursed_count": sum(r["disbursed_count"] for r in rows),
        "open_loans": sum(r["open_loans"] for r in rows),
        "par30_pct": _pct(totals["par30"], totals["outstanding"]),
    })
    return {
        "title": title,
        "subtitle": f"Activity {_subtitle(start, end)} · portfolio as at {today:%d %b %Y}",
        "columns": [
            C("name", group_label), C("disbursed_count", "Loans Released", "int"),
            C("disbursed", "Principal Released", "money"), C("interest", "Interest", "money"),
            C("fees", "Fees", "money"), C("collected", "Collected", "money"),
            C("open_loans", "Open Loans", "int"), C("outstanding", "Outstanding", "money"),
            C("par30", "PAR > 30 days", "money"), C("par30_pct", "PAR30 %", "pct", ("par30", "outstanding")),
        ],
        "rows": rows, "totals": totals,
    }


def loan_products_report(request, start, end):
    return _grouped_report(
        request, start, end, group_key="loan_product_id", group_label="Product", title="Product Performance",
        label_of=lambda l: l.loan_product.name if l.loan_product_id else "—",
        names_for=lambda ids: dict(LoanProduct.objects.filter(id__in=ids).values_list("id", "name")),
    )


def loan_officers_report(request, start, end):
    """
    One row per loan officer, banded by their branch: today's and yesterday's
    instalments still unpaid, arrears and PAR, active/inactive customers,
    loans released, cleared and new in the period, plus collections and PAR30.
    """
    data = _grouped_report(
        request, start, end, group_key="assigned_officer_id", group_label="Loan Officer",
        title="Loan Officer Performance",
        label_of=lambda l: (f"{l.assigned_officer.first_name} {l.assigned_officer.last_name}".strip()
                            if l.assigned_officer_id else "Unassigned"),
        names_for=lambda ids: {
            u.id: f"{u.first_name} {u.last_name}".strip() for u in TenantUser.objects.filter(id__in=ids)
        },
    )
    today = tenant_localdate()
    yesterday = today - timedelta(days=1)
    officer = "loan__assigned_officer_id"
    open_sched = _officer_filter(
        scope_request(LoanRepaymentSchedule.objects.filter(loan__loan_status__in=OPEN), request, **SCHEDULE_LOOKUPS),
        request, officer,
    )

    def unpaid_due_on(day):
        return {r[officer]: r for r in open_sched.filter(due_date=day, is_paid=False).values(officer).annotate(
            n=Count("loan_id", distinct=True), amount=Sum(BALANCE_REMAINING_EXPR))}

    due_yesterday, due_today = unpaid_due_on(yesterday), unpaid_due_on(today)
    positions = _loan_positions(request, today)
    officer_of = dict(LoanApplication.objects.filter(id__in=list(positions)).values_list("id", "assigned_officer_id"))
    arrears = defaultdict(lambda: [0, ZERO])
    for loan_id, pos in positions.items():
        a = arrears[officer_of.get(loan_id)]
        a[0] += 1
        a[1] += _d(pos["arrears"])
    active = dict(_loans(request).filter(loan_status__in=OPEN).values("assigned_officer_id")
                  .annotate(n=Count("applicant_id", distinct=True)).values_list("assigned_officer_id", "n"))
    inactive = Counter(i["loan"].assigned_officer_id for i in _inactive(request, 30))
    released = list(_disbursed_in(request, start, end).values(
        "assigned_officer_id", "applicant_id", "disbursement_date", "loan_status", "principal_amount",
        "rolled_over_from_id", "topup_of_id"))
    # A borrower's first-ever loan (any officer, any branch) makes it a new loan.
    first_loan = dict(LoanApplication.objects.filter(
        applicant_id__in={r["applicant_id"] for r in released}, disbursement_date__isnull=False,
    ).values("applicant_id").annotate(first=Min("disbursement_date")).values_list("applicant_id", "first"))
    cleared, new, topups = defaultdict(lambda: [0, ZERO]), Counter(), Counter()
    for r in released:
        if r["rolled_over_from_id"] or r["topup_of_id"]:
            topups[r["assigned_officer_id"]] += 1
        if r["loan_status"] == LoanApplication.LoanStatus.CLOSED:
            c = cleared[r["assigned_officer_id"]]
            c[0] += 1
            c[1] += _d(r["principal_amount"])
        if first_loan.get(r["applicant_id"]) == r["disbursement_date"]:
            new[r["assigned_officer_id"]] += 1

    # An officer sits under their own branch (Staff → branch), as on a staff list.
    home = {u.id: (u.branch.name if u.branch_id else "")
            for u in TenantUser.objects.filter(id__in=[r["id"] for r in data["rows"] if r["id"]])
            .select_related("branch")}
    for r in data["rows"]:
        k = r["id"]
        r.update({
            "branch": home.get(k, ""),
            "due_yesterday_n": due_yesterday.get(k, {}).get("n", 0),
            "due_yesterday": _d(due_yesterday.get(k, {}).get("amount")),
            "due_today_n": due_today.get(k, {}).get("n", 0), "due_today": _d(due_today.get(k, {}).get("amount")),
            "arrears_n": arrears[k][0], "arrears": arrears[k][1], "par_pct": _pct(arrears[k][1], r["outstanding"]),
            "active": active.get(k, 0), "inactive": inactive.get(k, 0),
            "cleared_n": cleared[k][0], "cleared": cleared[k][1], "new_loans": new.get(k, 0),
            "topups": topups.get(k, 0), "revenue": r["interest"] + r["fees"],
        })

    # Targets are monthly: shown when the period is one whole month so far
    # (This Month / Last Month), measured against collections in it.
    with_targets = start.day == 1 and (start.year, start.month) == (end.year, end.month)
    if with_targets:
        from staff.services.collection_performance import effective_officer_targets, get_target_plan
        plan = get_target_plan(start)
        own = effective_officer_targets(start, [r["id"] for r in data["rows"] if r["id"]])
        for r in data["rows"]:
            target = plan["targets"].get(r["id"], (ZERO, ""))[0] if r["id"] else ZERO
            mine = own.get(r["id"])
            r.update({
                "target": target, "achieved_pct": _pct(r["collected"], target),
                "new_clients_target": (mine.new_clients_target or 0) if mine else 0,
            })
    rows = data["rows"]
    rows.sort(key=lambda r: (r["branch"] == "", r["branch"], -r["outstanding"]))
    totals = _sum(rows, ["disbursed", "interest", "fees", "revenue", "collected", "outstanding", "par30",
                         "due_yesterday", "due_today", "arrears", "cleared"] + (["target"] if with_targets else []))
    totals.update({k: sum(r[k] for r in rows) for k in (
        "disbursed_count", "open_loans", "due_yesterday_n", "due_today_n", "arrears_n",
        "active", "inactive", "cleared_n", "new_loans", "topups")
        + (("new_clients_target",) if with_targets else ())})
    if with_targets:
        totals["achieved_pct"] = _pct(totals["collected"], totals["target"])
    totals["par_pct"] = _pct(totals["arrears"], totals["outstanding"])
    totals["par30_pct"] = _pct(totals["par30"], totals["outstanding"])
    data.update({
        "totals": totals,
        "subtitle": (f"Released, cleared and collected {_subtitle(start, end)} · "
                     f"due, arrears and portfolio as at {today:%d %b %Y}"),
        "columns": [
            C("branch", "Branch"), C("name", "Loan Officer"),
            C("due_yesterday_n", "Due Yesterday (loans)", "int"), C("due_yesterday", "Due Yesterday Unpaid", "money"),
            C("due_today_n", "Due Today (loans)", "int"), C("due_today", "Due Today Unpaid", "money"),
            C("arrears_n", "Arrears Count", "int"), C("arrears", "Arrears Amount", "money"),
            C("outstanding", "Outstanding Loan Balance", "money"),
            C("par_pct", "PAR (%)", "pct", ("arrears", "outstanding")),
            C("active", "Active Customers", "int"), C("inactive", "Inactive Customers", "int"),
            C("disbursed_count", "Loans Disbursed", "int"), C("disbursed", "Amount Disbursed", "money"),
            C("cleared_n", "Cleared Loans", "int"), C("cleared", "Cleared Amount", "money"),
            C("new_loans", "New Loans", "int"), C("topups", "Top-ups / Rollovers", "int"),
            C("open_loans", "Open Loans", "int"),
            C("interest", "Interest", "money"), C("fees", "Fees", "money"),
            C("revenue", "Revenue Generated", "money"), C("collected", "Collected", "money"),
            *([C("target", "Collection Target", "money"),
               C("achieved_pct", "Target Achieved %", "pct", ("collected", "target")),
               C("new_clients_target", "New Clients Target", "int")] if with_targets else []),
            C("par30", "PAR > 30 days", "money"), C("par30_pct", "PAR30 %", "pct", ("par30", "outstanding")),
        ],
        "group_by": ["branch"],
    })
    if with_targets:
        data["summary"] = {"cards": [
            {"label": "Collected", "value": totals["collected"], "type": "money"},
            {"label": "Collection target", "value": totals["target"], "type": "money"},
            {"label": "Target achieved", "value": totals["achieved_pct"], "type": "pct"},
            {"label": "New loans", "value": totals["new_loans"], "type": "int"},
            {"label": "Top-ups / rollovers", "value": totals["topups"], "type": "int"},
            {"label": "Revenue generated", "value": totals["revenue"], "type": "money"},
        ]}
    else:
        data["summary"] = {"cards": [
            {"label": "Collected", "value": totals["collected"], "type": "money"},
            {"label": "New loans", "value": totals["new_loans"], "type": "int"},
            {"label": "Top-ups / rollovers", "value": totals["topups"], "type": "int"},
            {"label": "Revenue generated", "value": totals["revenue"], "type": "money"},
        ]}
    return data


PAR_BUCKETS = [("Current", 0, 0), ("1–30 days", 1, 30), ("31–60 days", 31, 60),
               ("61–90 days", 61, 90), ("91–180 days", 91, 180), ("Over 180 days", 181, None)]


def par_report(request, start, end):
    """Portfolio at risk, as at today: open-loan balances bucketed by days overdue."""
    today = tenant_localdate()
    late = _days_overdue_by_loan(request, today)
    buckets = {label: {"loans": 0, "outstanding": ZERO} for label, _, _ in PAR_BUCKETS}
    total = ZERO
    for loan_id, balance in _loans(request).filter(loan_status__in=OPEN).values_list("id", "outstanding_balance"):
        days = late.get(loan_id, 0)
        balance = _d(balance)
        total += balance
        for label, lo, hi in PAR_BUCKETS:
            if days >= lo and (hi is None or days <= hi):
                buckets[label]["loans"] += 1
                buckets[label]["outstanding"] += balance
                break
    rows = [{"bucket": label, **b, "pct": _pct(b["outstanding"], total)} for label, b in buckets.items()]
    at_risk = sum((r["outstanding"] for r in rows[1:]), ZERO)
    over30 = sum((r["outstanding"] for r in rows[2:]), ZERO)
    return {
        "title": "Portfolio at Risk (PAR)",
        "subtitle": f"As at {today:%d %b %Y} · PAR1 {_pct(at_risk, total)}% · PAR30 {_pct(over30, total)}%",
        "columns": [C("bucket", "Days Overdue"), C("loans", "Loans", "int"),
                    C("outstanding", "Outstanding", "money"), C("pct", "% of Portfolio", "pct")],
        "rows": rows,
        "totals": {"loans": sum(r["loans"] for r in rows), "outstanding": total, "pct": Decimal("100.00") if total else ZERO},
        "summary": {"par1_pct": _pct(at_risk, total), "par30_pct": _pct(over30, total), "portfolio": total},
    }


def _periodic(request, start, end, trunc, label_fmt, title):
    def bucket(qs, field, **agg):
        return {r["p"].date() if hasattr(r["p"], "date") else r["p"]: r
                for r in qs.annotate(p=trunc(field)).values("p").annotate(**agg)}

    disbursed = bucket(_disbursed_in(request, start, end), "disbursement_date",
                       n=Count("id"), principal=Sum("principal_amount"),
                       fees=Sum("processing_fee"), legal=Sum("legal_fee"), interest=Sum("loan_yield"))
    collected = bucket(_collections(request, start, end), "transaction_date", t=Sum("amount"), n=Count("id"))
    members = scope_request(Member.objects.filter(created_at__date__gte=start, created_at__date__lte=end),
                            request, branch_lookup="tenant_user__branch", officer_lookup=None)
    new_members = bucket(members, "created_at", n=Count("id"))
    # Expected: instalments (+ penalties) falling due in each period, and how much of them is paid —
    # the same basis as the Collection Rate report.
    expected = bucket(_officer_filter(
        scope_request(LoanRepaymentSchedule.objects.filter(
            due_date__gte=start, due_date__lte=end,
            loan__loan_status__in=EVER_DISBURSED + [LoanApplication.LoanStatus.WRITTEN_OFF],
        ), request, **SCHEDULE_LOOKUPS),
        request, "loan__assigned_officer_id",
    ), "due_date", due=Sum(F("amount_due") + F("penalty_amount")), paid=Sum("amount_paid"))

    periods = sorted(set(disbursed) | set(collected) | set(new_members) | set(expected))
    rows = []
    for p in periods:
        d, c, m, e = disbursed.get(p, {}), collected.get(p, {}), new_members.get(p, {}), expected.get(p, {})
        due, paid = _d(e.get("due")), _d(e.get("paid"))
        rows.append({
            "period": p.strftime(label_fmt), "loans_released": d.get("n", 0),
            "principal": _d(d.get("principal")), "interest": _d(d.get("interest")),
            "fees": _d(d.get("fees")) + _d(d.get("legal")),
            "payments": c.get("n", 0), "collected": _d(c.get("t")), "new_borrowers": m.get("n", 0),
            "expected": due, "expected_paid": paid, "collection_rate": _pct(paid, due),
        })
    totals = _sum(rows, ["principal", "interest", "fees", "collected", "expected", "expected_paid"])
    totals["collection_rate"] = _pct(totals["expected_paid"], totals["expected"])
    totals.update({k: sum(r[k] for r in rows) for k in ("loans_released", "payments", "new_borrowers")})
    return {
        "title": title, "subtitle": _subtitle(start, end),
        "columns": [
            C("period", "Period"), C("loans_released", "Loans Released", "int"),
            C("principal", "Principal Released", "money"), C("interest", "Interest", "money"),
            C("fees", "Fees", "money"), C("payments", "Payments", "int"),
            C("collected", "Collected", "money"),
            C("expected", "Expected", "money"), C("expected_paid", "Paid of Expected", "money"),
            C("collection_rate", "Collection Rate", "pct", ("expected_paid", "expected")),
            C("new_borrowers", "New Borrowers", "int"),
        ],
        "rows": rows, "totals": totals,
        "summary": {"cards": [
            {"label": "Expected", "value": totals["expected"], "type": "money"},
            {"label": "Paid of expected", "value": totals["expected_paid"], "type": "money"},
            {"label": "Collection rate", "value": totals["collection_rate"], "type": "pct"},
            {"label": "Collected", "value": totals["collected"], "type": "money"},
        ]},
    }


def written_off_report(request, start, end):
    """Loans written off in the period, what was written off, and what has come back since."""
    qs = _loans(request).filter(written_off_on__gte=start, written_off_on__lte=end).select_related(
        "applicant__tenant_user", "loan_product", "assigned_officer",
    ).order_by("written_off_on")
    loans = list(qs)
    recovered = defaultdict(lambda: ZERO)
    for e in GeneralLedger.objects.filter(
        loan_application__in=loans, transaction_type__in=REPAYMENT_TYPES, entry_type=GeneralLedger.EntryType.CREDIT,
    ).select_related("loan_application"):
        if tenant_localdate(e.transaction_date) >= e.loan_application.written_off_on:
            recovered[e.loan_application_id] += _d(e.amount)
    rows = [{
        "written_off_on": l.written_off_on, "member_name": l.applicant.full_name,
        "phone": l.applicant.phone_number,
        "application_ref": l.application_ref, "product": l.loan_product.name if l.loan_product_id else "",
        "officer": f"{l.assigned_officer.first_name} {l.assigned_officer.last_name}" if l.assigned_officer_id else "",
        "principal": _d(l.principal_amount), "written_off": _d(l.written_off_amount),
        "recovered": recovered[l.id], "still_owed": _d(l.outstanding_balance) if l.loan_status == l.LoanStatus.WRITTEN_OFF else ZERO,
        "status": l.get_loan_status_display(),
    } for l in loans]
    return {
        "title": "Written-Off Loans", "subtitle": f"Written off {_subtitle(start, end)} · {len(rows)} loans",
        "columns": [
            C("written_off_on", "Written Off", "date"), C("member_name", "Borrower"), C("phone", "Phone"),
            C("application_ref", "Loan Ref"),
            C("product", "Product"), C("officer", "Officer"), C("principal", "Principal", "money"),
            C("written_off", "Amount Written Off", "money"), C("recovered", "Recovered Since", "money"),
            C("still_owed", "Still Owed", "money"), C("status", "Status"),
        ],
        "rows": rows, "totals": _sum(rows, ["principal", "written_off", "recovered", "still_owed"]),
    }


def sold_collateral_report(request, start, end):
    """Collateral sold after default in the period: price, costs, what went to the loan, surplus and shortfall."""
    from loans.models import LoanCollateral
    loans = _loans(request)
    items = (LoanCollateral.objects.filter(loan__in=loans, custody=LoanCollateral.Custody.SOLD,
                                           sold_on__gte=start, sold_on__lte=end)
             .select_related("loan__applicant__tenant_user", "loan__loan_product").order_by("sold_on"))
    rows = []
    for c in items:
        net = _d(c.sale_price) - _d(c.sale_costs)
        rows.append({
            "sold_on": c.sold_on, "item": c.name, "type": c.get_type_display(),
            "member_name": c.loan.applicant.full_name, "application_ref": c.loan.application_ref,
            "valuation": _d(c.valuation), "sale_price": _d(c.sale_price), "sale_costs": _d(c.sale_costs),
            "net": net, "applied": _d(c.sale_applied), "surplus": _d(c.sale_surplus),
            "written_off": _d(c.sale_shortfall_written_off), "buyer": c.buyer_name,
            "loan_status": c.loan.get_loan_status_display(),
        })
    return {
        "title": "Sold Collateral", "subtitle": f"Sold {_subtitle(start, end)} · {len(rows)} items",
        "columns": [
            C("sold_on", "Sold", "date"), C("item", "Item"), C("type", "Type"), C("member_name", "Borrower"),
            C("application_ref", "Loan Ref"), C("valuation", "Valuation", "money"),
            C("sale_price", "Sale Price", "money"), C("sale_costs", "Costs", "money"), C("net", "Net", "money"),
            C("applied", "Applied to Loan", "money"), C("surplus", "Surplus to Client", "money"),
            C("written_off", "Shortfall Written Off", "money"), C("buyer", "Buyer"), C("loan_status", "Loan Status"),
        ],
        "rows": rows,
        "totals": _sum(rows, ["valuation", "sale_price", "sale_costs", "net", "applied", "surplus", "written_off"]),
    }


def branch_performance_report(request, start, end):
    """
    Branches side by side — always across every branch the caller may see,
    regardless of the navbar branch switcher (a branch manager gets their own
    row only). Records with no branch count towards the Main Branch.
    """
    from branch.models import Branch
    from branch.utils import get_or_create_main_branch
    from expenses.models import Expense
    from finance.models.accounting import Account, JournalLine
    from finance.services.accounting_service import is_enabled as books_enabled
    from lendpoint.common.scoping import scope_to_branch

    me = request.user.tenant_profile
    today = tenant_localdate()
    main = get_or_create_main_branch()
    branches = list(scope_to_branch(Branch.objects.all(), me, "id", None))
    branches.sort(key=lambda b: (b.id != main.id, b.name))

    def by_branch(qs, branch_field, **agg):
        """{branch id (None → Main): {agg values}} for a role-scoped queryset."""
        out = defaultdict(lambda: defaultdict(lambda: ZERO))
        for r in qs.values(branch_field).annotate(**agg):
            bucket = out[r[branch_field] or main.id]
            for k in agg:
                bucket[k] += r[k] or 0
        return out

    from django.db.models import Exists, OuterRef

    loans = scope_to_branch(LoanApplication.objects.all(), me, "branch", None)
    members = scope_to_branch(Member.objects.all(), me, "tenant_user__branch", None)
    # A new loan is the borrower's first released loan; a top-up is a loan that
    # replaced an open one (a top-up, or a rollover).
    ever_released = EVER_DISBURSED + [LoanApplication.LoanStatus.WRITTEN_OFF]
    earlier = LoanApplication.objects.filter(
        applicant_id=OuterRef("applicant_id"), loan_status__in=ever_released,
        disbursement_date__lt=OuterRef("disbursement_date"),
    )
    clients = by_branch(members, "tenant_user__branch",
                        total=Count("id"), new=Count("id", filter=Q(created_at__date__gte=start, created_at__date__lte=end)))
    released = by_branch(
        loans.filter(loan_status__in=EVER_DISBURSED, disbursement_date__date__gte=start, disbursement_date__date__lte=end)
        .annotate(repeat=Exists(earlier)),
        "branch", n=Count("id"), principal=Sum("principal_amount"), interest=Sum("loan_yield"),
        fees=Sum("processing_fee"), legal=Sum("legal_fee"),
        new=Count("id", filter=Q(repeat=False, rolled_over_from__isnull=True, topup_of__isnull=True)),
        topups=Count("id", filter=Q(rolled_over_from__isnull=False) | Q(topup_of__isnull=False)),
    )
    # Expected: instalments (+ penalties) falling due in the period, and how much of them is paid.
    expected = by_branch(
        scope_to_branch(LoanRepaymentSchedule.objects.filter(
            due_date__gte=start, due_date__lte=end, loan__loan_status__in=ever_released,
        ), me, "loan__branch", None),
        "loan__branch", due=Sum(F("amount_due") + F("penalty_amount")), paid=Sum("amount_paid"),
    )
    open_loans = by_branch(loans.filter(loan_status__in=OPEN), "branch", n=Count("id"), outstanding=Sum("outstanding_balance"))
    collected = by_branch(
        scope_to_branch(GeneralLedger.objects.filter(
            transaction_type__in=REPAYMENT_TYPES, entry_type=GeneralLedger.EntryType.CREDIT,
            transaction_date__date__gte=start, transaction_date__date__lte=end,
        ), me, "loan_application__branch", None),
        "loan_application__branch", total=Sum("amount"),
    )
    late_ids = [
        r["loan_id"] for r in LoanRepaymentSchedule.objects.filter(
            is_paid=False, due_date__lt=today - timedelta(days=30), loan__in=loans.filter(loan_status__in=OPEN),
        ).values("loan_id").distinct()
    ]
    par30 = by_branch(loans.filter(id__in=late_ids), "branch", amount=Sum("outstanding_balance"))
    expenses = by_branch(
        scope_to_branch(Expense.objects.filter(approved=True, incurred_on__gte=start, incurred_on__lte=end),
                        me, "branch", None),
        "branch", total=Sum("amount"),
    )
    if books_enabled():
        # Income actually booked in the period (cash basis), per branch.
        income_lines = scope_to_branch(
            JournalLine.objects.filter(account__type=Account.Type.INCOME,
                                       entry__date__gte=start, entry__date__lte=end), me, "branch", None)
        # Split by kind: interest, fees, penalties (other income goes in the total only).
        income_parts = defaultdict(lambda: defaultdict(lambda: ZERO))
        for r in income_lines.values("branch", "account__code").annotate(c=Sum("credit"), d=Sum("debit")):
            bucket = income_parts[r["branch"] or main.id]
            amount = _d(r["c"]) - _d(r["d"])
            bucket[INCOME_KINDS.get(r["account__code"], "other")] += amount
            bucket["total"] += amount
        income_basis = "income booked in the books"
    else:
        income_parts = defaultdict(lambda: defaultdict(lambda: ZERO))
        for k, v in released.items():
            income_parts[k]["interest"] = _d(v["interest"])
            income_parts[k]["fees"] = _d(v["fees"]) + _d(v["legal"])
            income_parts[k]["total"] = income_parts[k]["interest"] + income_parts[k]["fees"]
        income_basis = "interest + fees on loans released"
    with_penalties = books_enabled()

    rows = []
    for b in branches:
        outstanding = _d(open_loans[b.id]["outstanding"])
        parts = income_parts[b.id]
        inc, exp = _d(parts["total"]), _d(expenses[b.id]["total"])
        rows.append({
            "branch": b.name + (" (Main)" if b.id == main.id else "") + ("" if b.is_active else " (inactive)"),
            "clients": int(clients[b.id]["total"]), "new_clients": int(clients[b.id]["new"]),
            "loans_released": int(released[b.id]["n"]), "new_loans": int(released[b.id]["new"]),
            "topups": int(released[b.id]["topups"]), "principal": _d(released[b.id]["principal"]),
            "expected": _d(expected[b.id]["due"]), "expected_paid": _d(expected[b.id]["paid"]),
            "collection_rate": _pct(_d(expected[b.id]["paid"]), _d(expected[b.id]["due"])),
            "collected": _d(collected[b.id]["total"]),
            "open_loans": int(open_loans[b.id]["n"]), "outstanding": outstanding,
            "par30_pct": _pct(_d(par30[b.id]["amount"]), outstanding),
            "interest_income": _d(parts["interest"]), "fee_income": _d(parts["fees"]),
            "penalty_income": _d(parts["penalties"]),
            "income": inc, "expenses": exp, "net": inc - exp,
        })
    totals = _sum(rows, ["principal", "expected", "expected_paid", "collected", "outstanding",
                         "interest_income", "fee_income", "penalty_income", "income", "expenses", "net"])
    totals.update({k: sum(r[k] for r in rows)
                   for k in ("clients", "new_clients", "loans_released", "new_loans", "topups", "open_loans")})
    totals["collection_rate"] = _pct(totals["expected_paid"], totals["expected"])
    total_par = sum((_d(par30[b.id]["amount"]) for b in branches), ZERO)
    totals["par30_pct"] = _pct(total_par, totals["outstanding"])
    return {
        "title": "Branch Performance",
        "subtitle": (f"{_subtitle(start, end)} · expected = instalments due in the period · "
                     f"income = {income_basis} · outstanding and PAR as at {today:%d %b %Y}"),
        "columns": [
            C("branch", "Branch"), C("clients", "Clients", "int"), C("new_clients", "New Clients", "int"),
            C("loans_released", "Loans Disbursed", "int"), C("new_loans", "New Loans", "int"),
            C("topups", "Top-ups / Rollovers", "int"), C("principal", "Amount Disbursed", "money"),
            C("expected", "Expected", "money"), C("expected_paid", "Paid of Expected", "money"),
            C("collection_rate", "Collection Rate", "pct", ("expected_paid", "expected")),
            C("collected", "Collected", "money"), C("open_loans", "Open Loans", "int"),
            C("outstanding", "Outstanding", "money"), C("par30_pct", "PAR30 %", "pct"),
            C("interest_income", "Interest Income", "money"), C("fee_income", "Fee Income", "money"),
            *([C("penalty_income", "Penalty Income", "money")] if with_penalties else []),
            C("income", "Total Income", "money"), C("expenses", "Expenses", "money"), C("net", "Net", "money"),
        ],
        "rows": rows, "totals": totals,
        "summary": {"cards": [
            {"label": "Expected", "value": totals["expected"], "type": "money"},
            {"label": "Collected", "value": totals["collected"], "type": "money"},
            {"label": "Collection rate", "value": totals["collection_rate"], "type": "pct"},
            {"label": "Loans disbursed", "value": totals["loans_released"], "type": "int"},
            {"label": "New loans", "value": totals["new_loans"], "type": "int"},
            {"label": "Income", "value": totals["income"], "type": "money"},
        ]},
    }


def daily_report(request, start, end):
    return _periodic(request, start, end, TruncDay, "%a %d %b %Y", "Daily Report")


def monthly_report(request, start, end):
    return _periodic(request, start, end, TruncMonth, "%B %Y", "Monthly Report")


# ── CBK regulatory reports ────────────────────────────────────────────────────
# Classes, day bands and provision rates come from the organisation's settings
# (loans.services.loan_classification; CBK/PG/04 by default).


def cbk_classification_report(request, start, end):
    """
    Open loans by risk class with the minimum provision for each (as at today) —
    laid out like return CBK/PR4-1 lines 1-6: accounts, % of accounts, customers,
    amount, provisions required.
    """
    from loans.services.loan_classification import classify, get_bands, provision as provision_for
    bands = get_bands()
    today = tenant_localdate()
    late = _days_overdue_by_loan(request, today)
    buckets = {b.label: {"loans": 0, "borrowers": set(), "outstanding": ZERO} for b in bands}
    total, accounts = ZERO, 0
    for loan_id, member_id, balance in _loans(request).filter(loan_status__in=OPEN).values_list(
        "id", "applicant_id", "outstanding_balance",
    ):
        band = classify(late.get(loan_id, 0), bands)
        balance = _d(balance)
        total += balance
        accounts += 1
        b = buckets[band.label]
        b["loans"] += 1
        b["borrowers"].add(member_id)
        b["outstanding"] += balance
    rows = []
    for band in bands:
        b = buckets[band.label]
        rows.append({
            "classification": band.label, "npl": "Yes" if band.non_performing else "No",
            "days": band.days_label,
            "loans": b["loans"], "loans_pct": _pct(b["loans"], accounts), "borrowers": len(b["borrowers"]),
            "outstanding": b["outstanding"], "pct": _pct(b["outstanding"], total), "rate": band.rate,
            "provision": provision_for(b["outstanding"], band), "_npl": band.non_performing,
        })
    npl = sum((r["outstanding"] for r in rows if r["_npl"]), ZERO)
    for r in rows:
        del r["_npl"]
    provision = sum((r["provision"] for r in rows), ZERO)
    return {
        "title": "CBK Loan Classification & Provisioning",
        "subtitle": f"As at {today:%d %b %Y} · by days in arrears · NPL ratio {_pct(npl, total)}% "
                    "· provisions on gross balances (before security and interest in suspense)",
        "columns": [
            C("classification", "Classification"), C("days", "Days in Arrears"), C("npl", "Non-performing"),
            C("loans", "No. of Accounts", "int"), C("loans_pct", "% of Accounts", "pct"),
            C("borrowers", "No. of Customers", "int"), C("outstanding", "Amount", "money"),
            C("pct", "% of Amount", "pct"), C("rate", "Provision Rate", "pct"),
            C("provision", "Provision Required", "money"),
        ],
        "rows": rows,
        "totals": {
            "loans": accounts, "loans_pct": Decimal("100.00") if accounts else ZERO,
            "borrowers": sum(r["borrowers"] for r in rows),
            "outstanding": total, "pct": Decimal("100.00") if total else ZERO, "provision": provision,
        },
        "summary": {"cards": [
            {"label": "Gross loan portfolio", "value": total, "type": "money"},
            {"label": "Non-performing loans", "value": npl, "type": "money"},
            {"label": "NPL ratio", "value": _pct(npl, total), "type": "pct"},
            {"label": "Provision required", "value": provision, "type": "money"},
        ]},
    }


def cbk_loan_register_report(request, start, end):
    """Every open loan with borrower identity and its CBK classification (as at today)."""
    from loans.services.loan_classification import classify, get_bands, provision as provision_for
    bands = get_bands()
    today = tenant_localdate()
    late = _days_overdue_by_loan(request, today)
    qs = _loans(request).filter(loan_status__in=OPEN).select_related(
        "applicant__tenant_user", "loan_product", "branch",
    ).order_by("disbursement_date", "id")
    rows = []
    for l in qs:
        m = l.applicant
        days = late.get(l.id, 0)
        band = classify(days, bands)
        balance = _d(l.outstanding_balance)
        rows.append({
            "application_ref": l.application_ref, "member_name": m.full_name, "id_number": m.id_number or "",
            "gender": m.get_gender_display() if m.gender else "", "phone": m.phone_number,
            "county": m.county or "", "product": l.loan_product.name if l.loan_product_id else "",
            "branch": l.branch.name if l.branch_id else "",
            "disbursed": tenant_localdate(l.disbursement_date) if l.disbursement_date else None,
            "due_date": l.due_date, "principal": _d(l.principal_amount), "outstanding": balance,
            "days": days, "classification": band.label, "provision": provision_for(balance, band),
        })
    return {
        "title": "CBK Loan Register", "subtitle": f"Open loans as at {today:%d %b %Y} · {len(rows)} loans",
        "columns": [
            C("application_ref", "Loan Ref"), C("member_name", "Borrower"), C("id_number", "ID Number"),
            C("gender", "Gender"), C("phone", "Phone"), C("county", "County"), C("product", "Product"),
            C("branch", "Branch"), C("disbursed", "Disbursed", "date"), C("due_date", "Maturity", "date"),
            C("principal", "Principal", "money"), C("outstanding", "Outstanding", "money"),
            C("days", "Days in Arrears", "int"), C("classification", "Classification"),
            C("provision", "Provision", "money"),
        ],
        "rows": rows, "totals": _sum(rows, ["principal", "outstanding", "provision"]),
    }


def cbk_summary_report(request, start, end):
    """Period activity plus today's portfolio figures, laid out like a regulatory return."""
    today = tenant_localdate()
    disbursed = _disbursed_in(request, start, end).select_related("applicant")
    by_gender = defaultdict(lambda: [0, ZERO])
    for l in disbursed:
        g = l.applicant.get_gender_display() if l.applicant.gender else "Not recorded"
        by_gender[g][0] += 1
        by_gender[g][1] += _d(l.principal_amount)
    disb_count = sum(v[0] for v in by_gender.values())
    disb_amount = sum((v[1] for v in by_gender.values()), ZERO)
    charged = disbursed.aggregate(f=Sum("processing_fee"), i=Sum("loan_yield"))

    collected = _collections(request, start, end).aggregate(n=Count("id"), t=Sum("amount"))

    firsts = (
        _loans(request).filter(disbursement_date__isnull=False)
        .values("applicant_id").annotate(first=Min("disbursement_date"))
    )
    new_borrowers = sum(1 for r in firsts if start <= tenant_localdate(r["first"]) <= end)

    open_loans = _loans(request).filter(loan_status__in=OPEN)
    open_agg = open_loans.aggregate(n=Count("id"), b=Count("applicant_id", distinct=True), t=Sum("outstanding_balance"))
    portfolio = _d(open_agg["t"])
    from loans.services.loan_classification import classify, get_bands
    bands = get_bands()
    late = _days_overdue_by_loan(request, today)
    npl_n, npl_t = 0, ZERO
    for loan_id, bal in open_loans.values_list("id", "outstanding_balance"):
        if classify(late.get(loan_id, 0), bands).non_performing:
            npl_n += 1
            npl_t += _d(bal)

    written = _loans(request).filter(written_off_on__gte=start, written_off_on__lte=end).aggregate(
        n=Count("id"), t=Sum("written_off_amount"),
    )

    period, now = "In period", f"As at {today:%d %b %Y}"
    rows = [{"section": period, "metric": "Loans disbursed", "count": disb_count, "amount": disb_amount}]
    for g in sorted(by_gender):
        rows.append({"section": period, "metric": f"Loans disbursed: {g.lower()} borrowers",
                     "count": by_gender[g][0], "amount": by_gender[g][1]})
    rows += [
        {"section": period, "metric": "New borrowers (first loan)", "count": new_borrowers, "amount": None},
        {"section": period, "metric": "Interest charged on loans disbursed", "count": None, "amount": _d(charged["i"])},
        {"section": period, "metric": "Processing fees charged", "count": None, "amount": _d(charged["f"])},
        {"section": period, "metric": "Repayments received", "count": collected["n"] or 0, "amount": _d(collected["t"])},
        {"section": period, "metric": "Loans written off", "count": written["n"] or 0, "amount": _d(written["t"])},
        {"section": now, "metric": "Open loans (gross portfolio)", "count": open_agg["n"] or 0, "amount": portfolio},
        {"section": now, "metric": "Active borrowers", "count": open_agg["b"] or 0, "amount": None},
        {"section": now, "metric": "Non-performing loans", "count": npl_n, "amount": npl_t},
    ]
    return {
        "title": "CBK Return Summary",
        "subtitle": f"{_subtitle(start, end)} · NPL ratio {_pct(npl_t, portfolio)}% as at {today:%d %b %Y}",
        "columns": [C("section", "Period"), C("metric", "Item"), C("count", "Number", "int"),
                    C("amount", "Amount", "money")],
        "rows": rows,
    }


# ── Operations reports (arrears, collection rate, M-Pesa, inactive) ──────────

def _officer_names(ids):
    return {u.id: f"{u.first_name} {u.last_name}".strip()
            for u in TenantUser.objects.filter(id__in=[i for i in ids if i])}


def _branch_names(ids):
    from branch.models import Branch
    return dict(Branch.objects.filter(id__in=[i for i in ids if i]).values_list("id", "name"))


def _officer_of(loan):
    o = loan.assigned_officer if loan.assigned_officer_id else None
    return f"{o.first_name} {o.last_name}".strip() if o else ""


def _int_param(request, key, default):
    value = (request.query_params.get(key) or "").strip()
    return int(value) if value.isdigit() else default


def _last_repayment_by(field, **filters):
    """{field value: date of the latest repayment} over the ledger."""
    qs = GeneralLedger.objects.filter(
        transaction_type__in=REPAYMENT_TYPES, entry_type=GeneralLedger.EntryType.CREDIT, **filters,
    ).values(field).annotate(last=Max("transaction_date"))
    return {r[field]: tenant_localdate(r["last"]) for r in qs if r["last"]}


def _loan_mix(loan):
    """
    (principal share, interest share) of the loan's repayable total. Schedule
    rows only store their principal/interest split while the books are on;
    for rows without one, splitting the instalment in the loan's own
    proportions is exact for flat-rate loans and close for the rest.
    """
    p, i = _d(loan.principal_amount), _d(loan.loan_yield)
    whole = max(_d(loan.total_repayment), p + i)
    return (p / whole, i / whole) if whole else (Decimal("1"), ZERO)


def _with_split(row, mix):
    """The row, or a stand-in carrying a principal/interest/fee split derived from `mix`."""
    if row.principal_due is not None or row.row_type not in (
            LoanRepaymentSchedule.RowType.INSTALLMENT, LoanRepaymentSchedule.RowType.SETTLEMENT):
        return row
    from types import SimpleNamespace
    amount = _d(row.amount_due)
    principal, interest = _d(amount * mix[0]), _d(amount * mix[1])
    return SimpleNamespace(
        principal_due=principal, interest_due=interest, fee_due=amount - principal - interest,
        penalty_amount=row.penalty_amount, amount_paid=row.amount_paid, amount_due=row.amount_due,
    )


def _loan_positions(request, today, missed_only=True):
    """
    {loan id: schedule figures as at today} for open loans — the oldest
    missed instalment, arrears, what has fallen due and been paid, instalment
    counts. Only loans with a missed instalment unless missed_only=False.
    """
    sched = _officer_filter(
        scope_request(LoanRepaymentSchedule.objects.filter(loan__loan_status__in=OPEN), request, **SCHEDULE_LOOKUPS),
        request, "loan__assigned_officer_id",
    )
    to_date, missed = Q(due_date__lte=today), Q(due_date__lt=today, is_paid=False)
    qs = sched.values("loan_id").annotate(
        oldest_missed=Min("due_date", filter=missed),
        arrears=Sum(BALANCE_REMAINING_EXPR, filter=missed),
        principal_to_date=Sum("principal_due", filter=to_date),
        interest_to_date=Sum("interest_due", filter=to_date),
        # Instalments with no stored split — divided by the loan's mix afterwards.
        unsplit_due=Sum("amount_due", filter=to_date & Q(principal_due__isnull=True) & Q(
            row_type__in=[LoanRepaymentSchedule.RowType.INSTALLMENT, LoanRepaymentSchedule.RowType.SETTLEMENT])),
        total_due=Sum(F("amount_due") + F("penalty_amount"), filter=to_date),
        total_paid=Sum("amount_paid"),
        installments=Count("id", filter=Q(row_type=LoanRepaymentSchedule.RowType.INSTALLMENT)),
        elapsed=Count("id", filter=to_date & Q(row_type=LoanRepaymentSchedule.RowType.INSTALLMENT)),
        next_due=Min("due_date", filter=Q(is_paid=False, due_date__gte=today)),
    )
    if missed_only:
        qs = qs.filter(oldest_missed__isnull=False)
    return {r["loan_id"]: r for r in qs}


def arrears_report(request, start, end):
    """
    Every open loan with a missed instalment, as at today. Days overdue count
    from the oldest unpaid instalment (as PAR does), so a weekly loan shows up
    the day after a missed week — not only once it is past its final date.
    """
    from loans.api.views.loan_reports import _par_bucket

    today = tenant_localdate()
    from settings.utils import counts_due_date, days_past_due
    inclusive = counts_due_date()
    per_loan = _loan_positions(request, today)
    last_paid = _last_repayment_by("loan_application_id", loan_application_id__in=list(per_loan))
    loans = LoanApplication.objects.filter(id__in=list(per_loan)).select_related(
        "applicant__tenant_user", "loan_product", "assigned_officer", "branch",
    )
    rows = []
    for l in loans:
        s, m = per_loan[l.id], l.applicant
        days = days_past_due(s["oldest_missed"], today, inclusive)
        share = _loan_mix(l)
        unsplit = _d(s["unsplit_due"])
        rows.append({
            "member_name": m.full_name, "phone": m.phone_number, "id_number": m.id_number or "",
            "branch": l.branch.name if l.branch_id else "", "officer": _officer_of(l),
            "product": l.loan_product.name if l.loan_product_id else "", "application_ref": l.application_ref,
            "principal": _d(l.principal_amount),
            "principal_due": _d(s["principal_to_date"]) + _d(unsplit * share[0]),
            "interest_due": _d(s["interest_to_date"]) + _d(unsplit * share[1]), "total_loan": _d(l.total_repayment),
            "arrears": _d(s["arrears"]), "total_due": _d(s["total_due"]), "total_paid": _d(s["total_paid"]),
            "outstanding": _d(l.outstanding_balance), "penalty": _d(l.loan_penalty),
            "days_overdue": days, "installments": s["installments"], "elapsed": s["elapsed"],
            "start": tenant_localdate(l.disbursement_date) if l.disbursement_date else None,
            "end": l.due_date, "next_due": s["next_due"], "last_payment": last_paid.get(l.id),
            "par_bucket": _par_bucket(days),
        })
    rows.sort(key=lambda r: (-r["days_overdue"], r["member_name"]))
    totals = _sum(rows, ["principal", "principal_due", "interest_due", "total_loan", "arrears", "total_due",
                         "total_paid", "outstanding", "penalty"])
    over30 = [r for r in rows if r["days_overdue"] > 30]
    return {
        "title": "Loan Arrears", "subtitle": f"As at {today:%d %b %Y} · {len(rows)} loans with a missed instalment",
        "columns": [
            C("member_name", "Customer Name"), C("phone", "Phone Number"), C("id_number", "ID Number"),
            C("branch", "Branch"), C("officer", "Loan Officer"), C("product", "Loan Product"),
            C("application_ref", "Loan Ref"), C("principal", "Disbursed Amount", "money"),
            C("principal_due", "Principal Due", "money"), C("interest_due", "Interest Due", "money"),
            C("total_loan", "Total Loan Amount", "money"), C("arrears", "Arrears Amount", "money"),
            C("total_due", "Total Due", "money"), C("total_paid", "Total Paid", "money"),
            C("outstanding", "Outstanding Balance", "money"), C("penalty", "Penalty", "money"),
            C("days_overdue", "Overdue Days", "int"), C("installments", "No. of Instalments", "int"),
            C("elapsed", "Elapsed Schedules", "int"), C("start", "Loan Start Date", "date"),
            C("end", "Loan End Date", "date"), C("next_due", "Next Payment Date", "date"),
            C("last_payment", "Last Payment", "date"), C("par_bucket", "PAR Bucket"),
        ],
        "rows": rows, "totals": totals,
        "summary": {"cards": [
            {"label": "Loans in arrears", "value": len(rows), "type": "int"},
            {"label": "Total arrears", "value": totals["arrears"], "type": "money"},
            {"label": "Outstanding on these loans", "value": totals["outstanding"], "type": "money"},
            {"label": "Over 30 days", "value": len(over30), "type": "int"},
        ]},
    }


def collection_rate_report(request, start, end):
    """Per officer: what fell due in the period (instalments + penalties) and how much of it is paid."""
    sched = _officer_filter(
        scope_request(LoanRepaymentSchedule.objects.filter(
            due_date__gte=start, due_date__lte=end,
            loan__loan_status__in=EVER_DISBURSED + [LoanApplication.LoanStatus.WRITTEN_OFF],
        ), request, **SCHEDULE_LOOKUPS),
        request, "loan__assigned_officer_id",
    )
    groups = list(sched.values("loan__assigned_officer_id", "loan__branch_id").annotate(
        loans=Count("loan_id", distinct=True), due=Sum(F("amount_due") + F("penalty_amount")), paid=Sum("amount_paid"),
    ))
    officers = _officer_names(g["loan__assigned_officer_id"] for g in groups)
    branches = _branch_names(g["loan__branch_id"] for g in groups)
    rows = []
    for g in groups:
        due, paid = _d(g["due"]), _d(g["paid"])
        rows.append({
            "officer": officers.get(g["loan__assigned_officer_id"]) or "Unassigned",
            "branch": branches.get(g["loan__branch_id"], ""), "loans": g["loans"],
            "due": due, "paid": paid, "balance": due - paid, "rate": _pct(paid, due),
        })
    rows.sort(key=lambda r: (r["branch"], r["officer"]))
    totals = _sum(rows, ["due", "paid", "balance"])
    totals.update({"loans": sum(r["loans"] for r in rows), "rate": _pct(totals["paid"], totals["due"])})
    return {
        "title": "Collection Rate",
        "subtitle": f"Instalments due {_subtitle(start, end)} · paid as at {tenant_localdate():%d %b %Y}",
        "columns": [
            C("officer", "Loan Officer"), C("branch", "Branch"), C("loans", "Loans Due", "int"),
            C("paid", "Amount Paid", "money"), C("due", "Amount Due", "money"),
            C("balance", "Unpaid", "money"), C("rate", "Collection Rate", "pct"),
        ],
        "rows": rows, "totals": totals,
        "summary": {"cards": [
            {"label": "Amount due", "value": totals["due"], "type": "money"},
            {"label": "Amount paid", "value": totals["paid"], "type": "money"},
            {"label": "Collection rate", "value": totals["rate"], "type": "pct"},
        ]},
    }


PAYMENT_CHANNELS = [("mtn", "MTN Mobile Money"), ("airtel", "Airtel Money"), ("bank", "Bank"), ("cash", "Cash"),
                    ("other", "Other")]
_CHANNEL_LABEL = dict(PAYMENT_CHANNELS)
_MANUAL_CHANNEL = {"MPESA": "mtn", "AIRTEL": "airtel", "BANK": "bank", "CASH": "cash", "": "cash"}
_OTHER_SOURCE = {"SAVINGS": "Group savings", "PAYROLL": "Payroll deduction", "bulk_import": "Imported",
                 "suspense_allocation": "From unmatched payments", "wallet_apply": "Client balance",
                 "reconciliation": "Reconciliation"}


@lru_cache(maxsize=256)
def _integration_channel_for(schema, origin):
    from finance.services.accounting_service import AIRTEL, MPESA, _bank_connection_for
    conn = _bank_connection_for(origin)
    cls = conn.provider_class if conn else None
    account = getattr(cls, "ledger_account", "") if cls else ""
    # A connection's provider never changes, so this is safe to keep per schema.
    if account == MPESA:
        return "mtn", f"{cls.short_name} API"
    if account == AIRTEL:
        return "airtel", f"{cls.short_name} API"
    return "bank", "Bank integration"


def _integration_channel(origin):
    from django.db import connection
    return _integration_channel_for(connection.schema_name, origin)


def _payment_channel(entry):
    """
    (channel key, detail) for one repayment: how the money came in. Follows
    the books (accounting_service.cash_account_for): staff-recorded payments
    by the method picked ("… via AIRTEL"), automatic mobile-money callbacks as
    the main mobile-money account, bank integrations as bank.
    """
    from finance.services.accounting_service import manual_method
    origin = entry.ledger_origin or ""
    if origin.startswith("bank:"):
        return _integration_channel(origin)
    if origin.startswith("kopokopo") or any(k in origin for k in ("mpesa", "stk", "ussd")):
        return "mtn", "Automatic"
    if origin in ("manual_repayment", "manual"):
        method = manual_method(entry)
        if method in _MANUAL_CHANNEL:
            return _MANUAL_CHANNEL[method], "Recorded by staff"
        return "other", _OTHER_SOURCE.get(method, method.title())
    if origin.startswith("wallet_apply"):
        return "other", "Client balance"
    return "other", _OTHER_SOURCE.get(origin, origin.replace("_", " ").capitalize() or "Unknown")


def repayments_by_method_report(request, start, end):
    """Every repayment received in the period, by how it was paid: MTN, Airtel, bank, cash or other."""
    from django.utils import timezone

    method = (request.query_params.get("method") or "").strip().lower()
    if method not in _CHANNEL_LABEL:
        method = ""
    qs = _collections(request, start, end).select_related(
        "member__tenant_user", "loan_application__branch", "loan_application__assigned_officer",
    ).order_by("-transaction_date")

    rows = []
    for e in qs:
        channel, detail = _payment_channel(e)
        if method and channel != method:
            continue
        loan = e.loan_application
        when = timezone.localtime(e.transaction_date) if e.transaction_date else None
        rows.append({
            "date": when.date() if when else None, "time": when.strftime("%H:%M") if when else "",
            "member_name": e.member.full_name if e.member else "",
            "phone": e.member.phone_number if e.member else "",
            "application_ref": loan.application_ref if loan else "",
            "channel": _CHANNEL_LABEL[channel], "detail": detail,
            "receipt": e.mpesa_receipt or e.reference or "",
            "amount": _d(e.amount),
            "branch": loan.branch.name if loan and loan.branch_id else "",
            "officer": _officer_of(loan) if loan else "",
        })
    # Grouped by method (MTN, Airtel, Bank, Cash, Other), newest first within each.
    order = {label: i for i, (_, label) in enumerate(PAYMENT_CHANNELS)}
    rows.sort(key=lambda r: order[r["channel"]])
    totals = _sum(rows, ["amount"])
    by_channel = defaultdict(lambda: ZERO)
    for r in rows:
        by_channel[r["channel"]] += r["amount"]
    cards = [{"label": "Total received", "value": totals["amount"], "type": "money"}]
    cards += [{"label": label, "value": by_channel[label], "type": "money"}
              for key, label in PAYMENT_CHANNELS if (not method or key == method) and key != "other"]
    if not method and by_channel.get("Other"):
        cards.append({"label": "Other", "value": by_channel["Other"], "type": "money"})
    picked = f" · {_CHANNEL_LABEL[method]} only" if method else ""
    return {
        "title": "Repayments by Method",
        "subtitle": f"{_subtitle(start, end)} · {len(rows)} payments{picked}",
        "columns": [
            C("channel", "Paid By"), C("date", "Payment Date", "date"), C("time", "Time"),
            C("member_name", "Client"), C("phone", "Phone"), C("application_ref", "Loan"),
            C("receipt", "Receipt / Reference"), C("amount", "Amount", "money"), C("detail", "How Recorded"),
            C("branch", "Branch"), C("officer", "Loan Officer"),
        ],
        "rows": rows, "totals": totals, "group_by": ["channel"],
        "filters": [{"key": "method", "label": "Paid by", "type": "select", "value": method,
                     "options": [["", "All methods"], *[[k, v] for k, v in PAYMENT_CHANNELS]]}],
        "summary": {"cards": cards},
    }


def mpesa_repayments_report(request, start, end):
    """Every M-Pesa paybill payment received, and the loan it was posted to (or that it wasn't)."""
    from django.utils import timezone
    from finance.models.c2b_transactions import MpesaC2BTransaction

    qs = MpesaC2BTransaction.objects.filter(
        Q(trans_time__date__gte=start, trans_time__date__lte=end)
        | Q(trans_time__isnull=True, created_at__date__gte=start, created_at__date__lte=end),
    )
    # Staff limited to a branch/their own loans see the payments posted to those
    # loans; unmatched payments have no branch, so only unrestricted staff see them.
    qs = scope_request(qs, request, branch_lookup="ledger_entries__loan_application__branch",
                       officer_lookup="ledger_entries__loan_application__assigned_officer")
    qs = _officer_filter(qs, request, "ledger_entries__loan_application__assigned_officer_id").distinct()
    txs = list(qs)

    posted = defaultdict(list)
    for e in GeneralLedger.objects.filter(
        c2b_transaction__in=txs, transaction_type__in=REPAYMENT_TYPES, entry_type=GeneralLedger.EntryType.CREDIT,
    ).select_related("member__tenant_user", "loan_application__branch", "loan_application__assigned_officer"):
        posted[e.c2b_transaction_id].append(e)
    try:
        from finance.models.reconciliation import SuspenseItem
        in_suspense = set(SuspenseItem.objects.filter(
            c2b_transaction__in=txs, status__in=[SuspenseItem.Status.OPEN, SuspenseItem.Status.PENDING],
        ).values_list("c2b_transaction_id", flat=True))
    except (ImportError, AttributeError):
        in_suspense = set()

    rows = []
    for t in txs:
        when = timezone.localtime(t.trans_time or t.created_at)
        entries = posted.get(t.id, [])
        loan = next((e.loan_application for e in entries if e.loan_application_id), None)
        applied = sum((_d(e.amount) for e in entries), ZERO)
        if entries:
            posted_to = loan.application_ref if loan else "Client balance"
        elif t.id in in_suspense:
            posted_to = "In suspense"
        else:
            posted_to = "Not posted"
        rows.append({
            "date": when.date(), "time": when.strftime("%H:%M"),
            "payer": " ".join(p for p in (t.first_name, t.middle_name, t.last_name) if p),
            # Safaricom now sends a hashed MSISDN; show it only when it's a real number.
            "phone": t.msisdn if t.msisdn and len(t.msisdn) <= 15 else "",
            "account": t.bill_ref_number or "", "trans_id": t.trans_id or "", "amount": _d(t.trans_amount),
            "status": t.get_status_display(),
            "member_name": entries[0].member.full_name if entries else "",
            "posted_to": posted_to, "applied": applied,
            "branch": loan.branch.name if loan and loan.branch_id else "",
            "officer": _officer_of(loan) if loan else "",
        })
    rows.sort(key=lambda r: (r["date"], r["time"]), reverse=True)
    totals = _sum(rows, ["amount", "applied"])
    unposted = [r for r in rows if r["posted_to"] in ("In suspense", "Not posted")]
    return {
        "title": "Mobile Money Repayments", "subtitle": f"{_subtitle(start, end)} · {len(rows)} payments",
        "columns": [
            C("date", "Payment Date", "date"), C("time", "Time"), C("payer", "Customer Name"), C("phone", "Phone"),
            C("account", "Account Credited"), C("trans_id", "Trans ID"), C("amount", "Transaction Amount", "money"),
            C("status", "Status"), C("member_name", "Matched Client"), C("posted_to", "Posted To"),
            C("applied", "Applied", "money"), C("branch", "Branch"), C("officer", "Loan Officer"),
        ],
        "rows": rows, "totals": totals,
        "summary": {"cards": [
            {"label": "Payments", "value": len(rows), "type": "int"},
            {"label": "Total received", "value": totals["amount"], "type": "money"},
            {"label": "Posted to loans", "value": totals["applied"], "type": "money"},
            {"label": "Not posted", "value": sum((r["amount"] for r in unposted), ZERO), "type": "money"},
        ]},
    }


def _inactive(request, min_days):
    """
    Borrowers with no open loan, idle at least min_days as at today: their
    latest (closed) loan, how many loans they've had, last activity, idle days.
    """
    today = tenant_localdate()
    # Anyone with an open or written-off loan (under any officer) isn't a win-back.
    busy = set(LoanApplication.objects.filter(
        loan_status__in=OPEN + [LoanApplication.LoanStatus.WRITTEN_OFF],
    ).values_list("applicant_id", flat=True))
    latest, counts = {}, defaultdict(int)
    for l in (_loans(request).filter(loan_status=LoanApplication.LoanStatus.CLOSED)
              .exclude(applicant_id__in=busy)
              .select_related("applicant__tenant_user", "assigned_officer", "branch")
              .order_by("disbursement_date", "id")):
        latest[l.applicant_id] = l
        counts[l.applicant_id] += 1
    last_paid = _last_repayment_by("member_id", member_id__in=list(latest))
    out = []
    for member_id, l in latest.items():
        disbursed = tenant_localdate(l.disbursement_date) if l.disbursement_date else None
        dates = [d for d in (last_paid.get(member_id), disbursed) if d]
        if not dates:
            continue
        days = (today - max(dates)).days
        if days >= min_days:
            out.append({"loan": l, "loans": counts[member_id], "disbursed": disbursed,
                        "last_activity": max(dates), "days": days})
    return out


def inactive_customers_report(request, start, end):
    """
    Borrowers who have repaid and not borrowed again, as at today — a list to
    win back. Inactive days count from their last activity (last repayment or
    last loan, whichever is later). ?min_days= sets how long idle counts.
    """
    today = tenant_localdate()
    min_days = _int_param(request, "min_days", 30)
    rows = []
    for i in _inactive(request, min_days):
        l, m = i["loan"], i["loan"].applicant
        rows.append({
            "member_name": m.full_name, "phone": m.phone_number, "id_number": m.id_number or "",
            "branch": l.branch.name if l.branch_id else (m.branch.name if m.branch else ""),
            "officer": _officer_of(l), "loans": i["loans"], "last_loan": _d(l.principal_amount),
            "last_disbursed": i["disbursed"], "last_activity": i["last_activity"], "inactive_days": i["days"],
            "member_since": tenant_localdate(m.created_at) if getattr(m, "created_at", None) else None,
        })
    rows.sort(key=lambda r: (-r["inactive_days"], r["member_name"]))
    over90 = sum(1 for r in rows if r["inactive_days"] > 90)
    return {
        "title": "Inactive Customers",
        "subtitle": f"As at {today:%d %b %Y} · no open loan, idle {min_days}+ days · {len(rows)} customers",
        "columns": [
            C("member_name", "Customer Name"), C("phone", "Phone Number"), C("id_number", "ID Number"),
            C("branch", "Branch"), C("officer", "Loan Officer"), C("loans", "Loans Taken", "int"),
            C("last_loan", "Last Loan Amount", "money"), C("last_disbursed", "Last Disbursement", "date"),
            C("last_activity", "Last Activity", "date"), C("inactive_days", "Inactive Days", "int"),
            C("member_since", "Created Date", "date"),
        ],
        "rows": rows, "totals": None,
        "filters": [{"key": "min_days", "label": "Idle at least (days)", "type": "int", "value": min_days}],
        "summary": {"cards": [
            {"label": "Inactive customers", "value": len(rows), "type": "int"},
            {"label": f"Idle {min_days}–90 days" if min_days < 90 else "Idle 90 days or less",
             "value": len(rows) - over90, "type": "int"},
            {"label": "Idle over 90 days", "value": over90, "type": "int"},
        ]},
    }


# ── Grouped reports (disbursed per month, outstanding balance, income) ───────

def disbursed_summary_report(request, start, end):
    """
    Loans released per month, split by branch, with each month's subtotal —
    and split by kind: new (the borrower's first released loan), top-up (a
    loan that replaced an open one) and repeat (a returning borrower's next
    loan). The three add up to the total.
    """
    from django.db.models import Exists, OuterRef

    earlier = LoanApplication.objects.filter(
        applicant_id=OuterRef("applicant_id"),
        loan_status__in=EVER_DISBURSED + [LoanApplication.LoanStatus.WRITTEN_OFF],
        disbursement_date__lt=OuterRef("disbursement_date"),
    )
    is_new = Q(repeat=False, rolled_over_from__isnull=True, topup_of__isnull=True)   # disjoint: a top-up is never also new
    is_topup = Q(rolled_over_from__isnull=False) | Q(topup_of__isnull=False)
    is_repeat = Q(repeat=True, rolled_over_from__isnull=True, topup_of__isnull=True)
    qs = (_disbursed_in(request, start, end)
          .annotate(month=TruncMonth("disbursement_date"), repeat=Exists(earlier))
          .values("month", "branch_id")
          .annotate(n=Count("id"), principal=Sum("principal_amount"), interest=Sum("loan_yield"),
                    fees=Sum("processing_fee"), legal=Sum("legal_fee"),
                    new_n=Count("id", filter=is_new), new_amt=Sum("principal_amount", filter=is_new),
                    top_n=Count("id", filter=is_topup), top_amt=Sum("principal_amount", filter=is_topup),
                    rep_n=Count("id", filter=is_repeat), rep_amt=Sum("principal_amount", filter=is_repeat)))
    groups = list(qs)
    branches = _branch_names(g["branch_id"] for g in groups)
    rows = []
    for g in sorted(groups, key=lambda g: (g["month"], -(g["principal"] or 0))):
        month = g["month"].date() if hasattr(g["month"], "date") else g["month"]
        rows.append({
            "month": month.strftime("%B %Y"), "branch": branches.get(g["branch_id"], "") or "No branch",
            "new_loans": g["new_n"], "new_amount": _d(g["new_amt"]),
            "topups": g["top_n"], "topup_amount": _d(g["top_amt"]),
            "repeat_loans": g["rep_n"], "repeat_amount": _d(g["rep_amt"]),
            "loans": g["n"], "principal": _d(g["principal"]),
            "fees": _d(g["fees"]) + _d(g["legal"]), "interest": _d(g["interest"]),
        })
    money = ["new_amount", "topup_amount", "repeat_amount", "principal", "fees", "interest"]
    totals = _sum(rows, money)
    totals.update({k: sum(r[k] for r in rows) for k in ("new_loans", "topups", "repeat_loans", "loans")})
    return {
        "title": "Disbursed Loans Summary per Month",
        "subtitle": f"{_subtitle(start, end)} · {totals['loans']} loans",
        "columns": [
            C("month", "Month"), C("branch", "Branch"),
            C("new_loans", "New Loans", "int"), C("new_amount", "New Loans Amount", "money"),
            C("topups", "Top-ups", "int"), C("topup_amount", "Top-ups Amount", "money"),
            C("repeat_loans", "Repeat Loans", "int"), C("repeat_amount", "Repeat Loans Amount", "money"),
            C("loans", "Total Loans", "int"), C("principal", "Total Disbursed", "money"),
            C("fees", "Fees", "money"), C("interest", "Interest", "money"),
        ],
        "rows": rows, "totals": totals, "group_by": ["month"],
        "summary": {"cards": [
            {"label": "New loans", "value": totals["new_amount"], "type": "money"},
            {"label": "Top-ups", "value": totals["topup_amount"], "type": "money"},
            {"label": "Repeat loans", "value": totals["repeat_amount"], "type": "money"},
            {"label": "Total disbursed", "value": totals["principal"], "type": "money"},
        ]},
    }


def outstanding_balance_report(request, start, end):
    """
    Every open loan as at today, banded by branch and then loan officer, with
    each band's outstanding subtotal: instalment make-up, what has been paid
    (split principal / interest the way payments are applied), arrears, penalty.
    """
    from loans.services.settlement_service import _unpaid

    today = tenant_localdate()
    from settings.utils import counts_due_date, days_past_due
    inclusive = counts_due_date()
    loans = list(_loans(request).filter(loan_status__in=OPEN).select_related(
        "applicant__tenant_user", "loan_product", "assigned_officer", "branch",
    ))
    sched = defaultdict(list)
    for r in LoanRepaymentSchedule.objects.filter(loan__in=loans).order_by("installment_number"):
        sched[r.loan_id].append(r)

    rows = []
    for l in loans:
        m, mix = l.applicant, _loan_mix(l)
        raw = sched.get(l.id, [])
        items = [_with_split(r, mix) for r in raw]
        first = next((_with_split(r, mix) for r in raw if r.row_type == LoanRepaymentSchedule.RowType.INSTALLMENT), None)
        principal_paid = interest_paid = total_due = paid = arrears = penalty = ZERO
        oldest_missed = None
        for r, orig in zip(items, raw):
            left = _unpaid(r)
            principal_paid += _d(r.principal_due) - left["principal"]
            interest_paid += _d(r.interest_due) - left["interest"]
            total_due += _d(r.amount_due) + _d(r.penalty_amount)
            paid += _d(r.amount_paid)
            penalty += _d(r.penalty_amount)
            if not orig.is_paid and orig.due_date < today:
                arrears += orig.balance_remaining
                oldest_missed = min(oldest_missed or orig.due_date, orig.due_date)
        rows.append({
            "branch": l.branch.name if l.branch_id else "No branch", "officer": _officer_of(l) or "Unassigned",
            "member_name": m.full_name, "phone": m.phone_number, "id_number": m.id_number or "",
            "product": l.loan_product.name if l.loan_product_id else "", "application_ref": l.application_ref,
            "inst_principal": _d(first.principal_due) if first else ZERO,
            "inst_interest": _d(first.interest_due) if first else ZERO,
            "inst_amount": _d(first.amount_due) if first else ZERO,
            "installments": sum(1 for r in raw if r.row_type == LoanRepaymentSchedule.RowType.INSTALLMENT),
            "principal": _d(l.principal_amount), "interest": _d(l.loan_yield),
            "fees": _d(l.processing_fee) + _d(l.legal_fee),
            "principal_paid": principal_paid, "interest_paid": interest_paid,
            "total_due": total_due, "total_paid": paid, "pct_paid": _pct(paid, total_due),
            "arrears": arrears, "penalty": penalty, "outstanding": _d(l.outstanding_balance),
            "days_overdue": days_past_due(oldest_missed, today, inclusive) if oldest_missed else 0,
            "disbursed": tenant_localdate(l.disbursement_date) if l.disbursement_date else None,
            "end": l.due_date, "created": tenant_localdate(l.application_date) if l.application_date else None,
        })
    rows.sort(key=lambda r: (r["branch"] == "No branch", r["branch"], r["officer"] == "Unassigned",
                             r["officer"], r["member_name"]))
    keys = ["principal", "interest", "fees", "principal_paid", "interest_paid", "total_due", "total_paid",
            "arrears", "penalty", "outstanding"]
    totals = _sum(rows, keys)
    totals["pct_paid"] = _pct(totals["total_paid"], totals["total_due"])
    return {
        "title": "Outstanding Loan Balance",
        "subtitle": f"As at {today:%d %b %Y} · {len(rows)} open loans",
        "columns": [
            C("branch", "Branch"), C("officer", "Loan Officer"), C("member_name", "Customer Name"),
            C("phone", "Phone Number"), C("id_number", "ID Number"), C("product", "Loan Product"),
            C("application_ref", "Loan Ref"),
            C("inst_principal", "Principal per Instalment", "money", subtotal=False),
            C("inst_interest", "Interest per Instalment", "money", subtotal=False),
            C("inst_amount", "Instalment Amount", "money", subtotal=False),
            C("installments", "No. of Instalments", "int", subtotal=False),
            C("principal", "Principal", "money"), C("interest", "Interest", "money"), C("fees", "Fees", "money"),
            C("principal_paid", "Principal Paid", "money"), C("interest_paid", "Interest Paid", "money"),
            C("total_due", "Total Amount Due", "money"), C("total_paid", "Total Paid", "money"),
            C("pct_paid", "% Paid", "pct", ("total_paid", "total_due")), C("arrears", "Arrears", "money"),
            C("penalty", "Penalty", "money"), C("outstanding", "Outstanding Balance", "money"),
            C("days_overdue", "Overdue Days", "int", subtotal=False), C("disbursed", "Disbursement Date", "date"),
            C("end", "Loan End Date", "date"), C("created", "Created Date", "date"),
        ],
        "rows": rows, "totals": totals, "group_by": ["branch", "officer"],
    }


def _fee_names(loan):
    """
    [(charge name, share)] of the fees this loan's instalments carry — the
    processing / legal fee when repaid (not taken off the payout or paid
    upfront) and each named charge (e.g. "Risk sharing fee"). Shares split
    every instalment's fee part in the loan's own proportions. Loans whose
    fees came from another system without a breakdown → "Fees (imported)".
    """
    product = loan.loan_product
    parts = []
    for charge, label, amount in (("processing_fee", "Processing fee", loan.processing_fee),
                                  ("legal_fee", "Legal / chattel fee", loan.legal_fee)):
        amount = _d(amount)
        if amount > 0 and product is not None and not product.withholds(charge)                 and not product.charges_upfront(charge):
            parts.append((label, amount))
    for f in loan.extra_fees or []:
        amount = _d(f.get("amount"))
        if amount > 0 and not f.get("deduct"):
            parts.append(((f.get("name") or "Other charge").strip()[:60], amount))
    whole = sum((a for _, a in parts), ZERO)
    if not whole:
        return [("Fees (imported)" if loan.imported_from else "Other fees", Decimal("1"))]
    merged = defaultdict(lambda: ZERO)
    for name, a in parts:
        merged[name] += a
    return [(name, a / whole) for name, a in merged.items()]


def _penalty_name(row):
    """The penalty's own name: its penalty rule, else the organisation's default late penalty."""
    rule = getattr(row, "penalty_rule", None)
    if rule is not None:
        return rule.name
    if getattr(row, "row_type", "") == LoanRepaymentSchedule.RowType.PENALTY and row.description:
        return row.description.split(":")[0].strip()[:60] or "Penalty"
    return "Late payment penalty"


def _slug(name):
    import re
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "other"


def expected_income_report(request, start, end):
    """
    What the instalments falling due in the period should have brought in
    (interest, fees, penalties — and principal) against what has actually been
    paid on them, per loan product and branch: the income being lost. Works
    off the repayment schedule, so it needs no books; payments count the way
    they're applied (penalty → fee → interest → principal), and written-off
    loans stay in — their unpaid interest is exactly what was lost.
    """
    from loans.services.settlement_service import _unpaid

    sched = _officer_filter(
        scope_request(LoanRepaymentSchedule.objects.filter(
            due_date__gte=start, due_date__lte=end,
            loan__loan_status__in=EVER_DISBURSED + [LoanApplication.LoanStatus.WRITTEN_OFF],
        ), request, **SCHEDULE_LOOKUPS),
        request, "loan__assigned_officer_id",
    ).select_related("loan__loan_product", "loan__branch", "penalty_rule")

    parts = ("interest", "fees", "penalties", "principal")
    # Each named charge and penalty, expected vs collected: {(kind, name): [expected, collected]}.
    named = defaultdict(lambda: defaultdict(lambda: [ZERO, ZERO]))
    fee_names = {}
    groups = defaultdict(lambda: {"instalments": 0, "loans": set(),
                                  **{f"{p}_{k}": ZERO for p in parts for k in ("expected", "collected")}})
    mixes = {}
    for row in sched:
        loan = row.loan
        if loan.id not in mixes:
            mixes[loan.id] = _loan_mix(loan)
        r = _with_split(row, mixes[loan.id])
        left = _unpaid(r)
        expected = {"interest": _d(r.interest_due), "fees": _d(r.fee_due),
                    "penalties": _d(r.penalty_amount), "principal": _d(r.principal_due)}
        unpaid = {"interest": left["interest"], "fees": left["fee"],
                  "penalties": left["penalty"], "principal": left["principal"]}
        g = groups[(loan.branch.name if loan.branch_id else "No branch",
                    loan.loan_product.name if loan.loan_product_id else "—")]
        g["loans"].add(loan.id)
        if row.row_type in (LoanRepaymentSchedule.RowType.INSTALLMENT, LoanRepaymentSchedule.RowType.SETTLEMENT):
            g["instalments"] += 1
        for p in parts:
            g[f"{p}_expected"] += expected[p]
            g[f"{p}_collected"] += expected[p] - unpaid[p]
        key = (loan.branch.name if loan.branch_id else "No branch",
               loan.loan_product.name if loan.loan_product_id else "—")
        if expected["fees"]:
            if loan.id not in fee_names:
                fee_names[loan.id] = _fee_names(loan)
            for name, share in fee_names[loan.id]:
                cell = named[key][("fee", name)]
                cell[0] += _d(expected["fees"] * share)
                cell[1] += _d((expected["fees"] - unpaid["fees"]) * share)
        if expected["penalties"]:
            cell = named[key][("pen", _penalty_name(row))]
            cell[0] += expected["penalties"]
            cell[1] += expected["penalties"] - unpaid["penalties"]

    rows = []
    for (branch, product), g in groups.items():
        exp = g["interest_expected"] + g["fees_expected"] + g["penalties_expected"]
        got = g["interest_collected"] + g["fees_collected"] + g["penalties_collected"]
        rows.append({
            "branch": branch, "product": product, "loans": len(g["loans"]), "instalments": g["instalments"],
            **{k: v for k, v in g.items() if k not in ("loans", "instalments")},
            "income_expected": exp, "income_collected": got, "income_lost": exp - got,
            "income_pct": _pct(got, exp),
            "principal_unpaid": g["principal_expected"] - g["principal_collected"],
            **{f"{kind}__{_slug(name)}_{side}": cell[i]
               for (kind, name), cell in named[(branch, product)].items()
               for i, side in ((0, "expected"), (1, "collected"))},
        })
    # One expected / collected column pair per charge and per penalty, by name.
    charge_names = sorted({k for g in named.values() for k in g}, key=lambda k: (k[0] != "fee", k[1].lower()))
    named_keys = [f"{kind}__{_slug(name)}_{side}" for kind, name in charge_names for side in ("expected", "collected")]
    for r in rows:
        for k in named_keys:
            r.setdefault(k, ZERO)
    named_columns = [C(f"{kind}__{_slug(name)}_{side}", f"{name} {side.capitalize()}", "money")
                     for kind, name in charge_names for side in ("expected", "collected")]
    rows.sort(key=lambda r: (r["branch"] == "No branch", r["branch"], -r["income_lost"]))
    money = [f"{p}_{k}" for p in parts for k in ("expected", "collected")] + [
        "income_expected", "income_collected", "income_lost", "principal_unpaid"] + named_keys
    totals = _sum(rows, money)
    totals.update({"loans": sum(r["loans"] for r in rows), "instalments": sum(r["instalments"] for r in rows),
                   "income_pct": _pct(totals["income_collected"], totals["income_expected"])})
    return {
        "title": "Expected vs Actual Income",
        "subtitle": f"Instalments due {_subtitle(start, end)} · paid as at {tenant_localdate():%d %b %Y}",
        "columns": [
            C("branch", "Branch"), C("product", "Loan Product"), C("loans", "Loans", "int"),
            C("instalments", "Instalments Due", "int"),
            C("interest_expected", "Interest Expected", "money"), C("interest_collected", "Interest Collected", "money"),
            C("fees_expected", "Fees Expected", "money"), C("fees_collected", "Fees Collected", "money"),
            C("penalties_expected", "Penalties Expected", "money"),
            C("penalties_collected", "Penalties Collected", "money"),
            *named_columns,
            C("income_expected", "Total Income Expected", "money"),
            C("income_collected", "Total Income Collected", "money"),
            C("income_lost", "Income Not Collected", "money"),
            C("income_pct", "% Collected", "pct", ("income_collected", "income_expected")),
            C("principal_expected", "Principal Due", "money"), C("principal_collected", "Principal Repaid", "money"),
            C("principal_unpaid", "Principal Unpaid", "money"),
        ],
        "rows": rows, "totals": totals, "group_by": ["branch"],
        "summary": {"cards": [
            {"label": "Income expected", "value": totals["income_expected"], "type": "money"},
            {"label": "Income collected", "value": totals["income_collected"], "type": "money"},
            {"label": "Income not collected", "value": totals["income_lost"], "type": "money"},
            {"label": "% collected", "value": totals["income_pct"], "type": "pct"},
        ]},
    }


INCOME_KINDS = {"4010": "interest", "4020": "fees", "4040": "penalties"}


def _income_lines(request, start, end, types):
    """Journal lines on income/expense accounts dated in [start, end], scoped like the books."""
    from finance.models.accounting import JournalLine
    lines = JournalLine.objects.filter(account__type__in=types, entry__date__gte=start, entry__date__lte=end)
    lines = scope_request(lines, request, branch_lookup="branch", officer_lookup="loan__assigned_officer")
    return _officer_filter(lines, request, "loan__assigned_officer_id")


BOOKS_OFF = "This report reads the books. Turn on double-entry accounting (Accounting → Books) to use it."


def income_per_officer_report(request, start, end):
    """Income booked in the period (cash basis: interest, fees and penalties collected), per loan officer."""
    from finance.models.accounting import Account
    from finance.services.accounting_service import is_enabled
    if not is_enabled():
        return {"unavailable": BOOKS_OFF}

    per = defaultdict(lambda: {"interest": ZERO, "fees": ZERO, "penalties": ZERO, "other": ZERO})
    for r in _income_lines(request, start, end, [Account.Type.INCOME]).values(
            "loan__assigned_officer_id", "account__code").annotate(c=Sum("credit"), d=Sum("debit")):
        per[r["loan__assigned_officer_id"]][INCOME_KINDS.get(r["account__code"], "other")] += _d(r["c"]) - _d(r["d"])
    users = {u.id: u for u in TenantUser.objects.filter(id__in=[k for k in per if k]).select_related("branch")}
    rows = []
    for k, v in per.items():
        u = users.get(k)
        rows.append({
            "officer": f"{u.first_name} {u.last_name}".strip() if u else "Not linked to an officer",
            "branch": u.branch.name if u and u.branch_id else "", **v, "total": sum(v.values(), ZERO),
        })
    rows.sort(key=lambda r: (r["branch"] == "", r["branch"], -r["total"]))
    return {
        "title": "Income per Loan Officer",
        "subtitle": f"Income booked {_subtitle(start, end)} (as collected)",
        "columns": [
            C("officer", "Loan Officer"), C("branch", "Branch"), C("interest", "Interest", "money"),
            C("fees", "Fees", "money"), C("penalties", "Penalties", "money"), C("other", "Other Income", "money"),
            C("total", "Total Income", "money"),
        ],
        "rows": rows, "totals": _sum(rows, ["interest", "fees", "penalties", "other", "total"]),
    }


def income_statement_report(request, start, end):
    """
    Income and expenses from the books for the period and the year to date,
    interest split by loan product and every line by branch — the layout of a
    microfinance management P&L. Net income at the foot.
    """
    from finance.models.accounting import Account
    from finance.services.accounting_service import is_enabled
    if not is_enabled():
        return {"unavailable": BOOKS_OFF}

    year_start = date(end.year, 1, 1)
    in_period = Q(entry__date__gte=start)
    lines = _income_lines(request, min(start, year_start), end, [Account.Type.INCOME, Account.Type.EXPENSE])
    agg = lines.values("account__type", "account__code", "account__name", "loan__loan_product__name",
                       "branch__name").annotate(
        pc=Sum("credit", filter=in_period), pd=Sum("debit", filter=in_period),
        yc=Sum("credit", filter=Q(entry__date__gte=year_start)), yd=Sum("debit", filter=Q(entry__date__gte=year_start)),
    )
    rows = []
    for r in agg:
        income = r["account__type"] == Account.Type.INCOME
        sign = 1 if income else -1
        period = sign * (_d(r["pc"]) - _d(r["pd"]))
        ytd = sign * (_d(r["yc"]) - _d(r["yd"]))
        if not period and not ytd:
            continue
        group = r["account__name"]
        if r["account__code"] == "4010" and r["loan__loan_product__name"]:
            group = f"{group} — {r['loan__loan_product__name']}"
        rows.append({
            "section": "Revenue" if income else "Expenses", "code": r["account__code"], "group": group,
            "line": r["branch__name"] or "No branch", "period": period, "ytd": ytd,
        })
    # Lines sharing a group/branch (e.g. other income from several products) merge.
    merged = {}
    for r in rows:
        k = (r["section"], r["group"], r["line"])
        if k in merged:
            merged[k]["period"] += r["period"]
            merged[k]["ytd"] += r["ytd"]
        else:
            merged[k] = r
    rows = sorted(merged.values(), key=lambda r: (r["section"] != "Revenue", r["code"], r["group"], r["line"]))
    net = {k: sum((r[k] if r["section"] == "Revenue" else -r[k] for r in rows), ZERO) for k in ("period", "ytd")}
    whole_month = start.day == 1 and start.year == end.year and start.month == end.month
    period_label = start.strftime("%B %Y") if whole_month else _subtitle(start, end)
    return {
        "title": "Income Statement",
        "subtitle": (f"{end.month} month{'s' if end.month > 1 else ''} to {end:%B %Y} · "
                     f"income received (cash basis)"),
        "columns": [
            C("section", "Section"), C("group", "Account"), C("line", "Branch"),
            C("period", period_label, "money"), C("ytd", f"YTD {end.year}", "money"),
        ],
        "rows": rows, "totals": net, "totals_label": "Net Income", "group_by": ["section", "group"],
    }


# key → (builder, plan feature)
REPORTS = {
    "disbursed-summary": (disbursed_summary_report, "reports_advanced"),
    "outstanding-balance": (outstanding_balance_report, "reports_advanced"),
    "income-per-officer": (income_per_officer_report, "reports_advanced"),
    "income-statement": (income_statement_report, "reports_advanced"),
    "expected-income": (expected_income_report, "reports_advanced"),
    "arrears": (arrears_report, "reports_basic"),
    "collection-rate": (collection_rate_report, "reports_advanced"),
    "mpesa-repayments": (mpesa_repayments_report, "reports_advanced"),
    "repayments-by-method": (repayments_by_method_report, "reports_basic"),
    "inactive-customers": (inactive_customers_report, "reports_advanced"),
    "borrowers": (borrowers_report, "reports_basic"),
    "disbursements": (disbursements_report, "reports_basic"),
    "topups": (topups_report, "reports_basic"),
    "par": (par_report, "reports_basic"),
    "fees": (fees_report, "reports_advanced"),
    "loan-products": (loan_products_report, "reports_advanced"),
    "loan-officers": (loan_officers_report, "reports_advanced"),
    "written-off": (written_off_report, "reports_advanced"),
    "sold-collateral": (sold_collateral_report, "reports_basic"),
    "branches": (branch_performance_report, "multi_branch"),
    "daily": (daily_report, "reports_advanced"),
    "monthly": (monthly_report, "reports_advanced"),
    "cbk-classification": (cbk_classification_report, "cbk_reporting"),
    "cbk-loan-register": (cbk_loan_register_report, "cbk_reporting"),
    "cbk-summary": (cbk_summary_report, "cbk_reporting"),
}


# Wide reports open on these columns (screen only — exports carry every column
# until the user picks their own). Reports not listed show all their columns.
DEFAULT_COLUMNS = {
    "arrears": ["member_name", "phone", "application_ref", "product", "arrears", "outstanding",
                "days_overdue", "last_payment"],
    "outstanding-balance": ["member_name", "phone", "application_ref", "product", "total_due", "total_paid",
                            "arrears", "outstanding", "days_overdue"],
    "loan-officers": ["name", "branch", "disbursed_count", "disbursed", "collected", "outstanding", "arrears",
                      "par_pct"],
    "branches": ["branch", "clients", "loans_released", "principal", "collected", "outstanding", "par30_pct", "net"],
    "expected-income": ["branch", "product", "loans", "income_expected", "income_collected", "income_pct",
                        "principal_expected", "principal_collected"],
    "mpesa-repayments": ["date", "time", "payer", "phone", "trans_id", "amount", "status", "member_name"],
    "repayments-by-method": ["channel", "date", "member_name", "application_ref", "receipt", "amount", "detail"],
    "sold-collateral": ["sold_on", "item", "member_name", "application_ref", "sale_price", "net", "applied",
                        "surplus"],
    "disbursed-summary": ["month", "branch", "new_loans", "topups", "repeat_loans", "loans", "principal",
                          "interest"],
    "inactive-customers": ["member_name", "phone", "officer", "loans", "last_loan", "last_activity",
                           "inactive_days"],
    "disbursements": ["date", "member_name", "application_ref", "product", "principal", "fees", "cleared",
                      "paid_out", "status"],
    "topups": ["date", "member_name", "application_ref", "old_ref", "principal", "cleared", "fees", "paid_out",
               "status"],
    "borrowers": ["member_name", "phone", "loans", "open_loans", "borrowed", "repaid", "outstanding", "status"],
    "written-off": ["written_off_on", "member_name", "application_ref", "product", "principal", "written_off",
                    "recovered", "still_owed"],
}


def _cell(value, type_):
    if value is None:
        return ""
    if type_ in ("money", "pct"):
        return float(value)
    if type_ == "date":
        return value.isoformat() if hasattr(value, "isoformat") else str(value)
    return value


def _subtotal(rows, cols):
    """Sums of the int/money columns; pct columns with a `ratio` ([part, whole] keys) recomputed."""
    out = {}
    for c in cols:
        if c.get("subtotal") is False:
            continue
        if c["type"] == "int":
            out[c["key"]] = sum(r.get(c["key"]) or 0 for r in rows)
        elif c["type"] == "money":
            out[c["key"]] = sum((_d(r.get(c["key"])) for r in rows), ZERO)
        elif c["type"] == "pct" and c.get("ratio"):
            part, whole = c["ratio"]
            out[c["key"]] = _pct(sum((_d(r.get(part)) for r in rows), ZERO),
                                 sum((_d(r.get(whole)) for r in rows), ZERO))
    return out


def _grouped(rows, cols, group_by):
    """
    Rows banded by group_by (outermost first), in the order the groups first
    appear, each band followed by its subtotal: [("row"|"sub", row dict)].
    A group's name shows on its first row only, as on a printed report, and
    its subtotal reads "Total <name>" in that column (or the first column
    when the user has hidden it).
    """
    keys = [c["key"] for c in cols]

    def walk(members, level):
        if level == len(group_by):
            return [("row", dict(r)) for r in members]
        key = group_by[level]
        bands = {}
        for r in members:
            bands.setdefault(r.get(key) or "", []).append(r)
        out = []
        for value, band in bands.items():
            inner = walk(band, level + 1)
            for i, (kind, r) in enumerate(inner):
                if kind == "row" and i > 0:
                    r[key] = ""
            sub = _subtotal(band, cols)
            sub[key if key in keys else keys[0]] = f"Total {value or 'Unassigned'}"
            out += inner + [("sub", sub)]
        return out

    return walk(rows, 0)


def _pdf_cell(value, type_):
    if value is None or value == "":
        return ""
    if type_ == "money":
        return f"{Decimal(str(value)):,.2f}"
    if type_ == "pct":
        return f"{Decimal(str(value)):,.2f}%"
    if type_ == "int":
        return f"{value:,}" if isinstance(value, int) else str(value)
    if type_ == "date":
        return value.strftime("%d/%m/%Y") if hasattr(value, "strftime") else str(value)
    return value


class PortfolioReportView(APIView):
    """GET /api/v1/loans/reports/pack/<report>/?start_date=&end_date=&officer_id=&branch_id=&format=json|excel|pdf"""
    # Any report permission opens the endpoint; each report then needs its own (role_policy.REPORT_ACTIONS).
    permission_classes = [IsAuthenticated, HasTenantProfile, can("reports", tuple(REPORT_KEYS)), CanExportReport]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request, report):
        if report not in REPORTS:
            raise Http404
        tenant_user = request.user.tenant_profile
        if not tenant_user.has_module_perm("reports", report_key(report)):
            return Response({"detail": "You don't have access to this report. Ask your administrator."}, status=403)
        if request.query_params.get("format") in ("excel", "pdf") and not tenant_user.has_module_perm("reports", "export"):
            return Response({"detail": "You can view this report but not export it. Ask your administrator."},
                            status=403)
        builder, feature = REPORTS[report]
        if not TenantFeatures.for_tenant().is_enabled(feature):
            return Response({"detail": "This report isn't included in your current plan."}, status=403)
        if report.startswith("cbk-"):
            from loans.services.loan_classification import cbk_reports_enabled
            if not cbk_reports_enabled():
                return Response({"detail": "CBK reports are switched off. Turn them on in Settings → CBK Reports."},
                                status=403)

        start, end = _parse_dates(request)
        data = builder(request, start, end)
        if data.get("unavailable"):
            return Response({"detail": data["unavailable"]}, status=409)
        # The short set the page opens on; the user adds the rest from Columns.
        if report in DEFAULT_COLUMNS:
            data.setdefault("default_columns", DEFAULT_COLUMNS[report])
        # ?columns=key1,key2 — the columns the user picked, in their order (exports follow it).
        picked = [k for k in (request.query_params.get("columns") or "").split(",") if k]
        if picked:
            by_key = {c["key"]: c for c in data["columns"]}
            chosen = [by_key[k] for k in dict.fromkeys(picked) if k in by_key]
            if chosen:
                data["columns"] = chosen
        fmt = request.query_params.get("format", "json")
        if fmt in ("excel", "pdf"):
            cols = data["columns"]
            # Excel keeps real numbers (to sum and sort); the PDF gets them as people read them.
            cell = _cell if fmt == "excel" else _pdf_cell
            group_by = data.get("group_by") if request.query_params.get("grouped") != "0" else None
            items = _grouped(data["rows"], cols, group_by) if group_by else [("row", r) for r in data["rows"]]
            table = [[cell(r.get(c["key"]), c["type"]) for c in cols] for _, r in items]
            bold = {i for i, (kind, _) in enumerate(items) if kind == "sub"}
            if data.get("totals"):
                label = data.get("totals_label") or "TOTAL"
                table.append([
                    label if i == 0 else cell(data["totals"].get(c["key"]), c["type"])
                    for i, c in enumerate(cols)
                ])
            headers = [c["label"] for c in cols]
            filename = f"{report.replace('-', '_')}_report"
            common = dict(title=data["title"], subtitle=data["subtitle"], headers=headers, rows=table,
                          filename=filename, bold_rows=bold, total_row=bool(data.get("totals")))
            if fmt == "excel":
                numeric = {i + 1 for i, c in enumerate(cols) if c["type"] in ("money", "pct", "int")}
                return _excel_response(numeric_cols=numeric, **common)
            return _pdf_response(**common)
        return Response(data)
