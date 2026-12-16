"""
Bulk member upload from an Excel workbook.

Text details only — personal, employment, next of kin, guarantor. Files
(ID scans, photos, collateral) are added per member afterwards from the
member's page. Every row goes through AddMemberSerializer, the exact same
validation and creation path as the single "Add Member" form, so an
imported member is indistinguishable from a hand-registered one.

Flow: the admin uploads with dry_run=True to get a per-row preview, then
uploads again with dry_run=False. Valid rows are imported, invalid rows are
skipped and reported — each row runs in its own savepoint, so one bad row
never rolls back the good ones.
"""
import csv
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from members.models import Member
from members.models.member_gaurantor import RELATIONSHIP_CHOICES
from members.models.member_next_of_kin import RELATIONSHIP_CHOICES as NOK_RELATIONSHIP_CHOICES
from members.utils.normalize_phone import normalize_phone

logger = logging.getLogger("members")

MAX_ROWS = 1000
DATA_SHEET = "Members"

EMPLOYMENT_TYPES = ["employed", "self_employed", "farmer", "unemployed"]
RELATIONSHIPS = [value for value, _ in RELATIONSHIP_CHOICES]
NOK_RELATIONSHIPS = [value for value, _ in NOK_RELATIONSHIP_CHOICES]
YES_NO = ["Yes", "No"]


@dataclass(frozen=True)
class Column:
    key: str
    header: str
    group: str
    required: bool = False
    note: str = ""
    choices: tuple = ()
    width: int = 18


COLUMNS = [
    # Personal
    Column("first_name", "First Name", "Personal", True, width=16),
    Column("middle_name", "Middle Name", "Personal", width=16),
    Column("last_name", "Last Name", "Personal", True, width=16),
    Column("phone_number", "Phone Number", "Personal", True,
           "07XXXXXXXX or +2567XXXXXXXX. Must be unique in the organization.", width=18),
    Column("email", "Email", "Personal", note="Optional. Must be unique if given.", width=26),
    Column("id_number", "ID Number", "Personal", width=14),
    Column("city", "City", "Personal", width=14),
    Column("town", "Town", "Personal", width=14),
    Column("landmark", "Landmark", "Personal", width=16),
    Column("registration_fee_paid", "Registration Fee Paid", "Personal",
           note="Yes or No. Defaults to No.", choices=tuple(YES_NO), width=14),
    # Employment
    Column("employment_type", "Employment Type", "Employment",
           note="employed, self_employed, farmer or unemployed.", choices=tuple(EMPLOYMENT_TYPES), width=16),
    Column("employer_name", "Employer / Business Name", "Employment", width=22),
    Column("monthly_income", "Monthly Income", "Employment", note="Number only, e.g. 25000.", width=14),
    # Next of kin
    Column("nok_full_name", "Next of Kin Full Name", "Next of Kin",
           note="If filled, relationship and phone are required too.", width=22),
    Column("nok_relationship", "Next of Kin Relationship", "Next of Kin",
           choices=tuple(NOK_RELATIONSHIPS), width=16),
    Column("nok_phone", "Next of Kin Phone", "Next of Kin", width=18),
    Column("nok_address", "Next of Kin Address", "Next of Kin", width=20),
    # Guarantor
    Column("guarantor_full_name", "Guarantor Full Name", "Guarantor", width=22),
    Column("guarantor_phone", "Guarantor Phone", "Guarantor", width=18),
    Column("guarantor_relationship", "Guarantor Relationship", "Guarantor",
           choices=tuple(RELATIONSHIPS), width=16),
    Column("guarantor_id_number", "Guarantor ID Number", "Guarantor", width=16),
    Column("guarantor_address", "Guarantor Address", "Guarantor", width=20),
]

def _norm_header(value) -> str:
    """'Mobile No.' → 'mobile no', 'Unique #' → 'unique no' — case/punctuation-insensitive matching."""
    text = str(value or "").replace("*", "").replace("#", " no ").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


