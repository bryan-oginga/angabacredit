"""
Bulk import of an existing loan book — loans, their repayment schedules and
repayment history — from a CSV or Excel file.

Built for lenders migrating off another system (Loandisk first): the column
matcher accepts that system's export headers as well as our own template's,
so an export can usually be uploaded as-is.

Imported loans keep the source system's figures. Interest, fees and the
schedule come from the file and are never recomputed by our interest engine —
the source system supports interest methods and repayment cycles our loan
products don't (daily, reducing-balance annuity...), and a migrated loan must
show what the borrower actually agreed to.

Order: borrowers (Members → Bulk Upload) → loans → schedules (optional:
replaces the evenly-split schedule generated for each loan) → repayments.

Ledger rules:
  - Open loans get a DISBURSEMENT entry on their release date, and imported
    repayments go through the normal allocate → record_repayment path, so
    balances, reports and loan closure behave exactly like native loans.
  - Fully-paid loans are imported closed, with a paid schedule and no ledger
    entries — their payment history stays in the source system. Repayment
    rows for them are rejected rather than double-counting.
  - Nothing sends SMS/email: these are historic events.

Same flow as the member import: dry_run=True validates every row and saves
nothing; dry_run=False imports the valid rows and reports the rest. Each loan
(or each loan's schedule / each repayment) is saved in its own transaction,
so one bad row never rolls back the good ones.
"""
import csv
import io
import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from finance.models.general_ledger import GeneralLedger
from finance.services.general_ledger_service import GeneralLedgerService
from loans.models.loan_application import BALANCE_REMAINING_EXPR, LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_product import LoanProduct
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.services.repayment_schedule_service import LoanScheduleService
from members.models import Member
from members.utils.normalize_phone import normalize_phone
from settings.utils import tenant_localdate

logger = logging.getLogger("loans.bulk_import")

MAX_ROWS = 5000
LEDGER_ORIGIN = "bulk_import"
ZERO = Decimal("0.00")
CENT = Decimal("0.01")

KINDS = ("loans", "schedules", "repayments")


class BulkImportFileError(Exception):
    """The file itself can't be processed (wrong format, no header, too big)."""


# ─────────────────────────────────────────────────────────────────────────────
# Columns — key, template header, required, aliases (other systems' headers)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Column:
    key: str
    header: str
    required: bool = False
    aliases: tuple = ()
    note: str = ""


BORROWER_NOTE = "At least one of Borrower Phone / Membership Number / ID Number."

LOAN_COLUMNS = [
    Column("loan_number", "Loan Number", True,
           ("loan no", "loan id", "loan ref", "loan reference", "application ref", "loan account"),
           "Unique per loan, max 15 characters. Repayments and schedules link to loans by this."),
    Column("borrower_phone", "Borrower Phone", False,
           ("phone", "phone number", "mobile", "mobile no", "mobile number", "borrower mobile",
            "borrower mobile no", "borrower mobile number", "borrower phone number",
            "client mobile phone", "client phone"), BORROWER_NOTE),
    Column("borrower_number", "Membership Number", False,
           ("membership no", "member number", "member no", "borrower no", "borrower number",
            "unique no", "unique number", "borrower unique no", "borrower unique number",
            "client number", "client no", "customer number"), BORROWER_NOTE),
    Column("borrower_id", "ID Number", False,
           ("id no", "national id", "national id no", "national id number", "borrower id number"),
           BORROWER_NOTE),
    Column("borrower_name", "Borrower Name", False,
           ("borrower", "full name", "name", "client name", "member name", "customer name"),
           "For your reference only — borrowers are matched by phone / number / ID."),
    Column("loan_product", "Loan Product", False, ("product", "product name"),
           "Must match a loan product name here. Blank uses the default product chosen on upload."),
    Column("principal", "Principal", True,
           ("principal amount", "loan amount", "principal released", "amount released", "amount")),
    Column("release_date", "Release Date", False,
           ("released", "loan release date", "date released", "disbursement date", "disbursed on",
            "disbursed date", "disbursed"),
           "Required unless the loan is still pending."),
    Column("maturity_date", "Maturity Date", False,
           ("maturity", "loan maturity date", "end date", "expiry date", "final due date")),
    Column("interest_rate", "Interest %", False,
           ("interest pct", "interest rate", "interest rate pct", "loan interest pct", "rate")),
    Column("interest_amount", "Interest Amount", False,
           ("interest", "total interest", "loan interest"),
           "Give the interest amount, or Total Due, or Interest %."),
    Column("fees", "Fees", False, ("fee", "loan fees", "total fees", "processing fee", "processing fees")),
    Column("penalty", "Penalty", False, ("penalties", "total penalty", "late fees")),
    Column("total_due", "Total Due", False,
           ("due", "total repayment", "total amount due", "amount due", "total"),
           "Principal + interest + fees + penalty, for the whole loan."),
    Column("num_repayments", "Number of Repayments", False,
           ("no of repayments", "repayments", "installments", "number of installments",
            "no of installments", "num repayments"),
           "Blank uses the loan product's number of installments."),
    Column("repayment_cycle", "Repayment Cycle", False,
           ("cycle", "frequency", "repayment frequency", "installment frequency"),
           "Daily, Weekly, Biweekly, Monthly, Bimonthly, Quarterly or Lump Sum."),
    Column("status", "Status", False, ("loan status",),
           "Open / Current / Missed Repayment / Past Maturity / Defaulted → open; "
           "Fully Paid / Closed → closed; Written Off → written off; Processing / Pending → pending; "
           "Denied → rejected."),
    Column("branch", "Branch", False, ("branch name", "branch code"),
           "Branch name or code. Blank uses the borrower's branch."),
    Column("loan_officer", "Loan Officer", False, ("officer", "loan officer email", "officer email"),
           "Staff email or full name."),
]

