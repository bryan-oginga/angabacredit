"""
Executive Analytics — one snapshot of the open loan book, as at today, cut
every way management asks for: what is owed (principal / interest / fees /
penalties: scheduled, paid, outstanding), monthly disbursement cohorts, status,
officers, branches, products, top clients, schedule completion, PAR 1/30/60/90
and loan cycles, plus the loan-by-loan register.

`build(request)` returns plain data (Decimals, dates) for the JSON view, the
screen and the PDF (loans.api.views.executive_analytics). Scoping is the same
branch/officer scoping as the other reports (?officer_id= narrows further).

Payments are split the way they're applied (penalty → fee → interest →
principal); instalments without a stored principal/interest split use the
loan's own mix (see portfolio_reports._loan_mix).
"""
from collections import defaultdict
from decimal import Decimal

from settings.utils import tenant_localdate

ZERO = Decimal("0.00")
PARTS = ("principal", "interest", "fees", "penalties")
PAR_DAYS = (1, 30, 60, 90)


def _pct(part, whole):
    return (Decimal(part) / Decimal(whole) * 100).quantize(Decimal("0.01")) if whole else ZERO


def _blank():
    return {
        "loans": 0, "covered": 0, "recorded": ZERO,
        **{f"out_{p}": ZERO for p in PARTS},
        **{f"paid_{p}": ZERO for p in PARTS},
        "outstanding": ZERO, "recorded_outstanding": ZERO, "overdue": ZERO, "due_instalments": 0, "completed": 0,
        **{f"par{d}_loans": 0 for d in PAR_DAYS},
        **{f"par{d}_{p}": ZERO for d in PAR_DAYS for p in PARTS},
        **{f"par{d}_full": ZERO for d in PAR_DAYS},
    }


def _add(g, loan):
    g["loans"] += 1
    g["covered"] += 1 if loan["has_schedule"] else 0
    g["recorded"] += loan["principal"]
    for p in PARTS:
        g[f"out_{p}"] += loan[f"out_{p}"]
        g[f"paid_{p}"] += loan[f"paid_{p}"]
    g["outstanding"] += loan["outstanding"]
    g["recorded_outstanding"] += loan["recorded_outstanding"]
    g["overdue"] += loan["overdue"]
    g["due_instalments"] += loan["due_instalments"]
    g["completed"] += loan["completed"]
    for d in PAR_DAYS:
        if loan["days_overdue"] >= d:
            g[f"par{d}_loans"] += 1
            for p in PARTS:
                g[f"par{d}_{p}"] += loan[f"out_{p}"]
            g[f"par{d}_full"] += loan["outstanding"]


def _finish(name, g):
    row = {"name": name, **g, "completion_pct": _pct(g["completed"], g["due_instalments"])}
    for d in PAR_DAYS:
        row[f"par{d}_principal_pct"] = _pct(g[f"par{d}_principal"], g["out_principal"])
        row[f"par{d}_full_pct"] = _pct(g[f"par{d}_full"], g["outstanding"])
        row[f"par{d}_count_pct"] = _pct(g[f"par{d}_loans"], g["loans"])
    return row


def _grouped(loans, key):
    """Groups ranked by recorded principal (largest first), as in a management pack."""
    groups = defaultdict(_blank)
    for l in loans:
        _add(groups[l[key] or "Unassigned"], l)
    rows = [_finish(name, g) for name, g in groups.items()]
    rows.sort(key=lambda r: (-r["recorded"], -r["outstanding"]))
    return rows