HEADER_TO_KEY = {_norm_header(c.header): c.key for c in COLUMNS}
# Accept the raw keys as headers too, for anyone building the file by hand.
HEADER_TO_KEY.update({_norm_header(c.key): c.key for c in COLUMNS})
# Other systems' export headers (Loandisk borrower export first), so an
# export can be uploaded without renaming columns.
HEADER_TO_KEY.update({_norm_header(alias): key for alias, key in {
    "Mobile": "phone_number", "Mobile No": "phone_number", "Mobile Number": "phone_number",
    "Phone": "phone_number", "Borrower Mobile": "phone_number",
    "Unique Number": "id_number", "Unique #": "id_number", "National ID": "id_number", "ID No": "id_number",
    "Business Name": "employer_name", "Employer": "employer_name",
    "Address": "landmark",
    # Client exports from other systems (Twins Capital's "clients report").
    "External ID": "id_number", "Next of Kin Name": "nok_full_name",
    "Occupation": "employment_type",
}.items()})

# Everyday relationship words → the fixed RELATIONSHIPS list.
RELATIONSHIP_SYNONYMS = {
    "husband": "Spouse", "wife": "Spouse", "partner": "Spouse",
    "brother": "Sibling", "sister": "Sibling",
    "son": "Child", "daughter": "Child",
    "mother": "Parent", "father": "Parent", "mum": "Parent", "dad": "Parent",
    "coworker": "Colleague", "workmate": "Colleague",
    "cousin": "Other", "aunt": "Other", "uncle": "Other", "niece": "Other", "nephew": "Other",
    "grandmother": "Other", "grandfather": "Other", "in law": "Other", "relative": "Other",
}
# Occupation-style values → employment_type.
EMPLOYMENT_SYNONYMS = {"employment": "employed", "salaried": "employed", "business": "self_employed"}


def _relationship(raw: str) -> str:
    text = " ".join(str(raw or "").replace("-", " ").lower().split())
    return RELATIONSHIP_SYNONYMS.get(text, text.capitalize())

GROUP_FILLS = {
    "Personal": "194335",
    "Employment": "2F5D4A",
    "Next of Kin": "3F6E2A",
    "Guarantor": "5B4A1F",
}

SAMPLE_ROW = {
    "first_name": "Jane", "middle_name": "Nakato", "last_name": "Doe",
    "phone_number": "0772123456", "email": "jane.doe@example.com", "id_number": "CF90010100ABCD",
    "city": "Kampala", "town": "Ntinda", "landmark": "Near Ntinda market",
    "registration_fee_paid": "No",
    "employment_type": "self_employed", "employer_name": "Jane's Salon", "monthly_income": 800000,
    "nok_full_name": "John Doe", "nok_relationship": "Spouse", "nok_phone": "0752000000",
    "nok_address": "Ntinda",
    "guarantor_full_name": "Mary Achieng", "guarantor_phone": "0701000000",
    "guarantor_relationship": "Friend", "guarantor_id_number": "CM85020200EFGH",
    "guarantor_address": "Kireka",
}


# ─────────────────────────────────────────────────────────────────────────────
# Template
# ─────────────────────────────────────────────────────────────────────────────

