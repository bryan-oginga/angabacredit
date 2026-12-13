"""
Read a Loandisk export set — whatever mix of files the lender downloaded —
into plain Python records.

Files are recognised by their headers, not their names (Loandisk names quick
exports after the page title, e.g. "Brilio Admin.xlsx"). Accepted: .xlsx and
.csv exports, the per-loan schedule workbooks, and ZIPs of any of these
(nested ZIPs too — Loandisk's schedule download is a ZIP inside a ZIP).

Every cell is kept as exact text (phones, zip codes, KRA PINs and IDs keep
their characters); amounts and dates are parsed only where a field is read.
Quirks handled:
  - quick (DataTables) exports: title row above the header, totals footer row
  - schedule workbooks: loan terms in columns A-B, schedule in C-N; rows with
    no '#' are the repayments, with their principal/interest/fee/penalty split
  - dates are dd/mm/yyyy; comment / audit times are "24/10/2026 12:52pm"
"""
import csv
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook

ZERO = Decimal("0.00")
COMPONENTS = ("principal", "interest", "fees", "penalty")


class LoandiskFileError(Exception):
    pass


# ── Cell parsing ──────────────────────────────────────────────────────────────

def text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    return str(value).strip()


def amount(value):
    s = text(value).replace(",", "").replace("KES", "").strip()
    if s in ("", "-"):
        return None
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"not an amount: {value!r}")


def dmy(value):
    s = text(value)
    if not s:
        return None
    return datetime.strptime(s, "%d/%m/%Y").date()


