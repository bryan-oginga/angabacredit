"""
Financial statements from the double-entry books (Pro: accounting_advanced).

GET /api/v1/finance/accounting/status/                       {enabled, enabled_on} — any accounting user
GET /api/v1/finance/accounting/trial-balance/?as_of=
GET /api/v1/finance/accounting/balance-sheet/?as_of=
GET /api/v1/finance/accounting/income-statement/?start_date=&end_date=
GET /api/v1/finance/accounting/cash-flow/?start_date=&end_date=&monthly=1
GET /api/v1/finance/accounting/accounts/?as_of=                chart of accounts with balances
GET /api/v1/finance/accounting/ledger/<code>/?start_date=&end_date=
GET /api/v1/finance/accounting/journal/?start_date=&end_date=&source_type=

All take &branch_id= (admin branch switcher) and &format=excel|pdf, and are
scoped to a branch manager's own branch. If the tenant hasn't got
double-entry accounting enabled they answer 409 {code: "ledger_disabled"} —
the frontend then keeps showing the older, computed accounting pages.
"""
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models.accounting import Account, JournalLine, LedgerSettings
from finance.services import accounting_service, financial_statements as fs
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, requires_feature
from lendpoint.common.scoping import scope_request
from lendpoint.pdf.reportlab_kit import title_case
from tenant_accounts.permissions.base import can
from loans.api.views.loan_reports import (
    _ExcelRenderer, _PDFRenderer, _date_str, _excel_response, _parse_dates, _pdf_response, _subtitle,
)
from settings.utils import tenant_localdate


def _f(v):
    return float(v or 0)


class AccountingStatusView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("accounting", "view")]

    def get(self, request):
        settings = LedgerSettings.objects.filter(pk=1).first()
        return Response({"enabled": bool(settings and settings.enabled),
                         "enabled_on": settings.enabled_on if settings else None})


class _StatementView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("accounting", "view"), requires_feature("accounting_advanced")]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def lines(self):
        return scope_request(JournalLine.objects.filter(entry__isnull=False), self.request,
                             branch_lookup="branch", officer_lookup=None)

    def as_of(self):
        return parse_date(self.request.query_params.get("as_of") or "") or tenant_localdate()

    def get(self, request, *args, **kwargs):
        if not accounting_service.is_enabled():
            return Response({"code": "ledger_disabled",
                             "detail": "Double-entry accounting isn't enabled for this organisation yet."},
                            status=409)
        data = self.build(request, *args, **kwargs)
        fmt = request.query_params.get("format", "json")
        if fmt in ("excel", "pdf"):
            title, subtitle, headers, rows, numeric = self.table(data)
            filename = title.lower().replace(" ", "_").replace("&", "and")
            if fmt == "excel":
                return _excel_response(title=title, subtitle=subtitle, headers=headers, rows=rows,
                                       filename=filename, numeric_cols=numeric)
            return _pdf_response(title=title, subtitle=subtitle, headers=headers, rows=rows, filename=filename)
        return Response(data)

    @staticmethod
    def section_table(data, amount_header="Amount"):
        rows = []
        for sec in data["sections"]:
            rows.append([title_case(sec["title"]), "", ""])
            rows.extend([r["code"], r["name"], _f(r["amount"])] for r in sec["rows"])
            rows.append(["", f"Total {sec['title']}", _f(sec["total"])])
            rows.append(["", "", ""])
        return ["Code", "Account", amount_header], rows


class TrialBalanceView(_StatementView):
    def build(self, request):
        return fs.trial_balance(self.lines(), self.as_of())

    def table(self, d):
        rows = [[r["code"], r["name"], _f(r["debit"]), _f(r["credit"])] for r in d["rows"]]
        rows.append(["", "TOTAL", _f(d["total_debit"]), _f(d["total_credit"])])
        return ("Trial Balance", f"As at {d['as_of']:%d %b %Y}", ["Code", "Account", "Debit", "Credit"], rows, {3, 4})


class BalanceSheetView(_StatementView):
    def build(self, request):
        return fs.balance_sheet(self.lines(), self.as_of())

    def table(self, d):
        headers, rows = self.section_table(d)
        rows.append(["", "TOTAL ASSETS", _f(d["total_assets"])])
        rows.append(["", "TOTAL LIABILITIES & EQUITY", _f(d["total_liabilities_and_equity"])])
        return ("Balance Sheet", f"As at {d['as_of']:%d %b %Y}", headers, rows, {3})


class IncomeStatementView(_StatementView):
    def build(self, request):
        start, end = _parse_dates(request)
        return fs.income_statement(self.lines(), start, end)

    def table(self, d):
        headers, rows = self.section_table(d)
        rows.append(["", "NET PROFIT", _f(d["net_profit"])])
        return ("Profit and Loss", _subtitle(d["start"], d["end"]), headers, rows, {3})