def build_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = DATA_SHEET

    white_bold = Font(bold=True, color="FFFFFF")
    for idx, col in enumerate(COLUMNS, start=1):
        letter = get_column_letter(idx)
        # Row 1: section band, row 2: the header the importer reads.
        group_cell = ws.cell(row=1, column=idx, value=col.group)
        group_cell.font = white_bold
        group_cell.fill = PatternFill("solid", fgColor=GROUP_FILLS[col.group])
        group_cell.alignment = Alignment(horizontal="center")

        header = f"{col.header} *" if col.required else col.header
        cell = ws.cell(row=2, column=idx, value=header)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E8F0EC")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[letter].width = col.width

        if col.choices:
            dv = DataValidation(
                type="list",
                formula1='"' + ",".join(col.choices) + '"',
                allow_blank=True,
                showErrorMessage=True,
                errorTitle="Invalid value",
                error=f"Choose one of: {', '.join(col.choices)}",
            )
            dv.add(f"{letter}3:{letter}{MAX_ROWS + 2}")
            ws.add_data_validation(dv)

        # Phone / ID columns as text so Excel doesn't strip the leading 0.
        if col.key in ("phone_number", "id_number", "nok_phone", "guarantor_phone", "guarantor_id_number"):
            for r in range(3, MAX_ROWS + 3):
                ws.cell(row=r, column=idx).number_format = "@"

    # Merge the section band across each group's columns.
    start = 1
    for idx in range(2, len(COLUMNS) + 2):
        if idx > len(COLUMNS) or COLUMNS[idx - 1].group != COLUMNS[start - 1].group:
            if idx - 1 > start:
                ws.merge_cells(start_row=1, start_column=start, end_row=1, end_column=idx - 1)
            start = idx

    for idx, col in enumerate(COLUMNS, start=1):
        ws.cell(row=3, column=idx, value=SAMPLE_ROW.get(col.key, ""))
        ws.cell(row=3, column=idx).font = Font(italic=True, color="808080")

    ws.row_dimensions[2].height = 32
    ws.freeze_panes = "B3"

    info = wb.create_sheet("Instructions")
    info.column_dimensions["A"].width = 34
    info.column_dimensions["B"].width = 12
    info.column_dimensions["C"].width = 80
    lines = [
        ("Member Bulk Upload — Instructions", "", ""),
        ("", "", ""),
        ("1. Fill one member per row on the 'Members' sheet, starting at row 3.", "", ""),
        ("2. Row 3 is an EXAMPLE — replace it or delete it before uploading.", "", ""),
        ("3. Columns marked * are required. Leave optional cells blank.", "", ""),
        ("4. Do not rename, reorder or delete the header row (row 2).", "", ""),
        ("5. Upload from Members → Bulk Upload. You will see a preview first; "
         "nothing is saved until you confirm.", "", ""),
        ("6. Documents (ID copies, photos, collateral) are added per member afterwards.", "", ""),
        (f"7. Up to {MAX_ROWS} members per file.", "", ""),
        ("", "", ""),
        ("Column", "Required", "Notes"),
    ]
    for col in COLUMNS:
        lines.append((col.header, "Yes" if col.required else "", col.note))
    for r, (a, b, c) in enumerate(lines, start=1):
        info.cell(row=r, column=1, value=a)
        info.cell(row=r, column=2, value=b)
        info.cell(row=r, column=3, value=c)
    info["A1"].font = Font(bold=True, size=14)
    for c in ("A11", "B11", "C11"):
        info[c].font = Font(bold=True)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ─────────────────────────────────────────────────────────────────────────────
# Parsing
# ─────────────────────────────────────────────────────────────────────────────

class BulkImportFileError(Exception):
    """The file itself can't be processed (wrong format, no header, too big)."""