def dmy_time(value):
    s = text(value).lower().replace(" ", "")
    if not s:
        return None
    for fmt in ("%d/%m/%Y%I:%M%p", "%d/%m/%Y%H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"not a date/time: {value!r}")


def rate_and_period(value):
    """'5%/Month' → (Decimal('5'), 'month'); '1%/Week' → (1, 'week'); '12' → (12, '')."""
    s = text(value).lower().replace(" ", "")
    m = re.match(r"^([\d.,]+)%?(?:/(day|week|month|year|loan))?$", s)
    if not m:
        return None, ""
    return Decimal(m.group(1).replace(",", "")), m.group(2) or ""


# ── Records ───────────────────────────────────────────────────────────────────

@dataclass
class Table:
    kind: str
    file: str
    header: list
    rows: list            # [(row_number, {header: text})]
    footer: list = field(default_factory=list)
    title: str = ""


@dataclass
class ScheduleRow:
    no: str
    date: date
    description: str
    principal: Decimal
    interest: Decimal
    fees: Decimal
    penalty: Decimal
    source_row: int
    raw: dict

    @property
    def due(self):
        return self.principal + self.interest + self.fees + self.penalty


@dataclass
class ScheduleRepayment:
    date: date
    description: str
    amount: Decimal
    principal: Decimal
    interest: Decimal
    fees: Decimal
    penalty: Decimal
    source_row: int
    raw: dict

    def split(self):
        return {c: getattr(self, c) for c in COMPONENTS}


@dataclass
class Schedule:
    loan_number: str
    file: str
    adjusted: bool                     # adjusted schedules carry the repayments
    terms: dict                        # left pane, verbatim text
    rows: list                         # [ScheduleRow]
    repayments: list                   # [ScheduleRepayment]
    totals: dict                       # "Total Due" / "Total Paid" / "Total Pending Due" → {component: Decimal}

    def term_amount(self, key):
        return amount(self.terms.get(key))


@dataclass
class LoandiskExport:
    tables: dict = field(default_factory=dict)        # kind → Table
    schedules: dict = field(default_factory=dict)     # loan # → Schedule (adjusted preferred)
    files: list = field(default_factory=list)         # [{"name", "sha256", "kind", "rows"}]
    warnings: list = field(default_factory=list)

    def table(self, kind):
        return self.tables.get(kind)

    def rows(self, kind):
        t = self.tables.get(kind)
        return t.rows if t else []


# ── File recognition ──────────────────────────────────────────────────────────

# kind → headers that must all be present. Checked in order; first match wins.
SIGNATURES = [
    ("borrowers_full", {"Borrower Id", "First Name", "Last Name", "Mobile"}),
    ("loans_full", {"Loan #", "Loan Status Name"}),
    ("loans_full", {"Loan #", "Loan Product", "Principal Amount"}),
    ("collateral_full", {"Collateral Type", "Collateral Value", "Loan #"}),
    ("guarantors", {"Full Name", "Guarantor in Loans#"}),
    ("repayments", {"Collection Date", "Loan#", "Amount"}),
    # Repayments → Export all pages (42 columns): "Loan #", "Total Paid Amount", "Repayment Method".
    ("repayments", {"Collection Date", "Loan #", "Total Paid Amount"}),
    ("loans", {"Released", "Loan#", "Principal", "Total Due", "Status"}),
    ("borrowers", {"Full Name", "Unique#", "Mobile"}),
    ("collateral", {"Borrower", "Name", "Model", "Serial Number"}),
    ("comments", {"Date", "Staff", "Comments", "Borrower"}),
    ("audit", {"Time", "Staff", "Category", "Message"}),
    ("all_entries", {"Date", "Type", "Transaction Details", "In", "Out"}),
]
# Kinds whose quick export ends with a totals row.
FOOTER_KINDS = {"borrowers", "loans", "repayments"}
# Full-export column names → the quick export's, so one reader serves both.
ALIASES = {"repayments": {"Loan #": "Loan#", "Total Paid Amount": "Amount", "Repayment Method": "Method"}}
# When both a quick export and the full export exist, the full one is used.
QUICK_FOR = {"borrowers": "borrowers_full", "collateral": "collateral_full", "loans": "loans_full"}


def _recognise(header):
    present = {h.strip() for h in header if h}
    for kind, needed in SIGNATURES:
        if needed <= present:
            return kind
    return None


def _is_footer(record, amount_cols):
    others = [k for k in record if k not in amount_cols]
    return all(not record[k] for k in others) and any(record.get(k) for k in amount_cols)


FOOTER_AMOUNTS = {
    "borrowers": {"Total Paid", "Open Loans Balance"},
    "loans": {"Principal", "Total Due", "Paid", "Balance"},
    "repayments": {"Amount"},
}


def _table_from_rows(name, raw_rows):
    """raw_rows: list of lists of text. Finds the header (row 1, or row 2 under a title)."""
    for idx in (0, 1):
        if idx >= len(raw_rows):
            break
        kind = _recognise(raw_rows[idx])
        if kind:
            header = [h.strip() for h in raw_rows[idx]]
            title = raw_rows[0][0] if idx == 1 and raw_rows[0] else ""
            rows, footer = [], []
            for n, values in enumerate(raw_rows[idx + 1:], start=idx + 2):
                values = list(values) + [""] * (len(header) - len(values))
                rec = {h: values[i] for i, h in enumerate(header) if h}
                for full_name, quick_name in ALIASES.get(kind, {}).items():
                    if full_name in rec and quick_name not in rec:
                        rec[quick_name] = rec[full_name]
                if not any(rec.values()):
                    continue
                if kind in FOOTER_KINDS and _is_footer(rec, FOOTER_AMOUNTS[kind]):
                    footer.append(rec)
                    continue
                rows.append((n, rec))
            return Table(kind=kind, file=name, header=header, rows=rows, footer=footer, title=title)
    return None


def _schedule_from_sheet(name, ws):
    raw = [[text(v) for v in r] for r in ws.iter_rows(values_only=True)]
    hdr_idx = next((i for i, r in enumerate(raw) if len(r) > 3 and r[2] == "#" and r[3] == "Date"), None)
    if hdr_idx is None or not any(r and r[0] == "Client Details" for r in raw[:hdr_idx]):
        return None
    header = raw[hdr_idx][2:]
    while header and not header[-1]:
        header.pop()
    terms = {"Full Name": raw[hdr_idx][1]}
    rows, repayments, totals = [], [], {}
    for n, r in enumerate(raw[hdr_idx + 1:], start=hdr_idx + 2):
        r = r + [""] * (2 + len(header) - len(r))
        if r[0]:
            terms[r[0]] = r[1]
        right = dict(zip(header, r[2:2 + len(header)]))
        if not any(right.values()):
            continue
        desc = right.get("Description", "")
        values = {c: amount(right.get(h)) or ZERO for c, h in
                  (("principal", "Principal"), ("interest", "Interest"), ("fees", "Fees"), ("penalty", "Penalty"))}
        if desc in ("Total Due", "Total Paid", "Total Pending Due") and not right.get("#"):
            totals[desc] = {**values, "due": amount(right.get("Due")), "paid": amount(right.get("Paid"))}
        elif right.get("#"):
            rows.append(ScheduleRow(no=right["#"], date=dmy(right["Date"]), description=desc, source_row=n,
                                    raw=right, **values))
        elif amount(right.get("Paid")) is not None:
            repayments.append(ScheduleRepayment(date=dmy(right["Date"]), description=desc,
                                                amount=amount(right["Paid"]), source_row=n, raw=right, **values))
        elif amount(right.get("Principal Balance")) is not None and not right.get("Date"):
            continue    # original schedules open with a principal-balance row
        else:
            raise LoandiskFileError(f"{name} row {n}: can't tell what this schedule row is.")
    number = text(terms.get("Loan #"))
    if not number:
        raise LoandiskFileError(f"{name}: schedule has no Loan #.")
    return Schedule(loan_number=number, file=name, adjusted="Paid" in header, terms=terms,
                    rows=rows, repayments=repayments, totals=totals)


def _read_xlsx(name, data):
    try:
        wb = load_workbook(io.BytesIO(data), read_only=False, data_only=True)
    except Exception as exc:
        raise LoandiskFileError(f"{name}: not a readable Excel file ({exc}).")
    ws = wb.worksheets[0]
    schedule = _schedule_from_sheet(name, ws)
    if schedule:
        return schedule
    return _table_from_rows(name, [[text(v) for v in r] for r in ws.iter_rows(values_only=True)])


def _read_csv(name, data):
    content = data.decode("utf-8-sig", errors="replace")
    return _table_from_rows(name, [[c.strip() for c in row] for row in csv.reader(io.StringIO(content))])


def _export_id(name):
    m = re.search(r"-(\d+)\.(csv|xlsx)$", name)
    return int(m.group(1)) if m else 0


def read_export(files) -> LoandiskExport:
    """files: iterable of (name, bytes). ZIPs are opened recursively."""
    export = LoandiskExport()
    found = {}            # kind → [Table]
    schedules = {}        # loan # → [Schedule]

    def visit(name, data):
        lower = name.lower()
        if lower.endswith(".zip"):
            try:
                zf = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile:
                raise LoandiskFileError(f"{name}: not a valid ZIP file.")
            for info in zf.infolist():
                if not info.is_dir():
                    visit(f"{name}/{info.filename}", zf.read(info))
            return
        if not lower.endswith((".xlsx", ".csv")):
            return
        parsed = _read_xlsx(name, data) if lower.endswith(".xlsx") else _read_csv(name, data)
        entry = {"name": name, "sha256": hashlib.sha256(data).hexdigest()}
        if isinstance(parsed, Schedule):
            entry.update(kind="schedule_adjusted" if parsed.adjusted else "schedule_original", rows=len(parsed.rows))
            schedules.setdefault(parsed.loan_number, []).append(parsed)
        elif isinstance(parsed, Table):
            entry.update(kind=parsed.kind, rows=len(parsed.rows))
            found.setdefault(parsed.kind, []).append(parsed)
        else:
            entry.update(kind="unrecognised", rows=0)
            export.warnings.append(f"{name}: not a Loandisk export we recognise — ignored.")
        export.files.append(entry)

    for name, data in files:
        visit(name, data)

    for kind, tables in found.items():
        # Same export twice (CSV + Excel of one page, or two "Export all pages"
        # runs): keep the newest by export id, preferring CSV (exact text).
        tables.sort(key=lambda t: (_export_id(t.file), t.file.lower().endswith(".csv")))
        chosen = tables[-1]
        export.tables[kind] = chosen
        for t in tables[:-1]:
            if len(t.rows) != len(chosen.rows):
                export.warnings.append(
                    f"{t.file} and {chosen.file} are both {kind} exports with different row counts "
                    f"({len(t.rows)} vs {len(chosen.rows)}); using {chosen.file}.")
    for quick, full in QUICK_FOR.items():
        if quick in export.tables and full in export.tables:
            export.tables[f"{quick}_quick"] = export.tables.pop(quick)

    for number, items in schedules.items():
        chosen = [s for s in items if s.adjusted] or items
        # The same schedule downloaded twice is one loan. Different borrowers under one Loan # are two
        # loans (Loandisk allows a duplicate number): keep both, as "<number>" and "<number>-2".
        by_name = {}
        for sched in chosen:
            by_name.setdefault(plain_name(sched.terms.get("Full Name", "")), sched)
        if len(by_name) == 1:
            export.schedules[number] = chosen[0]
            continue
        for i, name in enumerate(sorted(by_name)):
            export.schedules[number if i == 0 else f"{number}-{i + 1}"] = by_name[name]
        export.warnings.append(f"Loan # {number} is used by {len(by_name)} different loans "
                               f"({', '.join(sorted(by_name))}); imported as {number}"
                               + "".join(f", {number}-{i + 1}" for i in range(1, len(by_name))) + ".")
    return export


TITLE_WORDS = {"mr", "mrs", "ms", "miss", "dr", "prof", "eng", "rev", "hon", "mx"}


def plain_name(value) -> str:
    """'Mr.  ANTONY Nzuki' → 'antony nzuki': lower case, single spaces, no title."""
    words = re.sub(r"[.,]", " ", text(value)).lower().split()
    while words and words[0] in TITLE_WORDS:
        words = words[1:]
    return " ".join(words)


def read_dir(path) -> LoandiskExport:
    path = Path(path)
    return read_export((p.name, p.read_bytes()) for p in sorted(path.rglob("*")) if p.is_file())