def build(request):
    from loans.api.views.portfolio_reports import (
        EVER_DISBURSED, OPEN, _loan_mix, _loans, _officer_of, _with_split,
    )
    from loans.models.loan_application import LoanApplication
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    from loans.services.settlement_service import _unpaid

    today = tenant_localdate()
    loans_qs = list(_loans(request).filter(loan_status__in=OPEN).select_related(
        "applicant__tenant_user", "loan_product", "assigned_officer", "branch",
    ))
    sched = defaultdict(list)
    for r in LoanRepaymentSchedule.objects.filter(loan__in=loans_qs).order_by("due_date", "installment_number"):
        sched[r.loan_id].append(r)

    # Loan cycle: the loan's place in the borrower's own history of released loans.
    cycle = {}
    history = LoanApplication.objects.filter(
        applicant_id__in={l.applicant_id for l in loans_qs},
        loan_status__in=EVER_DISBURSED + [LoanApplication.LoanStatus.WRITTEN_OFF],
        disbursement_date__isnull=False,
    ).order_by("applicant_id", "disbursement_date", "id").values_list("applicant_id", "id")
    seen = defaultdict(int)
    for applicant_id, loan_id in history:
        seen[applicant_id] += 1
        cycle[loan_id] = seen[applicant_id]

    d = lambda v: Decimal(str(v or 0)).quantize(Decimal("0.01"))  # noqa: E731
    records, scheduled, paid = [], dict.fromkeys(PARTS, ZERO), dict.fromkeys(PARTS, ZERO)
    for l in loans_qs:
        mix = _loan_mix(l)
        out, got = dict.fromkeys(PARTS, ZERO), dict.fromkeys(PARTS, ZERO)
        overdue, oldest, due_n, done_n = ZERO, None, 0, 0
        for raw in sched.get(l.id, []):
            r = _with_split(raw, mix)
            left = _unpaid(r)
            parts = {"principal": d(r.principal_due), "interest": d(r.interest_due),
                     "fees": d(r.fee_due), "penalties": d(r.penalty_amount)}
            unpaid = {"principal": left["principal"], "interest": left["interest"],
                      "fees": left["fee"], "penalties": left["penalty"]}
            for p in PARTS:
                scheduled[p] += parts[p]
                paid[p] += parts[p] - unpaid[p]
                got[p] += parts[p] - unpaid[p]
                out[p] += unpaid[p]
            if raw.due_date < today:
                due_n += 1
                done_n += 1 if raw.is_paid else 0
                if not raw.is_paid:
                    overdue += raw.balance_remaining
                    oldest = min(oldest or raw.due_date, raw.due_date)
        days = (today - oldest).days if oldest else 0
        disbursed = tenant_localdate(l.disbursement_date) if l.disbursement_date else None
        recorded_out = d(l.outstanding_balance)
        # Overpaid: the loan's own balance has gone below zero (paid more than it owed).
        status = "Overpaid" if recorded_out < 0 else "Overdue" if oldest else "Current"
        records.append({
            "application_ref": l.application_ref, "member_name": l.applicant.full_name,
            "membership_number": l.applicant.membership_number or "",
            "product": l.loan_product.name if l.loan_product_id else "",
            "branch": l.branch.name if l.branch_id else "No branch",
            "officer": _officer_of(l) or "Unassigned",
            "cycle": cycle.get(l.id, 1), "status": status, "has_schedule": bool(sched.get(l.id)),
            "disbursed": disbursed, "month": disbursed.strftime("%Y-%m") if disbursed else "",
            "principal": d(l.principal_amount),
            **{f"out_{p}": out[p] for p in PARTS},
            **{f"paid_{p}": got[p] for p in PARTS},
            "outstanding": sum(out.values(), ZERO), "recorded_outstanding": recorded_out,
            "overdue": overdue, "days_overdue": days,
            "due_instalments": due_n, "completed": done_n,
            "completion_pct": _pct(done_n, due_n) if due_n else None,
        })
    records.sort(key=lambda r: (r["disbursed"] or today), reverse=True)

    total = _blank()
    for r in records:
        _add(total, r)
    total = _finish("Total", total)

    months = defaultdict(_blank)
    for r in records:
        _add(months[r["month"] or "—"], r)
    monthly = [_finish(m, g) for m, g in sorted(months.items())]

    status = _grouped(records, "status")
    for s in status:
        s["share"] = _pct(s["loans"], total["loans"])

    clients = defaultdict(_blank)
    for r in records:
        _add(clients[f"{r['member_name']} / {r['membership_number']}".strip(" /")], r)
    top_clients = sorted((_finish(n, g) for n, g in clients.items()), key=lambda c: -c["recorded"])[:10]

    cycles = defaultdict(_blank)
    for r in records:
        _add(cycles[r["cycle"]], r)
    cycle_rows = [_finish(f"Cycle {c}", g) for c, g in sorted(cycles.items())]

    by_product = _grouped(records, "product")
    by_officer = _grouped(records, "officer")
    by_branch = _grouped(records, "branch")
    composition = [
        {"basis": "Scheduled", **scheduled},
        {"basis": "Paid", **paid},
        {"basis": "Outstanding", **{p: total[f"out_{p}"] for p in PARTS}},
    ]
    top_product = max(by_product, key=lambda p: p["recorded"]) if by_product else None

    # The filters the snapshot was taken with, stated on the report.
    from branch.models import Branch
    from lendpoint.common.scoping import active_branch_id
    from tenant_accounts.models import TenantUser
    me = getattr(request.user, "tenant_profile", None)
    branch_id = active_branch_id(request)
    officer_id = request.query_params.get("officer_id") or ""
    branch_name = Branch.objects.filter(id=branch_id).values_list("name", flat=True).first() if branch_id else None
    if branch_name is None and me and me.role in ("branch_manager", "loan_officer", "agent") and me.branch_id:
        branch_name = me.branch.name
    officer = TenantUser.objects.filter(id=int(officer_id)).first() if officer_id.isdigit() else None
    filters = {
        "branch": branch_name or "All branches you can see",
        "officer": (f"{officer.first_name} {officer.last_name}".strip() if officer
                    else "Your own loans" if me and me.role == "loan_officer" else "All officers"),
        "scope": "Open loans (active and disbursed). Closed, written-off, rejected and pending loans are left out.",
    }
    difference = total["outstanding"] - total["recorded_outstanding"]
    reconciliation = None
    if abs(difference) >= Decimal("1.00"):
        reconciliation = (
            f"Schedule components total {total['outstanding']:,.2f} against {total['recorded_outstanding']:,.2f} "
            f"on the loans' own balances, a difference of {difference:,.2f} (overpayments, waivers or balances "
            "adjusted outside the schedule). Review those loans before relying on a reconciled total.")
    risk_summary = (
        f"{total['par1_loans']} of {total['loans']} open loans have an overdue balance; {total['par30_loans']} are "
        f"at least 30 days overdue. Principal PAR 30 is {total['par30_principal_pct']}% and full PAR 30 "
        f"(principal, interest, fees and penalties) is {total['par30_full_pct']}%.")
    return {
        "title": "Executive Analytics",
        "as_of": today,
        "kpis": {
            "loans": total["loans"], "recorded": total["recorded"], "outstanding": total["outstanding"],
            "overdue": total["overdue"], "par30_pct": total["par30_principal_pct"],
            "completion_pct": total["completion_pct"], "overdue_loans": total["par1_loans"],
        },
        "highlight": (
            f"Largest product: {top_product['name']}, {top_product['recorded']:,.2f} recorded principal "
            f"({_pct(top_product['recorded'], total['recorded'])}% of the book)." if top_product else ""),
        "composition": composition,
        "filters": filters,
        "reconciliation": reconciliation,
        "risk_summary": risk_summary,
        "group_counts": {"officers": len(by_officer), "branches": len(by_branch), "products": len(by_product),
                         "clients": len(clients)},
        "total": total,
        "monthly": monthly,
        "status": status,
        "officers": by_officer,
        "branches": by_branch,
        "products": by_product,
        "clients": top_clients,
        "cycles": cycle_rows,
        "records": records,
    }
