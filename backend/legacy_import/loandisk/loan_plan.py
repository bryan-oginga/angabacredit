"""
Per-loan decisions for an opening-balance migration, read from the workbook we
send the lender ("<lender> loans to migrate.xlsx") once they have filled it in:

  Running loans sheet:   Loan # · LendPoint status · LendPoint product
                         status: Active / Overdue / Defaulted / a Defaulted sub-status (Legal, Fraud…)
  Defaulted loans sheet: Loan # · LendPoint sub-status · Bring across? (yes / no)

Returns {loan #: {"status": ..., "product": ...}} for LoandiskMigration(loan_plan=...).
Headers are matched loosely, so a renamed column still reads.
"""
import io
import re

from openpyxl import load_workbook


def _col(header, *words):
    for i, h in enumerate(header):
        text = str(h or "").lower()
        if all(w in text for w in words):
            return i
    return None


def _text(value):
    return " ".join(str(value or "").split())


def read_loan_plan(source):
    """source: a path or the workbook's bytes."""
    wb = load_workbook(io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source,
                       read_only=True, data_only=True)
    plan = {}
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header = [str(h or "") for h in rows[0]]
        number = _col(header, "loan #")
        if number is None:
            continue
        status = _col(header, "lendpoint status")
        product = _col(header, "lendpoint product")
        bring = _col(header, "bring across")
        sub = _col(header, "sub-status")
        for row in rows[1:]:
            num = _text(row[number]) if number < len(row) else ""
            if not num:
                continue
            decision = {}
            if status is not None and _text(row[status]):
                decision["status"] = _text(row[status])
            if product is not None and _text(row[product]):
                name = _text(row[product])
                # "Item Loan (Julius to choose)" not chosen: leave it to the product mapping.
                if "to choose" not in name.lower():
                    decision["product"] = name
            if bring is not None:
                said = _text(row[bring]).lower()
                if said.startswith("n"):
                    decision["status"] = "no"
                elif said.startswith("y"):
                    decision["status"] = _text(row[sub]) if sub is not None and _text(row[sub]) else "yes"
            if decision:
                plan[num] = decision
    return plan


def _money(value):
    """A cell as Decimal: 260000, "260,000.00", "KES 260,000" → Decimal; blank/unreadable → None."""
    from decimal import Decimal, InvalidOperation
    if value is None or value == "":
        return None
    text = re.sub(r"[^\d.\-]", "", str(value))
    if not text or text in ("-", "."):
        return None
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _date(value):
    """A date cell: a real date, or dd/mm/yyyy text (Loandisk's format)."""
    from datetime import date, datetime
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def read_sign_off(source):
    """The opening-balance sign-off workbook the lender returns ("Opening balances" sheet):

      Loan # · LendPoint status · Principal owed · Interest owed · Fees owed · Penalty owed ·
      AGREED BALANCE · Signed off by

    Rows the lender added at the bottom (loans Loandisk shows as Fully Paid that are still owed)
    read the same way. Returns {loan #: {"signed_off": initials, "agreed": Decimal|None,
    "status": str, "split": {component: Decimal}}}. Formula/total rows are skipped.
    """
    wb = load_workbook(io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source,
                       read_only=True, data_only=True)
    out = {}
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header = [str(h or "") for h in rows[0]]
        number = _col(header, "loan #")
        agreed = _col(header, "agreed")
        if number is None or agreed is None:
            continue
        signed = _col(header, "signed off")
        status = _col(header, "lendpoint status")
        maturity = next((i for i, h in enumerate(header) if h.strip().lower() == "maturity"), None)
        parts = {c: _col(header, word, "owed") for c, word in
                 (("principal", "principal"), ("interest", "interest"), ("fees", "fees"), ("penalty", "penalty"))}
        cell = lambda row, i: row[i] if i is not None and i < len(row) else None  # noqa: E731
        for row in rows[1:]:
            num = _text(cell(row, number))
            if not num or num.upper() == "TOTAL" or not re.search(r"\d", num):
                continue
            entry = {"signed_off": _text(cell(row, signed)), "agreed": _money(cell(row, agreed)),
                     "split": {c: v for c, i in parts.items() if (v := _money(cell(row, i))) is not None}}
            if _text(cell(row, status)):
                entry["status"] = _text(cell(row, status))
            due = _date(cell(row, maturity))
            if due:
                entry["maturity"] = due
            out[num] = entry
    return out


def read_client_plan(source):
    """Clients sheet: Borrower Id · Mobile · Account manager (a LendPoint staff member's full name).
    Returns {borrower id: {"account_manager": name, "mobile": number}} — only what is filled in."""
    wb = load_workbook(io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source,
                       read_only=True, data_only=True)
    plan = {}
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header = [str(h or "") for h in rows[0]]
        ref, manager, mobile = _col(header, "borrower id"), _col(header, "account manager"), _col(header, "mobile")
        merge = next((i for i, h in enumerate(header) if h.lower().startswith("merge") and "note" not in h.lower()),
                     None)
        if ref is None or (manager is None and mobile is None and merge is None):
            continue
        for row in rows[1:]:
            key = _text(row[ref]) if ref < len(row) else ""
            if not key:
                continue
            entry = {}
            if manager is not None and manager < len(row) and _text(row[manager]):
                entry["account_manager"] = _text(row[manager])
            if mobile is not None and mobile < len(row) and _text(row[mobile]):
                value = _text(row[mobile])
                value = value[:-2] if value.endswith(".0") else value              # Excel number cells
                if value.isdigit() and len(value) == 9:
                    value = "0" + value                                             # Excel drops the leading 0
                entry["mobile"] = value
            if merge is not None and merge < len(row):
                said = _text(row[merge])
                m = re.match(r"(?i)merge\s+into\s+(\S+)", said)
                if m:
                    entry["merge_into"] = m.group(1)
            if entry:
                plan[key] = entry
    return plan