SCHEDULE_COLUMNS = [
    Column("loan_number", "Loan Number", True, LOAN_COLUMNS[0].aliases),
    Column("due_date", "Due Date", True,
           ("date", "repayment date", "installment date", "installment due date")),
    Column("principal", "Principal", False, ("principal due", "principal amount")),
    Column("interest", "Interest", False, ("interest due", "interest amount")),
    Column("fees", "Fees", False, ("fees due", "fee")),
    Column("penalty", "Penalty", False, ("penalty due", "penalties")),
    Column("total_due", "Total Due", False,
           ("due", "amount due", "total", "installment amount", "amount"),
           "Give Total Due, or Principal + Interest (+ Fees)."),
]

REPAYMENT_COLUMNS = [
    Column("loan_number", "Loan Number", True, LOAN_COLUMNS[0].aliases),
    Column("amount", "Amount", True,
           ("amount paid", "paid", "repayment amount", "collection amount", "payment amount",
            "amount collected")),
    Column("payment_date", "Payment Date", True,
           ("date", "collection date", "repayment date", "paid on", "transaction date",
            "repayment collected date", "collected date")),
    Column("method", "Method", False, ("payment method", "repayment method", "mode", "payment mode")),
    Column("reference", "Reference", False,
           ("receipt", "receipt no", "transaction id", "ref", "mpesa code", "transaction code",
            "transaction ref", "receipt number")),
]

COLUMNS_BY_KIND = {"loans": LOAN_COLUMNS, "schedules": SCHEDULE_COLUMNS, "repayments": REPAYMENT_COLUMNS}

SAMPLE_ROWS = {
    "loans": {
        "loan_number": "1000001", "borrower_phone": "0712345678", "borrower_number": "",
        "borrower_id": "", "borrower_name": "Jane Doe", "loan_product": "Business Loan",
        "principal": 20000, "release_date": "2026-08-01", "maturity_date": "2026-10-31",
        "interest_rate": 10, "interest_amount": 2000, "fees": 500, "penalty": 0, "total_due": 22500,
        "num_repayments": 3, "repayment_cycle": "Monthly", "status": "Open", "branch": "",
        "loan_officer": "",
    },
    "schedules": {
        "loan_number": "1000001", "due_date": "2026-09-01", "principal": 6666.67,
        "interest": 666.67, "fees": 166.66, "penalty": 0, "total_due": 7500,
    },
    "repayments": {
        "loan_number": "1000001", "amount": 7500, "payment_date": "2026-09-01",
        "method": "M-Pesa", "reference": "SFK12AB34C",
    },
}


def _norm_header(value) -> str:
    """'Loan #' → 'loan no', 'Interest %' → 'interest pct', 'Borrower Mobile No.' → 'borrower mobile no'."""
    text = str(value or "").replace("*", "").replace("#", " no ").replace("%", " pct ").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _header_map(columns):
    mapping = {}
    for c in columns:
        for name in (c.header, c.key, *c.aliases):
            mapping.setdefault(_norm_header(name), c.key)
    return mapping


# ─────────────────────────────────────────────────────────────────────────────
# Template
# ─────────────────────────────────────────────────────────────────────────────

def build_template(kind: str) -> bytes:
    columns = COLUMNS_BY_KIND[kind]
    wb = Workbook()
    ws = wb.active
    ws.title = kind.capitalize()
    ws.append([c.header + (" *" if c.required else "") for c in columns])
    ws.append([SAMPLE_ROWS[kind].get(c.key, "") for c in columns])
    for idx, c in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=idx)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="194335")
        ws.column_dimensions[get_column_letter(idx)].width = max(14, len(c.header) + 4)
    ws.freeze_panes = "A2"

    notes = wb.create_sheet("Instructions")
    notes.append(["Column", "Required", "Notes", "Also accepted as header"])
    for cell in notes[1]:
        cell.font = Font(bold=True)
    for c in columns:
        notes.append([c.header, "Yes" if c.required else "", c.note, ", ".join(c.aliases)])
    notes.column_dimensions["A"].width = 24
    notes.column_dimensions["C"].width = 70
    notes.column_dimensions["D"].width = 60
    notes.append([])
    notes.append(["Row 2 of the first sheet is an example — replace or delete it. "
                  "Dates: YYYY-MM-DD or DD/MM/YYYY. CSV exports from your old system work too."])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ─────────────────────────────────────────────────────────────────────────────