@dataclass
class RowResult:
    row: int
    name: str
    phone: str
    status: str = "valid"            # valid | error | imported
    errors: list = field(default_factory=list)
    member_id: int | None = None
    membership_number: str | None = None

    def as_dict(self):
        return {
            "row": self.row, "name": self.name, "phone": self.phone,
            "status": self.status, "errors": self.errors,
            "member_id": self.member_id, "membership_number": self.membership_number,
        }


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def _read_rows(uploaded_file):
    name = (getattr(uploaded_file, "name", "") or "").lower()
    wb = None
    if name.endswith(".csv"):
        # e.g. a borrower export from the lender's previous system
        raw = uploaded_file.read()
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        rows = iter(list(csv.reader(io.StringIO(text))))
    elif name.endswith(".xlsx"):
        try:
            wb = load_workbook(uploaded_file, read_only=True, data_only=True)
        except Exception:
            raise BulkImportFileError("That file could not be read as an Excel workbook.")
        ws = wb[DATA_SHEET] if DATA_SHEET in wb.sheetnames else wb.worksheets[0]
        rows = ws.iter_rows(values_only=True)
    else:
        raise BulkImportFileError("Upload an Excel .xlsx or a .csv file — use the template from Members → Bulk Upload.")

    # Header is row 2 in the template (row 1 is the section band) but accept
    # it on row 1 too for hand-made files.
    col_map, header_row = None, 0
    for header_row, values in enumerate(rows, start=1):
        mapping = {}
        for idx, v in enumerate(values or ()):
            key = HEADER_TO_KEY.get(_norm_header(_cell_text(v)))
            if key:
                mapping[idx] = key
        if "first_name" in mapping.values() and "phone_number" in mapping.values():
            col_map = mapping
            break
        if header_row >= 5:
            break
    if not col_map:
        raise BulkImportFileError(
            "Couldn't find the header row. Download a fresh template and keep its header row unchanged."
        )

    out = []
    for row_no, values in enumerate(rows, start=header_row + 1):
        record = {key: _cell_text(values[idx]) if idx < len(values) else "" for idx, key in col_map.items()}
        if not any(record.values()):
            continue
        # Skip the template's example row if it was left in untouched.
        if all(record.get(k, "") == _cell_text(v) for k, v in SAMPLE_ROW.items() if k in record):
            continue
        out.append((row_no, record))
        if len(out) > MAX_ROWS:
            raise BulkImportFileError(f"Too many rows — the limit is {MAX_ROWS} members per file.")
    if wb is not None:
        wb.close()
    return out


def _flatten(errors, prefix=""):
    """DRF error dict/list → list of 'Field: message' strings."""
    out = []
    if isinstance(errors, dict):
        for k, v in errors.items():
            label = k.replace("_", " ").capitalize() if k not in ("non_field_errors", "detail") else ""
            out.extend(_flatten(v, f"{prefix}{label}: " if label else prefix))
    elif isinstance(errors, list):
        for v in errors:
            out.extend(_flatten(v, prefix))
    else:
        out.append(f"{prefix}{errors}")
    return out