class CashFlowView(_StatementView):
    def build(self, request):
        start, end = _parse_dates(request)
        monthly = request.query_params.get("monthly") in ("1", "true", "yes")
        return fs.cash_flow(self.lines(), start, end, monthly=monthly)

    def table(self, d):
        periods = d["periods"]
        rows = [["Opening cash", *map(_f, d["opening_cash"])]]
        for sec in d["sections"]:
            rows.append([title_case(sec["title"]), *[""] * len(periods)])
            rows.extend([r["name"], *map(_f, r["amounts"])] for r in sec["rows"])
            rows.append([f"Net {sec['title'].lower()}", *map(_f, sec["totals"])])
        rows.append(["Net change in cash", *map(_f, d["net_change"])])
        rows.append(["Closing cash", *map(_f, d["closing_cash"])])
        numeric = set(range(2, len(periods) + 2))
        return ("Cash Flow", _subtitle(d["start"], d["end"]), ["", *periods], rows, numeric)


class ChartOfAccountsView(_StatementView):
    def build(self, request):
        return {"as_of": self.as_of(), "accounts": fs.chart_of_accounts(self.lines(), self.as_of())}

    def table(self, d):
        rows = [[a["code"], a["name"], a["type"].title(), _f(a["balance"])] for a in d["accounts"]]
        return ("Chart of Accounts", f"Balances as at {d['as_of']:%d %b %Y}",
                ["Code", "Account", "Type", "Balance"], rows, {4})


class AccountLedgerView(_StatementView):
    def build(self, request, code):
        start, end = _parse_dates(request)
        return fs.account_ledger(self.lines(), get_object_or_404(Account, code=code), start, end)

    def table(self, d):
        rows = [["", "Opening balance", "", "", "", "", _f(d["opening_balance"])]]
        rows += [[_date_str(r["date"]), r["memo"], r["reference"], r["loan_ref"], _f(r["debit"]),
                  _f(r["credit"]), _f(r["balance"])] for r in d["rows"]]
        a = d["account"]
        return (f"Ledger {a['code']} {a['name']}", _subtitle(d["start"], d["end"]),
                ["Date", "Description", "Reference", "Loan", "Debit", "Credit", "Balance"], rows, {5, 6, 7})


class JournalView(_StatementView):
    def build(self, request):
        start, end = _parse_dates(request)
        return fs.journal(self.lines(), start, end, request.query_params.get("source_type") or None)

    def table(self, d):
        rows = []
        for e in d["entries"]:
            for i, l in enumerate(e["lines"]):
                rows.append([_date_str(e["date"]) if i == 0 else "", e["memo"] if i == 0 else "",
                             f"{l['code']} {l['account']}", _f(l["debit"]), _f(l["credit"])])
        return ("Journal", _subtitle(d["start"], d["end"]), ["Date", "Entry", "Account", "Debit", "Credit"],
                rows, {4, 5})


# ── Writes (accounting.add) ──────────────────────────────────────────────