# Reading
# ─────────────────────────────────────────────────────────────────────────────

def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def _raw_rows(uploaded_file):
    name = (getattr(uploaded_file, "name", "") or "").lower()
    if name.endswith(".xlsx"):
        try:
            wb = load_workbook(uploaded_file, read_only=True, data_only=True)
        except Exception:
            raise BulkImportFileError("That file could not be read as an Excel workbook.")
        return [tuple(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    if name.endswith(".csv"):
        raw = uploaded_file.read()
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        return [tuple(r) for r in csv.reader(io.StringIO(text))]
    raise BulkImportFileError("Upload a .csv or .xlsx file.")


def read_table(uploaded_file, kind, header_scan=5):
    columns = COLUMNS_BY_KIND[kind]
    header_map = _header_map(columns)
    required = {c.key for c in columns if c.required}
    rows = _raw_rows(uploaded_file)

    col_map, header_idx = None, 0
    for header_idx, values in enumerate(rows[:header_scan]):
        mapping = {}
        for idx, v in enumerate(values or ()):
            key = header_map.get(_norm_header(v))
            if key and key not in mapping.values():
                mapping[idx] = key
        if required <= set(mapping.values()):
            col_map = mapping
            break
    if not col_map:
        missing = ", ".join(c.header for c in columns if c.required)
        raise BulkImportFileError(
            f"Couldn't find the header row. The file needs these columns: {missing}. "
            "Download the template to see every accepted column name."
        )

    sample = SAMPLE_ROWS[kind]
    out = []
    for row_no, values in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        record = {key: _cell_text(values[idx]) if idx < len(values) else "" for idx, key in col_map.items()}
        if not any(record.values()):
            continue
        if all(record.get(k, "") == _cell_text(v) for k, v in sample.items() if k in record):
            continue  # the template's example row, left in
        out.append((row_no, record))
        if len(out) > MAX_ROWS:
            raise BulkImportFileError(f"Too many rows — the limit is {MAX_ROWS} per file. Split it up.")
    return out, set(col_map.values())


# ─────────────────────────────────────────────────────────────────────────────
# Value parsing
# ─────────────────────────────────────────────────────────────────────────────

def _money(text, label, errors, required=False):
    cleaned = re.sub(r"(?i)kshs|ksh|kes|ugx|tzs|usd|[\s,$]", "", text or "")
    if not cleaned:
        if required:
            errors.append(f"{label}: required.")
        return None
    try:
        value = Decimal(cleaned).quantize(CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        errors.append(f"{label}: '{text}' is not a number.")
        return None
    if value < 0:
        errors.append(f"{label}: can't be negative.")
        return None
    return value


_DATE_FORMATS = {
    "dmy": ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y"),
    "mdy": ("%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y"),
}
_UNAMBIGUOUS = ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%d %b %Y", "%d-%b-%Y", "%d %B %Y",
                "%b %d, %Y", "%B %d, %Y", "%d-%b-%y")


def _date(text, label, errors, date_order, required=False):
    text = (text or "").strip()
    if not text:
        if required:
            errors.append(f"{label}: required.")
        return None
    for fmt in _UNAMBIGUOUS + _DATE_FORMATS.get(date_order, _DATE_FORMATS["dmy"]):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    errors.append(f"{label}: '{text}' is not a date we recognise (use YYYY-MM-DD or DD/MM/YYYY).")
    return None


def _int(text, label, errors):
    if not text:
        return None
    try:
        value = int(Decimal(text.replace(",", "")))
    except (InvalidOperation, ValueError):
        errors.append(f"{label}: '{text}' is not a whole number.")
        return None
    if value < 1:
        errors.append(f"{label}: must be at least 1.")
        return None
    return value


STATUS_MAP = {
    LoanApplication.LoanStatus.ACTIVE: (
        "open", "current", "active", "disbursed", "missed repayment", "missed repayments", "arrears",
        "in arrears", "past maturity", "overdue", "restructured", "defaulted", "default",
        "credit counseling", "collector", "legal",
    ),
    LoanApplication.LoanStatus.WRITTEN_OFF: ("written off", "write off", "written-off", "bad debt"),
    LoanApplication.LoanStatus.CLOSED: ("fully paid", "paid", "closed", "completed", "settled", "cleared"),
    LoanApplication.LoanStatus.PENDING: ("processing", "pending", "pending approval", "new", "approved"),
    LoanApplication.LoanStatus.REJECTED: ("denied", "rejected", "declined", "cancelled", "canceled"),
}
_STATUS_LOOKUP = {name: status for status, names in STATUS_MAP.items() for name in names}
# Statuses whose loans still owe money (open, or written off but recoverable).
OWING = (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.WRITTEN_OFF)
# Imported as open (there's no "defaulted" status) but flagged so staff review them.
_REVIEW_STATUSES = {"defaulted", "default", "legal", "collector"}

# (days, months) step per installment; (0, 0) = lump sum.
CYCLES = {
    "daily": (1, 0), "day": (1, 0),
    "weekly": (7, 0), "week": (7, 0),
    "biweekly": (14, 0), "bi weekly": (14, 0), "fortnightly": (14, 0), "every 2 weeks": (14, 0),
    "every 4 weeks": (28, 0),
    "monthly": (0, 1), "month": (0, 1),
    "bimonthly": (0, 2), "bi monthly": (0, 2), "every 2 months": (0, 2),
    "quarterly": (0, 3),
    "every 6 months": (0, 6), "semi annual": (0, 6), "half yearly": (0, 6),
    "yearly": (0, 12), "annually": (0, 12),
    "lump sum": (0, 0), "lumpsum": (0, 0), "once": (0, 0), "one off": (0, 0), "bullet": (0, 0),
}


def _q(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _aware(d: date) -> datetime:
    return timezone.make_aware(datetime.combine(d, time(12, 0)))


def _flatten(exc) -> list:
    detail = getattr(exc, "message_dict", None)
    if detail:
        return [f"{k}: {'; '.join(v)}" if k != "__all__" else "; ".join(v) for k, v in detail.items()]
    messages = getattr(exc, "messages", None)
    return list(messages) if messages else [str(exc)]


@dataclass
class RowResult:
    row: int
    loan_number: str
    label: str = ""          # borrower name / due date / amount — shown in the preview
    status: str = "valid"    # valid | error | imported
    errors: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def as_dict(self):
        return {"row": self.row, "loan_number": self.loan_number, "label": self.label,
                "status": self.status, "errors": self.errors, "notes": self.notes}


# ─────────────────────────────────────────────────────────────────────────────
# Service
# ─────────────────────────────────────────────────────────────────────────────

class LoanBulkImportService:

    def __init__(self, request, *, date_order="dmy", default_product_id=None, source="loandisk"):
        self.request = request
        self.date_order = date_order if date_order in _DATE_FORMATS else "dmy"
        self.default_product_id = default_product_id
        self.source = (re.sub(r"[^a-z0-9_]", "", (source or "").lower()) or "import")[:30]
        self.today = tenant_localdate()
        self.performed_by = getattr(request.user, "email", None) or str(request.user)

    def run(self, uploaded_file, kind, dry_run=True):
        if kind not in KINDS:
            raise BulkImportFileError("Unknown import type.")
        records, present = read_table(uploaded_file, kind)
        if not records:
            raise BulkImportFileError("The file has no data rows.")
        results = getattr(self, f"_run_{kind}")(records, present, dry_run)
        results.sort(key=lambda r: r.row)
        summary = {
            "total": len(results),
            "valid": sum(r.status in ("valid", "imported") for r in results),
            "errors": sum(r.status == "error" for r in results),
            "imported": sum(r.status == "imported" for r in results),
        }
        return {"dry_run": dry_run, "kind": kind, "summary": summary, "rows": [r.as_dict() for r in results]}

    # ── Lookups ────────────────────────────────────────────────────────────────

    def _member_index(self):
        by_phone, by_number, by_id = {}, {}, {}
        for m in Member.objects.select_related("tenant_user"):
            phone = m.tenant_user.phone_number if m.tenant_user else ""
            if phone:
                by_phone[phone] = m
            if m.membership_number:
                by_number[m.membership_number.strip().lower()] = m
            if m.id_number:
                by_id[m.id_number.strip().lower()] = m
        return by_phone, by_number, by_id

    @staticmethod
    def _loans_by_number(numbers):
        return {
            l.application_ref: l
            for l in LoanApplication.objects.select_related("applicant", "loan_product")
            .filter(application_ref__in=list(numbers))
        }

    # ── Loans ──────────────────────────────────────────────────────────────────

    def _run_loans(self, records, present, dry_run):
        from branch.models import Branch
        from tenant_accounts.models import TenantUser

        by_phone, by_number, by_id = self._member_index()
        products = {p.name.strip().lower(): p for p in LoanProduct.objects.all() if p.name}
        default_product = (
            LoanProduct.objects.filter(pk=self.default_product_id).first() if self.default_product_id else None
        )
        branches = {}
        for b in Branch.objects.all():
            branches[b.name.strip().lower()] = b
            branches[b.code.strip().lower()] = b
        officers = {}
        for u in TenantUser.objects.exclude(role="member"):
            if u.email:
                officers[u.email.strip().lower()] = u
            officers[" ".join(f"{u.first_name} {u.last_name}".lower().split())] = u
        existing = set(
            LoanApplication.objects.filter(
                application_ref__in=[r.get("loan_number", "") for _, r in records]
            ).values_list("application_ref", flat=True)
        )

        results, seen = [], {}
        for row_no, rec in records:
            number = rec.get("loan_number", "")
            result = RowResult(row=row_no, loan_number=number, label=rec.get("borrower_name", ""))
            errors, notes = [], []

            # Loan number
            if not number:
                errors.append("Loan Number: required.")
            elif len(number) > 15:
                errors.append("Loan Number: max 15 characters.")
            elif number in existing:
                errors.append("Loan Number: a loan with this number already exists (already imported?).")
            elif number in seen:
                errors.append(f"Loan Number: same as row {seen[number]} in this file.")
            else:
                seen[number] = row_no

            # Borrower
            member = None
            phone = rec.get("borrower_phone", "")
            if phone:
                normalized = normalize_phone(phone)
                member = by_phone.get(normalized) if not normalized.startswith("Invalid") else None
            if member is None and rec.get("borrower_number"):
                member = by_number.get(rec["borrower_number"].strip().lower())
            if member is None and rec.get("borrower_id"):
                member = by_id.get(rec["borrower_id"].strip().lower())
            if member is None:
                given = phone or rec.get("borrower_number") or rec.get("borrower_id")
                errors.append(
                    f"Borrower: no member found for '{given}' — import borrowers first (Members → Bulk Upload)."
                    if given else "Borrower: give a Borrower Phone, Membership Number or ID Number."
                )
            elif not result.label:
                result.label = member.full_name

            # Product
            product_name = rec.get("loan_product", "").strip().lower()
            product = products.get(product_name) if product_name else None
            if product is None:
                if default_product:
                    product = default_product
                    if product_name:
                        notes.append(f"Product '{rec['loan_product']}' not found — using {default_product.name}.")
                else:
                    errors.append(
                        f"Loan Product: '{rec.get('loan_product')}' doesn't match any product — create it, "
                        "or choose a default product on upload." if product_name
                        else "Loan Product: blank — choose a default product on upload."
                    )

            # Status
            raw_status = _norm_header(rec.get("status", ""))
            status = _STATUS_LOOKUP.get(raw_status)
            if raw_status and status is None:
                errors.append(f"Status: '{rec['status']}' not recognised.")
            if raw_status in _REVIEW_STATUSES:
                notes.append(f"'{rec['status']}' imported as open and flagged for review.")

            # Money
            principal = _money(rec.get("principal"), "Principal", errors, required=True)
            if principal is not None and principal <= 0:
                errors.append("Principal: must be greater than zero.")
            fees = _money(rec.get("fees"), "Fees", errors) or ZERO
            penalty = _money(rec.get("penalty"), "Penalty", errors) or ZERO
            interest = _money(rec.get("interest_amount"), "Interest Amount", errors)
            total_due = _money(rec.get("total_due"), "Total Due", errors)
            rate = _money(rec.get("interest_rate"), "Interest %", errors)
            if principal and interest is None:
                if total_due is not None:
                    interest = total_due - principal - fees - penalty
                    if interest < 0:
                        errors.append(
                            f"Total Due ({total_due:,}) is less than principal + fees + penalty — check the columns."
                        )
                elif rate is not None:
                    interest = _q(principal * rate / 100)
                else:
                    errors.append("Interest: give Interest Amount, Total Due or Interest %.")

            # Dates
            release = _date(rec.get("release_date"), "Release Date", errors, self.date_order)
            maturity = _date(rec.get("maturity_date"), "Maturity Date", errors, self.date_order)
            if status is None:
                status = LoanApplication.LoanStatus.ACTIVE if release else LoanApplication.LoanStatus.PENDING
            is_live = status in (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.CLOSED,
                                 LoanApplication.LoanStatus.WRITTEN_OFF)
            if is_live and release is None and "Release Date: required." not in errors:
                errors.append("Release Date: required for open and closed loans.")
            if release and release > self.today:
                errors.append("Release Date: is in the future.")
            if release and maturity and maturity < release:
                errors.append("Maturity Date: is before the release date.")

            # Schedule shape
            num = _int(rec.get("num_repayments", ""), "Number of Repayments", errors)
            cycle_text = _norm_header(rec.get("repayment_cycle", ""))
            cycle = CYCLES.get(cycle_text) if cycle_text else None
            if cycle_text and cycle is None:
                errors.append(f"Repayment Cycle: '{rec['repayment_cycle']}' not recognised.")

            # Branch / officer
            branch = None
            if rec.get("branch"):
                branch = branches.get(rec["branch"].strip().lower())
                if branch is None:
                    errors.append(f"Branch: '{rec['branch']}' not found.")
            officer = None
            if rec.get("loan_officer"):
                officer = officers.get(" ".join(rec["loan_officer"].lower().split()))
                if officer is None:
                    notes.append(f"Loan officer '{rec['loan_officer']}' not found — left unassigned.")

            result.notes = notes
            if errors:
                result.status, result.errors = "error", errors
                results.append(result)
                continue
            if dry_run:
                results.append(result)
                continue

            try:
                with transaction.atomic():
                    self._create_loan(
                        number=number, member=member, product=product, status=status,
                        principal=principal, interest=interest, fees=fees, penalty=penalty, rate=rate,
                        release=release, maturity=maturity, num=num, cycle=cycle,
                        branch=branch, officer=officer, needs_review=raw_status in _REVIEW_STATUSES,
                        source_status=rec.get("status", ""),
                    )
                result.status = "imported"
            except Exception as exc:
                logger.warning("[LoanImport] row %s (%s) failed: %s", row_no, number, exc)
                result.status, result.errors = "error", _flatten(exc)
            results.append(result)
        return results

    def _create_loan(self, *, number, member, product, status, principal, interest, fees, penalty,
                     rate, release, maturity, num, cycle, branch, officer, needs_review, source_status):
        effective_rate = rate if rate else (_q(interest / principal * 100) if principal else None)
        released_at = _aware(release) if release else None
        total = _q(principal + interest + fees)

        loan = LoanApplication(
            application_ref=number,
            applicant=member,
            loan_product=product,
            branch=branch,
            assigned_officer=officer,
            principal_amount=principal,
            interest_rate=effective_rate or None,
            loan_yield=interest,
            processing_fee=fees,
            legal_fee=ZERO,
            legal_fee_rate=ZERO,
            total_repayment=total,
            net_disbursement=principal,
            # Pending/rejected loans owe nothing yet — approving a pending one later
            # recomputes everything through the normal approval flow.
            outstanding_balance=total + penalty if status in OWING else ZERO,
            loan_penalty=penalty,
            loan_status=status,
            approval_date=released_at,
            disbursement_date=released_at,
            needs_review=needs_review,
            imported_from=self.source,
            imported_on=self.today,
            # Written off in the old system: the write-off date isn't in the export, so it's the import day.
            written_off_on=self.today if status == LoanApplication.LoanStatus.WRITTEN_OFF else None,
            written_off_amount=total + penalty if status == LoanApplication.LoanStatus.WRITTEN_OFF else None,
        )
        loan.save(skip_conflict_check=True)
        if released_at:
            # application_date is auto_now_add — backdate it to keep reports' date ranges honest.
            LoanApplication.objects.filter(pk=loan.pk).update(application_date=released_at)

        if status in (*OWING, LoanApplication.LoanStatus.CLOSED):
            rows = self._generate_schedule(loan, total, penalty, release, maturity, num, cycle)
            loan.due_date = rows[-1].due_date
            if status == LoanApplication.LoanStatus.CLOSED:
                loan.outstanding_balance = ZERO
                loan.payment_complete = True
            loan.save(update_fields=["due_date", "outstanding_balance", "payment_complete"])

        if status == LoanApplication.LoanStatus.ACTIVE:
            GeneralLedgerService.record_disbursement(
                member=member, loan=loan, amount=loan.disbursement_amount,
                description=f"Imported loan disbursement: {number}",
                ledger_origin=LEDGER_ORIGIN, transaction_date=released_at,
            )

        LoanAuditLog.record(
            loan=loan,
            event_type=LoanAuditLog.EventType.DISBURSED if released_at else LoanAuditLog.EventType.STATUS_CHANGED,
            description=(
                f"Imported from {self.source}. Principal: {principal} | Interest: {interest} | Fees: {fees} | "
                f"Penalty: {penalty} | Status in source: {source_status or '—'}"
            ),
            amount=total,
            performed_by=self.performed_by,
            metadata={"bulk_import": True, "source": self.source},
        )
        return loan

    @staticmethod
    def _generate_schedule(loan, total, penalty, release, maturity, num, cycle):
        """Even split of the loan's total over its installments; penalty sits on the first one."""
        product = loan.loan_product
        if cycle is None:
            if product.loan_type == LoanProduct.LoanType.BULLET:
                cycle = (0, 0)
            elif product.duration_unit == LoanProduct.DurationUnit.CALENDAR_MONTH and product.installment_frequency >= 28:
                cycle = (0, product.installment_frequency // 28 or 1)
            else:
                cycle = (product.installment_frequency or 7, 0)
        days, months = cycle
        if (days, months) == (0, 0):
            num = 1
        num = num or (product.installments if product.loan_type != LoanProduct.LoanType.BULLET else 1) or 1

        if num == 1 and maturity:
            dates = [maturity]
        elif (days, months) == (0, 0):
            dates = [maturity or product.calculate_due_date(release)]
        else:
            dates = [release + timedelta(days=days * i) + relativedelta(months=months * i) for i in range(1, num + 1)]
            if maturity:
                dates[-1] = max(maturity, dates[-2] if len(dates) > 1 else release)

        n = len(dates)
        base = _q(total / n)
        closed = loan.loan_status == LoanApplication.LoanStatus.CLOSED
        rows, accumulated = [], ZERO
        for i, due in enumerate(dates, start=1):
            amount = total - accumulated if i == n else base
            accumulated += amount
            row_penalty = penalty if i == 1 else ZERO
            rows.append(LoanRepaymentSchedule(
                loan=loan, installment_number=i, due_date=due, amount_due=amount,
                penalty_amount=row_penalty,
                amount_paid=amount + row_penalty if closed else ZERO,
                is_paid=closed, paid_on=min(due, loan.imported_on) if closed else None,
            ))
        LoanRepaymentSchedule.objects.bulk_create(rows)
        return rows

    # ── Schedules ──────────────────────────────────────────────────────────────

    def _run_schedules(self, records, present, dry_run):
        loans = self._loans_by_number({r.get("loan_number", "") for _, r in records})
        paid_loans = set(
            LoanRepaymentSchedule.objects.filter(loan__in=loans.values(), amount_paid__gt=0)
            .exclude(loan__loan_status=LoanApplication.LoanStatus.CLOSED)
            .values_list("loan_id", flat=True)
        )

        parsed = defaultdict(list)   # loan_number -> [(row_no, result, values)]
        results = []
        for row_no, rec in records:
            number = rec.get("loan_number", "")
            errors = []
            due = _date(rec.get("due_date"), "Due Date", errors, self.date_order, required=True)
            principal = _money(rec.get("principal"), "Principal", errors)
            interest = _money(rec.get("interest"), "Interest", errors)
            fees = _money(rec.get("fees"), "Fees", errors) or ZERO
            penalty = _money(rec.get("penalty"), "Penalty", errors) or ZERO
            total = _money(rec.get("total_due"), "Total Due", errors)
            if total is not None:
                amount_due = total - penalty if "penalty" in present and total >= penalty else total
            elif principal is not None or interest is not None:
                amount_due = (principal or ZERO) + (interest or ZERO) + fees
            else:
                amount_due = None
                errors.append("Amount: give Total Due, or Principal and Interest.")
            if amount_due is not None and amount_due + penalty <= 0:
                errors.append("Amount: installment can't be zero.")

            loan = loans.get(number)
            if loan is None:
                errors.append("Loan Number: no such loan — import the loans first.")
            elif not loan.imported_from:
                errors.append("Loan Number: only imported loans' schedules can be replaced.")
            elif loan.id in paid_loans:
                errors.append("Loan already has repayments — import schedules before repayments.")

            result = RowResult(row=row_no, loan_number=number,
                               label=f"{due or rec.get('due_date', '')} · {amount_due or ''}")
            if errors:
                result.status, result.errors = "error", errors
            parsed[number].append((row_no, result, (due, amount_due, interest, penalty)))
            results.append(result)

        for number, items in parsed.items():
            bad = [r.row for _, r, _ in items if r.status == "error"]
            if bad:
                for _, r, _ in items:
                    if r.status != "error":
                        r.status = "error"
                        r.errors = [f"Not imported — row(s) {', '.join(map(str, bad))} of this loan have errors."]
                continue
            if dry_run:
                continue
            loan = loans[number]
            try:
                with transaction.atomic():
                    self._replace_schedule(loan, [v for _, _, v in items], "interest" in present)
                for _, r, _ in items:
                    r.status = "imported"
            except Exception as exc:
                logger.warning("[LoanImport] schedule for %s failed: %s", number, exc)
                for _, r, _ in items:
                    r.status, r.errors = "error", _flatten(exc)
        return results

    def _replace_schedule(self, loan, values, has_interest):
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        closed = loan.loan_status == LoanApplication.LoanStatus.CLOSED
        values = sorted(values, key=lambda v: v[0])
        loan.repayment_schedule.all().delete()
        rows = []
        for i, (due, amount_due, _interest, penalty) in enumerate(values, start=1):
            rows.append(LoanRepaymentSchedule(
                loan=loan, installment_number=i, due_date=due, amount_due=amount_due,
                penalty_amount=penalty,
                amount_paid=amount_due + penalty if closed else ZERO,
                is_paid=closed, paid_on=min(due, loan.imported_on or self.today) if closed else None,
            ))
        LoanRepaymentSchedule.objects.bulk_create(rows)

        loan.total_repayment = _q(sum(v[1] for v in values))
        loan.loan_penalty = _q(sum(v[3] for v in values))
        if has_interest:
            loan.loan_yield = _q(sum(v[2] or ZERO for v in values))
        loan.due_date = values[-1][0]
        loan.save(update_fields=["total_repayment", "loan_penalty", "loan_yield", "due_date"])
        if not closed:
            loan.recalculate_outstanding_balance()
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED,
            description=f"Repayment schedule replaced from import ({len(rows)} installments).",
            amount=loan.total_repayment, performed_by=self.performed_by,
            metadata={"bulk_import": True, "source": self.source},
        )

    # ── Repayments ─────────────────────────────────────────────────────────────

    def _run_repayments(self, records, present, dry_run):
        loans = self._loans_by_number({r.get("loan_number", "") for _, r in records})
        # Remaining balance per loan, decremented as rows are validated so a
        # file that overpays a loan is caught in the preview, not halfway in.
        remaining = {
            row["loan_id"]: _q(row["bal"])
            for row in LoanRepaymentSchedule.objects.filter(loan__in=loans.values(), is_paid=False)
            .values("loan_id").annotate(bal=Sum(BALANCE_REMAINING_EXPR))
        }
        # Already-imported payments, for re-upload protection: key → count in DB.
        already = defaultdict(int)
        for row in (
            GeneralLedger.objects.filter(loan_application__in=loans.values(), ledger_origin=LEDGER_ORIGIN,
                                         entry_type=GeneralLedger.EntryType.CREDIT)
            .values("loan_application_id", "transaction_date__date", "amount").annotate(n=Count("id"))
        ):
            already[(row["loan_application_id"], row["transaction_date__date"], _q(row["amount"]))] = row["n"]

        parsed = []
        for row_no, rec in records:
            number = rec.get("loan_number", "")
            errors = []
            amount = _money(rec.get("amount"), "Amount", errors, required=True)
            if amount is not None and amount <= 0:
                errors.append("Amount: must be greater than zero.")
            paid_on = _date(rec.get("payment_date"), "Payment Date", errors, self.date_order, required=True)
            if paid_on and paid_on > self.today:
                errors.append("Payment Date: is in the future.")
            loan = loans.get(number)
            if loan is None:
                errors.append("Loan Number: no such loan — import the loans first.")
            elif loan.loan_status == LoanApplication.LoanStatus.CLOSED and loan.imported_from:
                errors.append("Loan was imported as fully paid — its payment history stays in the old system.")
            elif loan.loan_status not in (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED,
                                          LoanApplication.LoanStatus.WRITTEN_OFF):
                errors.append(f"Loan is {loan.loan_status} — only open loans can take repayments.")
            elif paid_on and loan.disbursement_date and paid_on < loan.disbursement_date.date():
                errors.append("Payment Date: before the loan was released — check the date format.")
            result = RowResult(row=row_no, loan_number=number,
                               label=f"{paid_on or rec.get('payment_date', '')} · {amount or ''}")
            parsed.append((row_no, rec, result, errors, loan, amount, paid_on))

        # Chronological, so each payment settles installments in the order it really happened.
        parsed.sort(key=lambda p: (p[6] or date.max, p[0]))
        seen = defaultdict(int)
        results = []
        for row_no, rec, result, errors, loan, amount, paid_on in parsed:
            results.append(result)
            if not errors:
                key = (loan.id, paid_on, amount)
                seen[key] += 1
                if seen[key] <= already[key]:
                    errors.append("Already imported (same loan, date and amount) — skipped.")
                else:
                    left = remaining.get(loan.id, ZERO)
                    if amount > left + CENT:
                        errors.append(f"More than the loan's remaining balance ({left:,}) at this point.")
                    else:
                        remaining[loan.id] = left - amount
            if errors:
                result.status, result.errors = "error", errors
                continue
            if dry_run:
                continue
            try:
                with transaction.atomic():
                    self._record_repayment(loan, amount, paid_on, rec)
                result.status = "imported"
            except Exception as exc:
                logger.warning("[LoanImport] repayment row %s (%s) failed: %s", row_no, loan.application_ref, exc)
                result.status, result.errors = "error", _flatten(exc)
                remaining[loan.id] = remaining.get(loan.id, ZERO) + amount
        return results

    def _record_repayment(self, loan, amount, paid_on, rec):
        method = rec.get("method", "") or "import"
        reference = rec.get("reference", "")[:100]
        LoanScheduleService.allocate_payment(loan=loan, amount=amount, payment_date=paid_on)
        GeneralLedgerService.record_repayment(
            member=loan.applicant, loan=loan, amount=amount,
            description=f"Imported repayment via {method}",
            transaction_date=_aware(paid_on),
            transaction_type=GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ledger_origin=LEDGER_ORIGIN,
            reference=reference or loan.application_ref,
            notify=False,
        )
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.REPAYMENT,
            description=f"Imported repayment of {amount} on {paid_on} ({method}){' ref ' + reference if reference else ''}.",
            amount=amount, performed_by=self.performed_by,
            metadata={"bulk_import": True, "source": self.source, "method": method, "reference": reference},
        )