class MemberBulkImportService:

    def __init__(self, request):
        self.request = request

    def _to_payload(self, rec, errors):
        """Spreadsheet record → AddMemberSerializer input."""
        payload = {
            k: rec.get(k, "")
            for k in ("first_name", "middle_name", "last_name", "phone_number", "email",
                      "id_number", "city", "town", "landmark")
        }
        if not payload["email"]:
            payload["email"] = None

        fee = rec.get("registration_fee_paid", "").lower()
        if fee:
            if fee not in ("yes", "no", "y", "n", "true", "false", "1", "0"):
                errors.append("Registration fee paid: use Yes or No.")
            payload["registration_fee_paid"] = fee in ("yes", "y", "true", "1")

        emp_type = rec.get("employment_type", "").lower().replace(" ", "_").replace("-", "_")
        emp_type = EMPLOYMENT_SYNONYMS.get(emp_type, emp_type)
        if emp_type or rec.get("employer_name") or rec.get("monthly_income"):
            income = rec.get("monthly_income", "").replace(",", "")
            payload["employment"] = {
                "employment_type": emp_type or "employed",
                "employer_name": rec.get("employer_name", ""),
                "monthly_income": income or None,
            }

        if any(rec.get(k) for k in ("nok_full_name", "nok_relationship", "nok_phone", "nok_address")):
            # Same rules as the Add Member form: name, relationship from the
            # fixed list, and a valid phone are all required for a next of kin.
            nok_rel = _relationship(rec.get("nok_relationship", ""))
            if nok_rel and nok_rel not in NOK_RELATIONSHIPS:
                errors.append(f"Next of kin relationship: must be one of {', '.join(NOK_RELATIONSHIPS)}.")
            nok_phone = rec.get("nok_phone", "")
            if nok_phone:
                normalized = normalize_phone(nok_phone)
                if normalized.startswith("Invalid"):
                    errors.append("Next of kin phone: enter a valid phone number, e.g. 0772123456.")
                else:
                    nok_phone = normalized
            payload["next_of_kin"] = [{
                "full_name": rec.get("nok_full_name", ""),
                "relationship": nok_rel,
                "phone_number": nok_phone,
                "address": rec.get("nok_address", ""),
                "is_primary": True,
            }]

        if any(rec.get(k) for k in ("guarantor_full_name", "guarantor_phone", "guarantor_relationship",
                                    "guarantor_id_number", "guarantor_address")):
            rel = _relationship(rec.get("guarantor_relationship", ""))
            if rel and rel not in RELATIONSHIPS:
                errors.append(f"Guarantor relationship: must be one of {', '.join(RELATIONSHIPS)}.")
            payload["guarantors"] = [{
                "full_name": rec.get("guarantor_full_name", ""),
                "phone_number": rec.get("guarantor_phone", ""),
                "relationship": rel,
                "id_number": rec.get("guarantor_id_number", ""),
                "address": rec.get("guarantor_address", ""),
                "is_primary": True,
            }]
        return payload

    def run(self, uploaded_file, dry_run=True):
        from members.api.serializers.add_member_serializer import AddMemberSerializer

        records = _read_rows(uploaded_file)
        if not records:
            raise BulkImportFileError("The file has no member rows. Fill the 'Members' sheet from row 3.")

        results = []
        seen_phones, seen_emails = {}, {}

        for row_no, rec in records:
            name = " ".join(p for p in (rec.get("first_name"), rec.get("last_name")) if p)
            result = RowResult(row=row_no, name=name, phone=rec.get("phone_number", ""))
            errors = []
            payload = self._to_payload(rec, errors)

            # Duplicates inside the file itself — the DB check can't see these
            # until the earlier row is saved, and in a dry run it never is.
            phone_key = normalize_phone(payload["phone_number"]) if payload["phone_number"] else ""
            if phone_key and not phone_key.startswith("Invalid"):
                if phone_key in seen_phones:
                    errors.append(f"Phone number: same as row {seen_phones[phone_key]} in this file.")
                else:
                    seen_phones[phone_key] = row_no
            email_key = (payload.get("email") or "").lower()
            if email_key:
                if email_key in seen_emails:
                    errors.append(f"Email: same as row {seen_emails[email_key]} in this file.")
                else:
                    seen_emails[email_key] = row_no

            serializer = AddMemberSerializer(data=payload, context={"request": self.request})
            if not serializer.is_valid():
                errors.extend(_flatten(serializer.errors))

            if errors:
                result.status, result.errors = "error", errors
            elif not dry_run:
                try:
                    with transaction.atomic():
                        member = serializer.save()
                        member.registration_source = Member.RegistrationSource.BULK_IMPORT
                        member.save(update_fields=["registration_source"])
                    result.status = "imported"
                    result.member_id = member.pk
                    result.membership_number = member.membership_number
                except Exception as exc:
                    detail = getattr(exc, "detail", None)
                    result.status = "error"
                    result.errors = _flatten(detail) if detail else [str(exc)]
                    logger.warning("[BulkImport] row %s failed: %s", row_no, exc)
            results.append(result)

        summary = {
            "total": len(results),
            "valid": sum(r.status in ("valid", "imported") for r in results),
            "errors": sum(r.status == "error" for r in results),
            "imported": sum(r.status == "imported" for r in results),
        }
        if not dry_run and summary["imported"]:
            self._audit(summary)
        return {"dry_run": dry_run, "summary": summary, "rows": [r.as_dict() for r in results]}

    def _audit(self, summary):
        try:
            from tenantaudit.utils import log_member_action
            log_member_action(
                user=self.request.user, action="create", member=None, request=self.request,
                metadata={"bulk_import": True, **summary,
                          "performed_by_role": getattr(self.request.tenant_user, "role", "unknown")},
            )
        except Exception as exc:
            logger.warning("Audit log failed for bulk member import: %s", exc)