class _BooksWriteView(APIView):
    """
    POST/PATCH/DELETE on the books. Same 409 when the books are off; an
    invalid entry comes back as 400 {detail} with a message for the user.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("accounting", "add"), requires_feature("accounting_advanced")]

    def dispatch_write(self, fn):
        from rest_framework import status as http
        if not accounting_service.is_enabled():
            return Response({"code": "ledger_disabled",
                             "detail": "Double-entry accounting isn't enabled for this organisation yet."}, status=409)
        try:
            return fn()
        except accounting_service.EntryError as exc:
            return Response({"detail": str(exc)}, status=http.HTTP_400_BAD_REQUEST)

    def entry_date(self):
        d = parse_date(str(self.request.data.get("date") or ""))
        if d is None:
            raise accounting_service.EntryError("Choose a date.")
        if d > tenant_localdate():
            raise accounting_service.EntryError("The date can't be in the future.")
        return d

    def branch_id(self):
        value = self.request.data.get("branch_id")
        return int(value) if str(value or "").isdigit() else None

    @property
    def me(self):
        return self.request.user.tenant_profile


def _entry_json(entry):
    return {"id": entry.id, "date": entry.date, "memo": entry.memo, "source_type": entry.source_type}


class AccountCreateView(_BooksWriteView):
    """POST /accounting/accounts/new/  {code, name, type, description?, is_cash?}"""

    def post(self, request):
        def create():
            acct = accounting_service.create_account(
                code=request.data.get("code"), name=request.data.get("name"), type=request.data.get("type"),
                description=request.data.get("description") or "", is_cash=bool(request.data.get("is_cash")),
            )
            return Response({"code": acct.code, "name": acct.name}, status=201)
        return self.dispatch_write(create)


class AccountDetailView(_BooksWriteView):
    """PATCH /accounting/accounts/<code>/ {name?, description?, is_active?}   DELETE → deleted | deactivated"""

    def patch(self, request, code):
        def update():
            acct = get_object_or_404(Account, code=code)
            accounting_service.update_account(
                acct, name=request.data.get("name"), description=request.data.get("description"),
                is_active=request.data.get("is_active"),
            )
            return Response({"code": acct.code, "name": acct.name, "is_active": acct.is_active})
        return self.dispatch_write(update)

    def delete(self, request, code):
        def remove():
            outcome = accounting_service.delete_account(get_object_or_404(Account, code=code))
            return Response({"result": outcome})
        return self.dispatch_write(remove)


class ManualJournalView(_BooksWriteView):
    """
    POST /accounting/journal/manual/  {date, memo, reference?, branch_id?, lines: [{account, debit, credit, memo}],
                                       replaces?: <entry id>}
    With replaces, the entry is an edit: the old staff entry is reversed on its own date and this one posted.
    """

    def post(self, request):
        def create():
            from finance.models.accounting import JournalEntry
            lines = request.data.get("lines")
            if not isinstance(lines, list):
                raise accounting_service.EntryError("Add the entry's lines.")
            kwargs = dict(date=self.entry_date(), memo=request.data.get("memo") or "", lines=lines,
                          reference=request.data.get("reference") or "", branch_id=self.branch_id(), created_by=self.me)
            replaces = request.data.get("replaces")
            if replaces:
                old = get_object_or_404(JournalEntry, pk=int(replaces) if str(replaces).isdigit() else 0)
                entry = accounting_service.replace_staff_entry(old, **kwargs)
            else:
                entry = accounting_service.post_manual_entry(**kwargs)
            return Response(_entry_json(entry), status=201)
        return self.dispatch_write(create)


class ReverseEntryView(_BooksWriteView):
    """
    POST /accounting/journal/<id>/reverse/  {memo?, on_original_date?} — manual, transfer and capital entries only.
    on_original_date: true deletes the entry in effect (the reversal cancels it in every period).
    """

    def post(self, request, pk):
        def run():
            from finance.models.accounting import JournalEntry
            entry = get_object_or_404(JournalEntry, pk=pk)
            rev = accounting_service.reverse_staff_entry(
                entry, created_by=self.me, memo=request.data.get("memo") or None,
                on_original_date=str(request.data.get("on_original_date")).lower() in ("true", "1"))
            return Response(_entry_json(rev), status=201)
        return self.dispatch_write(run)


class TransferView(_BooksWriteView):
    """POST /accounting/transfers/  {date, from_code, to_code, amount, memo?, reference?}"""

    def post(self, request):
        def run():
            entry = accounting_service.post_transfer(
                date=self.entry_date(), from_code=request.data.get("from_code"), to_code=request.data.get("to_code"),
                amount=request.data.get("amount"), memo=request.data.get("memo") or "",
                reference=request.data.get("reference") or "", branch_id=self.branch_id(), created_by=self.me,
            )
            return Response(_entry_json(entry), status=201)
        return self.dispatch_write(run)


class CapitalView(_BooksWriteView):
    """POST /accounting/capital/  {date, cash_code, amount, kind: capital|drawing, memo?, reference?}"""

    def post(self, request):
        def run():
            entry = accounting_service.post_capital(
                date=self.entry_date(), cash_code=request.data.get("cash_code"), amount=request.data.get("amount"),
                kind=request.data.get("kind") or "capital", memo=request.data.get("memo") or "",
                reference=request.data.get("reference") or "", branch_id=self.branch_id(), created_by=self.me,
            )
            return Response(_entry_json(entry), status=201)
        return self.dispatch_write(run)


_FAILURE_LABELS = {"disbursement": "Loan payout", "repayment": "Repayment", "write_off": "Write-off",
                   "loan_close": "Loan close-out", "rollover": "Rollover", "expense": "Expense", "payroll": "Payroll"}


class PostingFailuresView(_BooksWriteView):
    """
    GET  /accounting/posting-failures/        automatic entries that couldn't be recorded in the books
    POST /accounting/posting-failures/retry/  record them again
    """

    def get(self, request):
        from finance.models.accounting import PostingFailure
        if not accounting_service.is_enabled():
            return Response({"failures": []})
        rows = PostingFailure.objects.filter(resolved_at__isnull=True).order_by("-created_at")[:200]
        return Response({"failures": [
            {"id": f.pk, "kind": _FAILURE_LABELS.get(f.source_type, f.source_type), "source_id": f.source_id,
             "error": f.error[:300], "created_at": f.created_at} for f in rows]})

    def post(self, request):
        def run():
            posted, failing = accounting_service.retry_failed_postings()
            return Response({"posted": posted, "still_failing": [
                {"kind": _FAILURE_LABELS.get(f.source_type, f.source_type), "source_id": f.source_id, "error": msg[:300]}
                for f, msg in failing]})
        return self.dispatch_write(run)
