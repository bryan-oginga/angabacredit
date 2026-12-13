"""
Migrate a lender's book from Loandisk: borrowers, loans with their exact
schedules, every repayment (closed loans included), write-offs, guarantors,
collateral, loan comments and the activity log.

How it differs from the generic CSV loan import (loans.services.loan_bulk_import):

  - It reads Loandisk's own files, as downloaded (legacy_import.loandisk.reader),
    including the per-loan "Adjusted Loan Schedule" workbooks — the only export
    that carries each repayment's principal / interest / fee / penalty split.
  - Every loan is REPLAYED: created, disbursed on its release date, then each
    repayment applied in date order with the split Loandisk recorded, so the
    loan closes (or stays open) on its own. Fully-paid loans therefore keep
    their whole payment history — ledger entries, statements, collections
    reports — exactly as for an open loan. Written-off loans are written off
    after their repayments.
  - Loan amounts come from the schedule rows. Where Loandisk's loan header
    disagrees with its own schedule (a hand-edited schedule doesn't update the
    header), the schedule wins and the difference is stored on the loan
    (import_discrepancies) and reported.
  - Every imported object keeps its verbatim source row (SourceRecord), which
    also makes the migration safe to re-run: what's already imported is skipped.

Dry run = the real import inside a transaction that is rolled back at the end,
so the preview (issues, counts, reconciliation) is exactly what a live run
would produce. Nothing is sent to borrowers either way.
"""
import hashlib
import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.utils import timezone

from legacy_import.models import ImportBatch, ImportedAuditEntry, SourceRecord
from legacy_import.loandisk import reader as R

logger = logging.getLogger("legacy_import.loandisk")

SOURCE = "loandisk"
ZERO = Decimal("0.00")
CENT = Decimal("0.01")
# Loandisk's documented default — and the order the recorded splits follow.
ORDER = ("penalty", "fees", "interest", "principal")

# Loandisk status (lower-case) → (our status, flag for review)
STATUS_MAP = {
    "open": ("Active", False), "current": ("Active", False), "due today": ("Active", False),
    "missed repayment": ("Active", False), "arrears": ("Active", False), "past maturity": ("Active", False),
    "fully paid": ("Closed", False),
    # Every Defaulted sub-status writes the loan off in Loandisk's books ("Every Defaulted sub-status
    # writes the loan off in the accounts"), so they all import as written off, their name kept as
    # the loan's sub-status (loans.LoanSubStatus) when the lender has one by that name.
    "write-off": ("Written_Off", False), "write off": ("Written_Off", False), "written off": ("Written_Off", False),
    "defaulted": ("Written_Off", False), "collateral sold": ("Written_Off", False),
    "interest stopped": ("Written_Off", False), "credit counseling": ("Written_Off", False),
    "collection agency": ("Written_Off", False), "sequestrate": ("Written_Off", False),
    "debt review": ("Written_Off", False), "fraud": ("Written_Off", False),
    "investigation": ("Written_Off", False), "legal": ("Written_Off", False),
    # Rolled into a new loan: replayed, then closed at zero (the balance lives in the new loan).
    "restructured": ("Restructured", False),
    "processing": ("Pending", False), "denied": ("Rejected", False), "not taken up": ("Rejected", False),
}
# Loandisk's own open / closed states: no sub-status unless the lender maps one.
NO_SUB_STATUS = {"open", "current", "due today", "missed repayment", "arrears", "past maturity", "fully paid",
                 "processing", "denied", "not taken up"}
DISBURSED = {"Active", "Closed", "Written_Off", "Restructured"}
# Loandisk statuses of a loan that is still running (not defaulted, not closed).
RUNNING_SOURCE = {"open", "current", "due today", "missed repayment", "arrears", "past maturity"}

TITLES = ("mr", "mrs", "ms", "miss", "dr", "prof", "eng", "rev", "hon", "mx")
GENDERS = {"male": "male", "m": "male", "female": "female", "f": "female"}
METHODS = {"cash": "CASH", "online transfer": "BANK", "wire transfer": "BANK", "bank transfer": "BANK",
           "cheque": "BANK", "check": "BANK", "mpesa": "MPESA", "m-pesa": "MPESA", "mobile money": "MPESA"}
COLLATERAL_TYPES = {"automobiles": "vehicle", "vehicles": "vehicle", "vehicle": "vehicle", "motor vehicle": "vehicle",
                    "real estate": "land", "land": "land", "property": "land",
                    "electronics": "electronics", "electronic items": "electronics",
                    "household items": "household", "furniture": "household",
                    "machinery and equipment": "business", "business": "business", "stock": "business"}
CUSTODY = {"collateral with borrower": "with_borrower", "deposited into branch": "held",
           "returned to borrower": "released", "sold": "sold", "repossessed": "repossessed",
           "repossesed": "repossessed", "repossession initiated": "repossessed", "under auction": "repossessed",
           "lost": "held"}


def _custody(text):
    """Loandisk's collateral status; several items' statuses can be joined with commas — take the last."""
    parts = [p for p in (_norm(x) for x in str(text or "").split(",")) if p]
    return CUSTODY.get(parts[-1], "held") if parts else "held"


# Next of kin, kept in Loandisk as borrower custom fields.
NOK_COLUMNS = {"name": ("next of kin (name)", "next of kin name", "next  of kin (name)"),
               "phone": ("next of kin contact", "next of kin phone", "next of kin mobile"),
               "relationship": ("relation to borrower", "relationship")}


def _nok_part(label):
    low = _norm(label)
    for part, names in NOK_COLUMNS.items():
        if any(low.startswith(_norm(n)) for n in names):
            return part
    return None


# ── Plan objects ──────────────────────────────────────────────────────────────

class _Skip(Exception):
    """A loan left out on purpose (reported as info, not an error)."""


@dataclass
class Issue:
    level: str        # error (row not imported) | warning (imported, check it) | info
    entity: str
    ref: str
    message: str

    def as_dict(self):
        return {"level": self.level, "entity": self.entity, "ref": self.ref, "message": self.message}


@dataclass
class BorrowerPlan:
    ref: str
    row: int
    raw: dict
    first: str
    last: str
    title: str
    full_name: str
    phone: str
    email: str
    errors: list = field(default_factory=list)
    member: object = None        # existing / created Member


@dataclass
class LoanPlan:
    number: str
    status: str = ""
    review: bool = False
    source_status: str = ""
    borrower: BorrowerPlan = None
    product: object = None
    schedule: R.Schedule = None
    quick: dict = None
    full: dict = None
    principal: Decimal = ZERO
    rate: Decimal = None
    rate_period: str = ""
    release: object = None
    maturity: object = None
    rows: list = field(default_factory=list)          # [dict] schedule rows to create, in order
    repayments: list = field(default_factory=list)    # [dict] date, amount, split, method, collected_by, ...
    discrepancies: dict = field(default_factory=dict)
    sub_status: object = None                         # loans.LoanSubStatus to set, or None
    product_name: str = ""                            # product decided for this loan (loan_plan)
    opening_rows: list = field(default_factory=list)  # opening balances: what is still owed, per row
    errors: list = field(default_factory=list)
    skip: bool = False                                # already imported
    loan: object = None


def _method(label):
    """Loandisk repayment methods are the lender's own names ("MPESA TO DTB ACCOUNT", "BANK DEPOSIT BY
    OFFICE STAFF"…): classify by keyword."""
    low = _norm(label)
    if low in METHODS:
        return METHODS[low]
    if "mpesa" in low or "m-pesa" in low or "m pesa" in low:
        return "MPESA"
    if any(w in low for w in ("bank", "cheque", "check", "transfer", "deposit", "eft", "rtgs")):
        return "BANK"
    if "cash" in low:
        return "CASH"
    return "OTHER" if low else "CASH"


# Custom repayment columns lenders use for the payment's own reference, best first.
REFERENCE_COLUMNS = ("mpesa ref", "m-pesa ref", "mpesa code", "transaction ref", "receipt", "cheque number",
                     "check number", "reference")


def _payment_reference(rec):
    """The M-Pesa code / bank reference / cheque number from the repayments export, if any."""
    for want in REFERENCE_COLUMNS:
        for key, value in (rec or {}).items():
            if value and want in key.lower():
                return str(value).strip()
    return ""


# Lenders type their own collateral types ("HP LAPTOP", "LOGBOOK", "TITLE DEED", "BUSINESS PREMISES"…).
COLLATERAL_WORDS = [
    ("vehicle", ("logbook", "log book", "automobile", "vehicle", "car", "motorbike", "motor bike", "boda", "tuk")),
    ("land", ("title", "land", "plot", "real estate", "property")),
    ("electronics", ("laptop", "macbook", "computer", "phone", "iphone", "tv", "television", "theatre", "woofer",
                     "speaker", "printer", "camera", "tablet", "ipad", "electronic")),
    ("household", ("fridge", "refrigerator", "cooker", "microwave", "gas", "furniture", "sofa", "household",
                   "washing")),
    ("business", ("business", "premises", "stock", "machinery", "equipment", "shop")),
]


def _custom_value(rec, *words):
    """The first custom column whose label has all these words, e.g. ("title", "number")."""
    for key, value in (rec or {}).items():
        low = key.lower()
        if value and "custom)" in low and all(w in low for w in words):
            return str(value).strip()
    return ""


def _collateral_type(type_text, name=""):
    known = COLLATERAL_TYPES.get(_norm(type_text))
    if known:
        return known
    text = f" {_norm(type_text)} {_norm(name)} "
    for ctype, words in COLLATERAL_WORDS:
        if any(w in text for w in words):
            return ctype
    return "other"


def _ref_key(ref, limit=200):
    """SourceRecord.external_ref fits 200 characters; a longer key (a collateral item with a long
    description) keeps its start plus a hash of the whole, so it stays unique and repeatable."""
    ref = str(ref)
    if len(ref) <= limit:
        return ref
    return f"{ref[:limit - 42]}|{hashlib.sha1(ref.encode()).hexdigest()}"


def _norm(s):
    return " ".join((s or "").lower().split())


def _parse_name(full_name, first, last):
    words = (full_name or "").split()
    title = ""
    if words and words[0].rstrip(".").lower() in TITLES:
        title = words.pop(0)
    rest = " ".join(words)
    expected = " ".join(p for p in (first, last) if p)
    return title, rest == expected or not expected


def _aware(d, at=time(12, 0)):
    return timezone.make_aware(datetime.combine(d, at))


def _q(v):
    return (v or ZERO).quantize(CENT)


CUSTOM_COLUMN = re.compile(r"^(.*?)\s*\((Loans?|Collateral|Borrowers?|Guarantors?) Custom\)$", re.I)


def custom_columns(rec, entity):
    """Loandisk "<label>(Loans Custom)" columns → {key: value} for our custom fields, creating
    a definition (text, all products) the first time a label is seen."""
    from loans.models import CustomField
    from loans.services.custom_fields import make_key
    wanted = {"loan": "loan", "collateral": "collateral", "client": "borrower", "guarantor": "guarantor"}[entity]
    out = {}
    for column, value in rec.items():
        m = CUSTOM_COLUMN.match(column)
        if not m or not value or not m.group(2).lower().startswith(wanted):
            continue
        label = m.group(1).strip()
        from django.utils.text import slugify
        field = (CustomField.objects.filter(entity=entity, label__iexact=label).first()
                 or CustomField.objects.filter(entity=entity, key=slugify(label).replace("-", "_")).first()
                 or CustomField.objects.create(entity=entity, key=make_key(label, entity), label=label,
                                               imported_from=SOURCE))
        out[field.key] = value
    return out


def _message(exc):
    detail = getattr(exc, "detail", None) or getattr(exc, "message_dict", None) or getattr(exc, "messages", None)
    return str(detail if detail else exc)


class LoandiskMigration:

    def __init__(self, export: R.LoandiskExport, *, performed_by="", dry_run=True,
                 default_product=None, product_map=None, sub_status_map=None, today=None,
                 opening_balances=False, include_defaulted=True, defaulted_matured_before=None, loan_plan=None,
                 match_staff=True, client_plan=None, leave_out=None, sign_off=None):
        """sub_status_map: {Loandisk status: LendPoint sub-status id or name, "" = none}, e.g.
        {"Interest Stopped": "Defaulted"}. Unmapped statuses use the sub-status with the same name.

        opening_balances: bring across only the loans still owing — running loans, and defaulted ones
        unless include_defaulted is False — each with just what is still owed on its schedule, no
        repayment history, frozen (no new interest, penalties or rollover). Closed loans stay in Loandisk.
        defaulted_matured_before: a Past Maturity loan that matured before this date comes across as
        Defaulted. loan_plan: {loan #: {"status", "product"}} — per-loan decisions (read_loan_plan).
        match_staff: link Loandisk's "Loan Officer" names to LendPoint staff (False when they are former
        staff). client_plan: {Borrower Id: {"account_manager": staff name}} (read_client_plan).
        leave_out: Borrower Ids or full names the lender asked to leave out — the client and their loans
        stay in Loandisk (e.g. no contact details yet); a later run brings them in once they're cleared.
        sign_off: the lender's signed-off opening balances (read_sign_off). With it, only loans initialled in
        "Signed off by" come across; an AGREED BALANCE replaces Loandisk's (the difference is penalty when
        it's more, and comes off penalty → fees → interest → principal when it's less), and a loan Loandisk
        shows as paid comes across when the lender added it with a status and balance."""
        from settings.utils import tenant_localdate
        self.export = export
        self.performed_by = performed_by or "loandisk import"
        self.dry_run = dry_run
        self.default_product = default_product
        self.product_map = {_norm(k): v for k, v in (product_map or {}).items()}
        self.sub_status_map = {_norm(k): v for k, v in (sub_status_map or {}).items()}
        self.opening_balances = opening_balances
        self.include_defaulted = include_defaulted
        self.defaulted_matured_before = defaulted_matured_before
        self.loan_plan = {str(k).strip(): dict(v) for k, v in (loan_plan or {}).items()}
        self.sign_off = {str(k).strip(): v for k, v in (sign_off or {}).items()}
        for number, entry in self.sign_off.items():      # the signed-off status wins over the earlier workbook
            if entry.get("status"):
                self.loan_plan.setdefault(number, {})["status"] = entry["status"]
        self.positions = {}       # borrower ref → Member.LegacyPosition value
        self.match_staff = match_staff
        self.client_plan = {str(k).strip(): v for k, v in (client_plan or {}).items()}
        # Duplicate Loandisk records the lender wants merged: duplicate ref → the ref to keep.
        self.merge_into = {ref: str(v["merge_into"]).strip() for ref, v in self.client_plan.items()
                           if v.get("merge_into")}
        self.merged = {}          # duplicate ref → its BorrowerPlan (not created; loans go to the kept one)
        self.leave_out = {_norm(v) for v in (leave_out or []) if str(v).strip()}
        self.left_out = {}        # ref → BorrowerPlan of a client the lender asked to leave out
        self._staff_cache = None
        self._sub_statuses = None
        self._sub_status_missing = set()
        self.today = today or tenant_localdate()
        self.issues = []
        self.borrowers = {}       # ref → BorrowerPlan
        self.loans = {}           # number → LoanPlan
        self.counts = Counter()
        self.batch = None

    # ── Public ────────────────────────────────────────────────────────────────

    def run(self):
        self.batch = ImportBatch.objects.create(
            source=SOURCE, dry_run=self.dry_run, performed_by=self.performed_by, files=self.export.files,
        )
        for w in self.export.warnings:
            self._issue("info", "file", "", w)
        reconciliation = {}
        try:
            with transaction.atomic():
                self._plan()
                self._execute()
                from legacy_import.loandisk.reconcile import reconcile
                reconciliation = reconcile(self)
                if self.dry_run:
                    transaction.set_rollback(True)
        except Exception as exc:
            logger.exception("[LoandiskMigration] failed")
            self.batch.status, self.batch.error = ImportBatch.Status.FAILED, str(exc)
            self.batch.finished_at = timezone.now()
            self.batch.save()
            raise
        summary = self.summary()
        self.batch.status = ImportBatch.Status.DONE
        self.batch.summary = summary
        self.batch.issues = [i.as_dict() for i in self.issues]
        self.batch.reconciliation = reconciliation
        self.batch.finished_at = timezone.now()
        self.batch.save()
        return {"batch": self.batch.pk, "dry_run": self.dry_run, "summary": summary,
                "issues": [i.as_dict() for i in self.issues], "reconciliation": reconciliation}

    def summary(self):
        levels = Counter(i.level for i in self.issues)
        return {**dict(self.counts), "errors": levels["error"], "warnings": levels["warning"]}

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _issue(self, level, entity, ref, message):
        self.issues.append(Issue(level, entity, str(ref), message))

    def _existing(self, entity, ref):
        return SourceRecord.objects.filter(source=SOURCE, entity=entity, external_ref=_ref_key(ref)).first()

    def _record(self, entity, ref, obj, data, source_file="", source_row=None):
        SourceRecord.objects.update_or_create(
            source=SOURCE, entity=entity, external_ref=_ref_key(ref),
            defaults={"batch": self.batch, "content_type": ContentType.objects.get_for_model(obj),
                      "object_id": str(obj.pk), "data": data, "source_file": source_file,
                      "source_row": source_row},
        )

    # ── Plan ──────────────────────────────────────────────────────────────────

    def _plan(self):
        self._plan_borrowers()
        self._plan_positions()
        self._plan_loans()

    def _loan_target(self, number, rec):
        """Where a Loandisk loan lands: (position, migrate, sub-status name, product name).
        position: running / defaulted / closed — what it says about the client.
        migrate: whether an opening-balance migration brings it across."""
        rec = rec or {}
        status_text = rec.get("Loan Status Name") or rec.get("Status", "")
        key = _norm(status_text)
        mapped = STATUS_MAP.get(key, ("", False))[0]
        if key in RUNNING_SOURCE:
            position, sub = "running", None
        elif mapped == "Written_Off":
            position, sub = "defaulted", status_text
        else:
            position, sub = "closed", None
        if position == "running" and key == "past maturity" and self.defaulted_matured_before:
            matured = R.dmy(rec.get("Maturity Date"))
            if matured and matured < self.defaulted_matured_before:
                position, sub = "defaulted", "Defaulted"
        migrate = position == "running" or (position == "defaulted" and
                                            (self.include_defaulted or mapped != "Written_Off"))
        decision = self.loan_plan.get(number) or {}
        said = _norm(decision.get("status", ""))
        if said.startswith(("closed", "paid", "fully paid")):
            # Paid in reality (e.g. the repayment is still waiting for approval in Loandisk): not migrated.
            position, sub, migrate = "closed", None, False
        elif said == "no" or said.startswith(("skip", "exclude", "leave out", "do not", "don't", "not migrat")):
            migrate = False
        elif said in ("yes", "include"):
            migrate = position != "closed"
        elif said.startswith(("overdue", "active", "running", "current", "open")):
            position, sub, migrate = "running", None, True
        elif said:
            position, migrate = "defaulted", True
            sub = "Defaulted" if said.startswith("defaulted") else decision["status"].strip()
        return position, migrate, sub, (decision.get("product") or "").strip()

    def _plan_positions(self):
        """Each client's standing in Loandisk: running loan > defaulted > closed."""
        rank = {"running": 3, "defaulted": 2, "closed": 1}
        rows = self.export.rows("loans_full") or self.export.rows("loans")
        for _, rec in rows:
            number = rec.get("Loan #") or rec.get("Loan#", "")
            try:
                b = self._borrower_for_loan(number, rec.get("Full Name") or rec.get("Name", ""),
                                            rec if "Loan #" in rec else None)
            except (ValueError, _Skip):
                continue
            position = self._loan_target(number, rec)[0]
            if rank[position] > rank.get(self.positions.get(b.ref), 0):
                self.positions[b.ref] = position

    def _plan_borrowers(self):
        from members.models import Member
        from members.utils.normalize_phone import normalize_phone
        from tenant_accounts.models import TenantUser

        table = self.export.table("borrowers_full")
        if table is None:
            if self.export.table("borrowers"):
                self._issue("error", "borrower", "", "Only the quick borrowers export was given (8 columns). "
                            "Export all pages from Borrowers → View Borrowers to get the full export (42 columns).")
            else:
                self._issue("error", "borrower", "", "No borrowers export found.")
            return
        phones, emails = {}, {}
        for row_no, rec in table.rows:
            ref = rec.get("Borrower Id", "")
            if ref in self.merge_into:
                first, last = rec.get("First Name", ""), rec.get("Last Name", "")
                self.merged[ref] = BorrowerPlan(ref=ref, row=row_no, raw=rec, first=first, last=last, title="",
                                                full_name=rec.get("Full Name", ""), phone="", email="")
                continue
            first, last = rec.get("First Name", ""), rec.get("Last Name", "")
            if self.leave_out & {_norm(ref), _norm(rec.get("Full Name", "")), _norm(f"{first} {last}")}:
                self.left_out[ref] = BorrowerPlan(ref=ref, row=row_no, raw=rec, first=first, last=last, title="",
                                                  full_name=rec.get("Full Name", ""), phone="", email="")
                self._issue("info", "borrower", ref, f"{rec.get('Full Name') or f'{first} {last}'} left out, as "
                                                     "asked — the client and their loans stay in Loandisk.")
                continue
            if first and not last.strip() and len(first.split()) > 1:
                # The whole name typed into First Name ("NICHOLAS MWANIKI"): split it.
                first, last = first.split(None, 1)
                self._issue("warning", "borrower", ref, f"last name was blank — split '{rec.get('First Name')}' "
                                                        f"into '{first}' / '{last}'.")
            title, consistent = _parse_name(rec.get("Full Name", ""), first, last)
            # A mobile the lender filled in on their workbook (client_plan) wins over Loandisk's.
            mobile = (self.client_plan.get(ref) or {}).get("mobile") or rec.get("Mobile", "")
            phone = normalize_phone(mobile) if mobile else ""
            landline = rec.get("Landline", "")
            if (not phone or phone.startswith("Invalid")) and landline:
                alt = normalize_phone(landline)
                if not alt.startswith("Invalid"):
                    # Loandisk's Landline often holds the client's mobile.
                    phone = alt
                    self._issue("warning", "borrower", ref, f"no mobile — used the Landline number {landline}.")
            plan = BorrowerPlan(ref=ref, row=row_no, raw=rec, first=first, last=last, title=title,
                                full_name=rec.get("Full Name", ""), phone=phone,
                                email=rec.get("Email", "").strip().lower())
            if not ref:
                plan.errors.append("no Borrower Id")
            if not first or not last:
                plan.errors.append("first and last name are required")
            if not consistent:
                self._issue("warning", "borrower", ref, f"Full Name '{plan.full_name}' doesn't match "
                                                         f"First/Last Name '{first} {last}'.")
            if not phone or phone.startswith("Invalid"):
                plan.errors.append(f"mobile '{rec.get('Mobile', '')}' is not a valid phone number")
            elif phone in phones:
                plan.errors.append(f"same mobile as borrower {phones[phone]}")
            else:
                phones[phone] = ref
            if plan.email:
                if plan.email in emails:
                    self._issue("warning", "borrower", ref,
                                f"same email as borrower {emails[plan.email]} — imported without an email.")
                    plan.email = ""
                else:
                    emails[plan.email] = ref

            existing = self._existing(SourceRecord.Entity.BORROWER, ref) if ref else None
            if existing and existing.target is not None:
                plan.member = existing.target
            elif not plan.errors:
                clash = TenantUser.objects.filter(phone_number=phone).first()
                if clash:
                    plan.errors.append(f"mobile {phone} already belongs to {clash.first_name} {clash.last_name} "
                                       "in LendPoint")
                elif plan.email and TenantUser.objects.filter(email__iexact=plan.email).exists():
                    self._issue("warning", "borrower", ref,
                                f"email {plan.email} is already used in LendPoint — imported without an email.")
                    plan.email = ""
            for e in plan.errors:
                self._issue("error", "borrower", ref or f"row {row_no}", e)
            self.borrowers[ref or f"row {row_no}"] = plan
        for dup, keep in self.merge_into.items():
            if keep not in self.borrowers:
                self._issue("error", "borrower", dup, f"marked to merge into {keep}, which isn't in the borrowers "
                                                      "export — neither imported.")
            else:
                self._issue("info", "borrower", dup, f"merged into {keep}: its loans go to that client.")
        dupes = [m.external_ref for m in Member.objects.filter(external_ref__in=list(self.borrowers))
                 if not self._existing(SourceRecord.Entity.BORROWER, m.external_ref)]
        for ref in dupes:
            self._issue("warning", "borrower", ref, "a client with this Loandisk id exists but wasn't imported by "
                                                    "this tool — check for a duplicate.")

    def _borrower_for_loan(self, number, name, full):
        plan = self._find_borrower(number, name, full)
        if plan.ref in self.left_out:
            raise _Skip(f"its client {plan.full_name or plan.ref} is left out, as asked — not migrated.")
        keep = self.merge_into.get(plan.ref)
        if keep:
            if keep not in self.borrowers:
                raise ValueError(f"its client {plan.ref} is marked to merge into {keep}, which isn't imported")
            return self.borrowers[keep]
        return plan

    def _find_borrower(self, number, name, full):
        pool = list(self.borrowers.values()) + list(self.merged.values()) + list(self.left_out.values())
        if full:
            for key in ("Borrower Id", "Borrower ID"):
                ref = full.get(key)
                if ref and (ref in self.borrowers or ref in self.merged or ref in self.left_out):
                    return self.borrowers.get(ref) or self.merged.get(ref) or self.left_out[ref]
            # Loandisk's loan exports carry no internal Borrower Id, only "Borrower #" — the borrower's
            # Unique Number, which isn't unique on real books. Use it when it is; break ties by mobile, then name.
            unique = (full.get("Borrower #") or "").strip()
            if unique:
                same = [b for b in pool if (b.raw.get("Unique Number") or "").strip() == unique]
                if len(same) > 1:
                    from members.utils.normalize_phone import normalize_phone
                    mobile = full.get("Borrower Mobile") or ""
                    phone = normalize_phone(mobile) if mobile else ""
                    same = ([b for b in same if phone and b.phone == phone]
                            or [b for b in same if _norm(b.full_name) == _norm(name)])
                if len(same) == 1:
                    return same[0]
        by_name = [b for b in pool if _norm(b.full_name) == _norm(name)]
        if len(by_name) == 1:
            return by_name[0]
        if len(by_name) > 1:
            raise ValueError(f"{len(by_name)} borrowers are called '{name}' — the loans export has no borrower id. "
                             "Use the loans full export (Export all pages).")
        raise ValueError(f"no borrower called '{name}' in the borrowers export")

    def _product(self, name):
        from loans.models import LoanProduct
        if name:
            if _norm(name) in self.product_map:
                return self.product_map[_norm(name)]
            same = list(LoanProduct.objects.filter(name__iexact=name.strip())[:2])
            if len(same) > 1:
                raise ValueError(f"more than one loan product is called '{name}' — rename one, or map it "
                                 "by id with --product")
            if same:
                return same[0]
        return self.default_product

    def _sub_status(self, source_status, status):
        """The lender's sub-status for a Loandisk status, in the group the loan will end up in."""
        from loans.models import LoanSubStatus
        key = _norm(source_status)
        if key in self.sub_status_map:
            target = self.sub_status_map[key]
        elif key in NO_SUB_STATUS:
            return None
        else:
            target = source_status
        if target in (None, ""):
            return None
        group = LoanSubStatus.group_for("Closed" if status == "Restructured" else status)
        if group is None:
            return None
        if self._sub_statuses is None:
            self._sub_statuses = list(LoanSubStatus.objects.filter(is_active=True))
        here = [s for s in self._sub_statuses if s.group == group]
        found = next((s for s in here if str(s.pk) == str(target) or _norm(s.name) == _norm(target)), None)
        if found is None and group == LoanSubStatus.Group.WRITTEN_OFF:
            found = next((s for s in here if _norm(s.name) == "defaulted"), None)
        if found is None and (key, group) not in self._sub_status_missing:
            self._sub_status_missing.add((key, group))
            self._issue("info", "loan", "", f"No sub-status '{target}' under {LoanSubStatus.Group(group).label} "
                                            f"loans — loans '{source_status}' in Loandisk import without one. "
                                            "Add it under Settings → Edit Organization → Loan Statuses and re-run.")
        return found

    def _loan_key(self, rec, taken):
        """The loan's number, or "<number>-2" when another loan already has it: paired with the
        schedule of the same borrower (the reader keys duplicate-number schedules the same way)."""
        number = rec.get("Loan #", "")
        variants = [number] + [f"{number}-{i}" for i in range(2, 10)]
        if number not in taken and f"{number}-2" not in self.export.schedules:
            return number
        name = R.plain_name(rec.get("Full Name", ""))
        for key in variants:
            sched = self.export.schedules.get(key)
            if key not in taken and sched is not None and R.plain_name(sched.terms.get("Full Name", "")) == name:
                return key
        return next(k for k in variants if k not in taken)

    def _plan_loans(self):
        from loans.models import LoanApplication

        quick = {rec.get("Loan#", ""): (n, rec) for n, rec in self.export.rows("loans")}
        full = {}
        for n, rec in self.export.rows("loans_full"):
            full[self._loan_key(rec, full)] = (n, rec)
        # A repayment belongs to its Loan Id; that separates two loans sharing one Loan #.
        id_to_key = {rec.get("Loan Id"): key for key, (_, rec) in full.items() if rec.get("Loan Id")}
        numbers = sorted(set(quick) | set(full) | set(self.export.schedules), key=lambda s: (len(s), s))
        reps_by_loan = defaultdict(list)
        for n, rec in self.export.rows("repayments"):
            reps_by_loan[id_to_key.get(rec.get("Loan Id")) or rec.get("Loan#", "")].append((n, rec))
        have_repayments_file = self.export.table("repayments") is not None
        if not have_repayments_file and not self.opening_balances:
            self._issue("warning", "repayment", "", "No repayments export: methods and collectors are unknown "
                                                    "(the amounts come from the schedules).")

        for number in numbers:
            plan = LoanPlan(number=number)
            self.loans[number] = plan
            q = quick.get(number, (None, None))[1]
            f = full.get(number, (None, None))[1]
            s = self.export.schedules.get(number)
            plan.quick, plan.full, plan.schedule = q, f, s
            try:
                self._plan_loan(plan, q, f, s, reps_by_loan.get(number, []), have_repayments_file)
            except _Skip as exc:
                plan.skip = True
                self._issue("info", "loan", number, str(exc))
                continue
            except ValueError as exc:
                plan.errors.append(str(exc))

            existing = self._existing(SourceRecord.Entity.LOAN, number)
            if existing and existing.target is not None:
                plan.skip, plan.loan, plan.errors = True, existing.target, []
                self._issue("info", "loan", number, "already imported — skipped.")
                continue
            if LoanApplication.objects.filter(application_ref=number).exists():
                plan.errors.append("a LendPoint loan with this number already exists (not from this import)")
            for e in plan.errors:
                self._issue("error", "loan", number, e)

    def _plan_loan(self, plan, q, f, s, quick_reps, have_repayments_file):
        if not q and not f:
            raise _Skip("not in the loans export (released after it was taken?) — it comes in with the final "
                        "export.")
        status_text = (f or {}).get("Loan Status Name") or (q or {}).get("Status", "")
        plan.source_status = status_text
        mapped = STATUS_MAP.get(_norm(status_text))
        if mapped is None:
            raise ValueError(f"status '{status_text}' not recognised")
        plan.status, plan.review = mapped
        plan.sub_status = self._sub_status(status_text, plan.status)
        plan.product_name = ""
        if self.opening_balances:
            position, migrate, sub, product = self._loan_target(plan.number, f or q)
            if not migrate:
                raise _Skip(f"{status_text or 'closed'} in Loandisk — not migrated (opening balances: only loans "
                            "still owing come across).")
            if self.sign_off and not (self.sign_off.get(plan.number) or {}).get("signed_off"):
                raise _Skip("not signed off in the opening-balance list — not migrated.")
            plan.status = "Active" if position == "running" else "Written_Off"
            plan.sub_status = None if position == "running" else self._sub_status(sub or "Defaulted", "Written_Off")
            plan.product_name = product
        name = (q or {}).get("Name") or (f or {}).get("Full Name") or (s.terms.get("Full Name") if s else "")
        plan.borrower = self._borrower_for_loan(plan.number, name, f)
        if plan.borrower.errors:
            raise ValueError(f"its borrower {plan.borrower.ref} can't be imported")

        product_name = plan.product_name or (f or {}).get("Loan Product", "")
        plan.product = self._product(product_name)
        if plan.product is None:
            raise ValueError(f"loan product '{product_name}' not found — create it or choose a default product"
                             if product_name else "the export doesn't say which product — choose a default product")
        if product_name and plan.product.name and _norm(plan.product.name) != _norm(product_name) \
                and _norm(product_name) not in self.product_map:
            self._issue("warning", "loan", plan.number, f"product '{product_name}' not found — used "
                                                        f"{plan.product.name}.")
        elif not product_name:
            self._issue("info", "loan", plan.number, f"product not in the export — used {plan.product.name}.")

        terms = s.terms if s else {}
        plan.release = R.dmy((q or {}).get("Released") or terms.get("Released Date") or (f or {}).get("Released Date"))
        plan.maturity = R.dmy(terms.get("Maturity Date") or (f or {}).get("Maturity Date"))
        plan.principal = R.amount((q or {}).get("Principal") or terms.get("Principal Amount")
                                  or (f or {}).get("Principal Amount"))
        rate_text = (q or {}).get("Interest Rate") or terms.get("Interest Rate") or (f or {}).get("Interest Rate") or ""
        plan.rate, plan.rate_period = R.rate_and_period(rate_text)
        if plan.rate is not None and "%" not in rate_text:
            plan.discrepancies["fixed_interest"] = rate_text
            plan.rate = None                  # worked out from the schedule's interest
        elif plan.rate is not None and plan.rate_period in ("day", "week"):
            # LendPoint rates are per loan term: '1%/Day' on a 15-day loan is 15%. Take it from
            # the interest Loandisk actually charged rather than showing '1%'.
            plan.discrepancies["per_period_rate"] = rate_text
            plan.rate = None
        elif plan.rate is not None:
            plan.rate = plan.rate.quantize(CENT)
        if not plan.principal or plan.principal <= 0:
            raise ValueError("principal missing")

        if plan.status not in DISBURSED:
            return
        if plan.release is None:
            raise ValueError("release date missing")
        if plan.release > self.today:
            raise ValueError(f"release date {plan.release} is in the future")
        if s is None:
            raise ValueError("no schedule — include the Adjusted Loan Schedules ZIP "
                             "(Admin → Download Statements/Schedules)")
        if not s.adjusted:
            raise ValueError("only the Original schedule was given; the Adjusted schedule (with repayments) is needed")

        # Schedule rows → our rows
        ordered = sorted(enumerate(s.rows), key=lambda t: (t[1].date, t[0]))
        for _, r in ordered:
            if r.principal == r.interest == ZERO and r.fees > 0 and r.penalty == ZERO:
                row_type = "fee"
            elif r.principal == r.interest == r.fees == ZERO and r.penalty > 0:
                row_type = "penalty"
            elif _norm(r.description) == "settlement":
                row_type = "settlement"
            else:
                row_type = "installment"
            plan.rows.append({"date": r.date, "principal": r.principal, "interest": r.interest, "fees": r.fees,
                              "penalty": r.penalty, "row_type": row_type, "description": r.description[:255],
                              "raw": r.raw, "source_row": r.source_row})
        if not plan.rows:
            raise ValueError("the schedule has no rows")

        sums = {c: sum((r[c] for r in plan.rows), ZERO) for c in R.COMPONENTS}
        total_due = sum(sums.values(), ZERO)
        if sums["principal"] != plan.principal:
            plan.discrepancies["principal"] = {"loan": str(plan.principal), "schedule": str(sums["principal"])}
            self._issue("warning", "loan", plan.number,
                        f"schedule principal {sums['principal']:,} ≠ loan principal {plan.principal:,}.")
        header = {"fees": s.term_amount("Non Deductable Fees"), "interest": s.term_amount("Interest Amount"),
                  "penalty": s.term_amount("Penalty Amount"), "total_due": s.term_amount("Total Due Amount")}
        for key, value in header.items():
            sched = total_due if key == "total_due" else sums[key]
            if value is not None and value != sched:
                plan.discrepancies[key] = {"header": str(value), "schedule": str(sched)}
        if q and R.amount(q.get("Total Due")) not in (None, header["total_due"]):
            plan.discrepancies["loans_list_total_due"] = {"list": q["Total Due"], "header": str(header["total_due"])}
        if any(isinstance(v, dict) for v in plan.discrepancies.values()):
            self._issue("warning", "loan", plan.number, "Loandisk's loan header disagrees with its own schedule: "
                        + "; ".join(f"{k} header {v.get('header', v.get('loan', v.get('list')))} vs schedule "
                                    f"{v.get('schedule', v.get('header'))}" for k, v in plan.discrepancies.items()
                                    if isinstance(v, dict))
                        + ". Imported from the schedule.")

        # Repayments: amounts and split from the schedule, method/collector from the repayments export.
        unmatched = list(quick_reps)
        for rep in sorted(s.repayments, key=lambda r: r.date):
            if rep.amount == ZERO:
                continue
            split = rep.split()
            if sum(split.values(), ZERO) != rep.amount:
                raise ValueError(f"repayment {rep.date:%d/%m/%Y} {rep.amount:,}: split doesn't add up")
            hit = next((i for i, (_, qr) in enumerate(unmatched)
                        if R.dmy(qr.get("Collection Date")) == rep.date and R.amount(qr.get("Amount")) == rep.amount),
                       None)
            qrow = unmatched.pop(hit) if hit is not None else (None, {})
            if hit is None and have_repayments_file:
                raise ValueError(f"repayment {rep.date:%d/%m/%Y} {rep.amount:,} is in the schedule but not in the "
                                 "repayments export")
            plan.repayments.append({"date": rep.date, "amount": rep.amount, "split": split,
                                    "description": rep.description, "method": qrow[1].get("Method", ""),
                                    "reference": _payment_reference(qrow[1]),
                                    "collected_by": qrow[1].get("Collected By", ""), "raw": rep.raw,
                                    "quick": qrow[1], "source_row": rep.source_row, "quick_row": qrow[0]})
        unmatched = [(n, r) for n, r in unmatched if R.amount(r.get("Amount")) not in (None, ZERO)]   # 0.00 rows
        if unmatched:
            raise ValueError("repayments export has payments the schedule doesn't: "
                             + ", ".join(f"{r.get('Collection Date')} {r.get('Amount')}" for _, r in unmatched))
        if plan.repayments and plan.repayments[0]["date"] < plan.release:
            early = plan.repayments[0]["date"]
            plan.discrepancies["repayment_before_release"] = f"{early:%d/%m/%Y} < {plan.release:%d/%m/%Y}"
            self._issue("warning", "loan", plan.number, f"a repayment is dated {early:%d/%m/%Y}, before the release "
                                                        f"date {plan.release:%d/%m/%Y} — imported as dated in Loandisk.")

        # Allocate each split onto the rows the way Loandisk did (all dues on or
        # before the payment date first, component by component), and check it fits.
        left = [{c: r[c] for c in R.COMPONENTS} for r in plan.rows]
        for rep in plan.repayments:
            rep["rows"] = defaultdict(lambda: ZERO)
            due = [i for i, r in enumerate(plan.rows) if r["date"] <= rep["date"]]
            later = [i for i, r in enumerate(plan.rows) if r["date"] > rep["date"]]
            for comp in ORDER:
                need = rep["split"][comp]
                for i in due + later:
                    take = min(need, left[i][comp])
                    if take > 0:
                        left[i][comp] -= take
                        rep["rows"][i] += take
                        need -= take
                if need > 0:
                    rep["unplaced"] = rep.get("unplaced", ZERO) + need
            extra = rep.get("unplaced", ZERO)
            if extra > 0:
                for comp in ORDER:
                    for i in due + later:
                        take = min(extra, left[i][comp])
                        if take > 0:
                            left[i][comp] -= take
                            rep["rows"][i] += take
                            extra -= take
                rep["overpaid"] = extra
                plan.discrepancies.setdefault("split_reallocated", []).append(
                    f"{rep['date']:%d/%m/%Y}: {rep['unplaced']:,} of the Loandisk split had nothing owed against it")
        overpaid = sum((r.get("overpaid", ZERO) for r in plan.repayments), ZERO)
        if self.opening_balances:
            plan.opening_rows = [{**r, **left[i]} for i, r in enumerate(plan.rows)
                                 if any(left[i][c] > 0 for c in R.COMPONENTS)]
            entry = self.sign_off.get(plan.number) or {}
            if entry.get("agreed") is not None:
                self._apply_agreed(plan, entry)
            new_due = entry.get("maturity")
            if new_due and plan.opening_rows and new_due != plan.maturity:
                # The lender corrected the maturity date: the last instalment moves to it, and none falls after it.
                plan.discrepancies["maturity_corrected"] = {
                    "loandisk": f"{plan.maturity:%d/%m/%Y}" if plan.maturity else "", "agreed": f"{new_due:%d/%m/%Y}"}
                self._issue("warning", "loan", plan.number, f"maturity changed to {new_due:%d/%m/%Y} as signed off "
                                                            f"(Loandisk: {plan.maturity:%d/%m/%Y}). Check the date "
                                                            "wasn't read month-first." if plan.maturity else
                            f"maturity set to {new_due:%d/%m/%Y} as signed off.")
                plan.maturity = new_due
                plan.opening_rows = [{**r, "date": min(r["date"], new_due)} for r in plan.opening_rows]
                plan.opening_rows[-1] = {**plan.opening_rows[-1], "date": new_due}
            if not plan.opening_rows:
                raise _Skip("nothing left to pay in Loandisk — not migrated.")
        if plan.discrepancies.get("split_reallocated"):
            self._issue("warning", "loan", plan.number,
                        "Loandisk's split paid more of a component than the schedule owed ("
                        + "; ".join(plan.discrepancies["split_reallocated"]) + "). The extra paid what was still owed"
                        + (f"; {overpaid:,} more than the whole loan is recorded as overpaid." if overpaid else "."))
        if overpaid:
            plan.discrepancies["overpaid"] = str(overpaid)
        paid = sum((r["amount"] for r in plan.repayments), ZERO)
        balance = total_due - paid
        if plan.status == "Closed" and balance > ZERO:
            self._issue("warning", "loan", plan.number, f"Loandisk says Fully Paid but the schedule leaves "
                                                        f"{balance:,} unpaid — imported as open.")
        if plan.status == "Active" and balance == ZERO:
            self._issue("warning", "loan", plan.number, f"Loandisk status '{plan.source_status}' but nothing is "
                                                        "left to pay — it will import as closed.")

    def _apply_agreed(self, plan, entry):
        """Replace Loandisk's opening balance with the lender's signed-off one."""
        agreed = entry["agreed"]
        if agreed < ZERO:
            raise ValueError(f"agreed balance {agreed:,} is negative")
        before = sum((r[c] for r in plan.opening_rows for c in R.COMPONENTS), ZERO)
        if not plan.opening_rows:
            # Paid in Loandisk but still owed (e.g. a restructure Loandisk never recorded): one row on the
            # maturity date, split as the lender gave it, else all principal; any rest is penalty.
            split = {c: entry.get("split", {}).get(c, ZERO) for c in R.COMPONENTS}
            if not any(split.values()):
                split["principal"] = agreed
            rest = agreed - sum(split.values(), ZERO)
            if rest < ZERO:
                raise ValueError(f"the principal/interest/fees/penalty given add up to more than the agreed "
                                 f"balance {agreed:,}")
            split["penalty"] += rest
            last = plan.rows[-1] if plan.rows else {}
            plan.opening_rows = [{**last, **split, "date": plan.maturity or self.today, "row_type": "installment",
                                  "description": "agreed with the lender"}]
        else:
            diff = agreed - before
            rows = plan.opening_rows
            if diff > ZERO:
                rows[-1] = {**rows[-1], "penalty": rows[-1]["penalty"] + diff}
            elif diff < ZERO:
                cut = -diff
                for comp in ORDER:                         # penalty → fees → interest → principal
                    for i in range(len(rows) - 1, -1, -1):
                        take = min(cut, rows[i][comp])
                        if take > ZERO:
                            rows[i] = {**rows[i], comp: rows[i][comp] - take}
                            cut -= take
                plan.opening_rows = [r for r in rows if any(r[c] > ZERO for c in R.COMPONENTS)]
        if agreed != before:
            plan.discrepancies["agreed_balance"] = {"loandisk": str(before), "agreed": str(agreed),
                                                    "signed_off_by": entry.get("signed_off", "")}
            self._issue("info", "loan", plan.number, f"opening balance {agreed:,} as signed off by "
                                                     f"{entry.get('signed_off') or 'the lender'} (Loandisk: {before:,}).")
            self.counts["agreed_balances"] += 1

    # ── Execute ───────────────────────────────────────────────────────────────

    def _execute(self):
        # Each borrower / loan in its own savepoint: one that fails is reported
        # and rolled back on its own, the rest still import.
        for plan in self.borrowers.values():
            if plan.errors or plan.member is not None:
                continue
            try:
                with transaction.atomic():
                    plan.member = self._create_member(plan)
                self.counts["borrowers"] += 1
            except Exception as exc:
                plan.errors.append(_message(exc))
                self._issue("error", "borrower", plan.ref, f"not imported: {_message(exc)}")
        for plan in self.loans.values():
            if plan.skip:
                continue
            if not plan.errors and plan.borrower is not None and plan.borrower.member is None:
                plan.errors.append("its borrower wasn't imported")
                self._issue("error", "loan", plan.number, "its borrower wasn't imported")
            if plan.errors:
                continue
            try:
                with transaction.atomic():
                    plan.loan = self._create_loan(plan)
                self.counts["loans"] += 1
                if not self.opening_balances:
                    self.counts["repayments"] += len(plan.repayments)
                elif plan.loan.loan_status == "Written_Off":
                    self.counts["defaulted_loans"] += 1
            except Exception as exc:
                plan.loan = None
                plan.errors.append(_message(exc))
                self._issue("error", "loan", plan.number, f"not imported: {_message(exc)}")
        self._import_guarantors()
        self._import_collateral()
        if not self.opening_balances:          # history stays in Loandisk
            self._import_comments()
            self._import_audit()
        self.counts["not_migrated_closed"] = sum(1 for p in self.loans.values() if p.skip and p.loan is None)

    def _create_member(self, plan):
        from members.api.serializers.add_member_serializer import AddMemberSerializer
        from members.models import Member

        rec = plan.raw
        payload = {"first_name": plan.first, "last_name": plan.last, "phone_number": plan.phone,
                   "email": plan.email or None,
                   "city": rec.get("City", "")[:100]}
        working = _norm(rec.get("Working Status"))
        if working:
            payload["employment"] = {
                "employment_type": "self_employed" if working in ("owner", "self employed", "self-employed",
                                                                  "business owner")
                else "unemployed" if working in ("unemployed", "student") else "employed",
                "employer_name": rec.get("Business", "")[:150],
            }
        serializer = AddMemberSerializer(data=payload, context={})
        serializer.is_valid(raise_exception=True)
        member = serializer.save()

        extra = {}
        if rec.get("Credit Score"):
            extra["Loandisk credit score"] = rec["Credit Score"]
        if rec.get("Working Status"):
            extra["Working status"] = rec["Working Status"]
        if rec.get("Loan Officer"):
            extra["Loan officer (Loandisk)"] = rec["Loan Officer"]
        if rec.get("Unique Number"):
            extra["Loandisk Unique Number"] = rec["Unique Number"]      # Loandisk's own number, not an ID
        merged = sorted(d for d, k in self.merge_into.items() if k == plan.ref)
        if merged:
            extra["Merged Loandisk records"] = ", ".join(merged)
        nok = {}
        custom = {}
        for key, value in rec.items():
            m = re.match(r"^(.*)\((Borrowers )?Custom\)$", key)
            if not (m and value) or "kra pin" in key.lower():
                continue
            part = _nok_part(m.group(1))
            if part:
                nok[part] = value.strip()
            else:
                custom[key] = value
        extra.update(custom_columns(custom, "client"))
        dob = R.dmy(rec.get("Date 0f Birth") or rec.get("Date of Birth"))
        created = R.dmy(rec.get("Created Date"))
        alt = rec.get("Landline", "")
        if alt:
            from members.utils.normalize_phone import normalize_phone
            alt_norm = normalize_phone(alt)
            alt = alt if alt_norm.startswith("Invalid") else alt_norm
        kra = next((v for k, v in rec.items() if "kra pin" in k.lower() and v), "")

        Member.objects.filter(pk=member.pk).update(
            external_ref=plan.ref, title=plan.title.rstrip(".")[:10],
            gender=GENDERS.get(_norm(rec.get("Gender")), ""), date_of_birth=dob,
            business_name=rec.get("Business", "")[:200], address=rec.get("Address", "")[:255],
            county=rec.get("Province", "")[:100], postal_code=rec.get("Zipcode", "")[:20],
            alt_phone=alt[:20], kra_pin_number=kra.upper()[:20], extra_fields=extra,
            legacy_position=self.positions.get(plan.ref, ""),
            account_manager=self._account_manager(plan),
            registration_source=Member.RegistrationSource.BULK_IMPORT,
            **({"created_at": _aware(created)} if created else {}),
        )
        member.refresh_from_db()
        if nok.get("name"):
            from members.models.member_next_of_kin import MemberNextOfKin
            from members.utils.normalize_phone import normalize_phone
            phone = nok.get("phone", "")
            normal = normalize_phone(phone) if phone else ""
            MemberNextOfKin.objects.create(
                member=member, full_name=nok["name"][:150], relationship=(nok.get("relationship") or "")[:50],
                phone_number=(phone if not normal or normal.startswith("Invalid") else normal)[:20],
                is_primary=True)
        if rec.get("Description"):
            from loans.models import LoanNote
            LoanNote.objects.create(member=member, text=rec["Description"], author_name="Loandisk (description)",
                                    imported_from=SOURCE, created_at=_aware(created) if created else timezone.now())
        self._record(SourceRecord.Entity.BORROWER, plan.ref, member, rec,
                     self.export.table("borrowers_full").file, plan.row)
        return member

    def _create_loan(self, plan):
        from finance.models.general_ledger import GeneralLedger
        from finance.services.general_ledger_service import GeneralLedgerService
        from loans.models import LoanApplication, LoanAuditLog, LoanRepaymentSchedule
        from loans.services.write_off_service import write_off

        if self.opening_balances:
            return self._create_opening_loan(plan)

        disbursed = plan.status in DISBURSED
        sums = {c: sum((r[c] for r in plan.rows), ZERO) for c in R.COMPONENTS}
        amount_due = sums["principal"] + sums["interest"] + sums["fees"]
        released_at = _aware(plan.release) if plan.release else None
        rate = plan.rate if plan.rate else (
            _q(sums["interest"] / plan.principal * 100) if plan.principal and sums["interest"] else Decimal("0.01"))

        loan = LoanApplication(
            application_ref=plan.number, applicant=plan.borrower.member, loan_product=plan.product,
            principal_amount=plan.principal, interest_rate=rate,
            loan_yield=sums["interest"], processing_fee=sums["fees"], legal_fee=ZERO, legal_fee_rate=ZERO,
            total_repayment=amount_due, net_disbursement=plan.principal,
            outstanding_balance=amount_due + sums["penalty"] if disbursed else ZERO,
            loan_penalty=sums["penalty"],
            loan_status="Active" if disbursed else plan.status,
            approval_date=released_at, disbursement_date=released_at, due_date=plan.maturity,
            needs_review=plan.review, imported_from=SOURCE, imported_on=self.today,
            source_status=plan.source_status[:60], import_discrepancies=plan.discrepancies,
            custom_fields=custom_columns(plan.full or {}, "loan"),
            external_ref=((plan.full or {}).get("Loan Id") or "")[:50],
        )
        loan.assigned_officer = self._loan_officer(plan)
        loan.save(skip_conflict_check=True)
        if released_at:
            LoanApplication.objects.filter(pk=loan.pk).update(application_date=released_at)

        self._record(SourceRecord.Entity.LOAN, plan.number, loan,
                     {"loans": plan.quick or {}, "loans_full": plan.full or {},
                      "schedule_terms": plan.schedule.terms if plan.schedule else {}},
                     self.export.table("loans").file if self.export.table("loans") else "")
        if not disbursed:
            return loan

        rows = []
        for i, r in enumerate(plan.rows, start=1):
            rows.append(LoanRepaymentSchedule(
                loan=loan, installment_number=i, due_date=r["date"],
                amount_due=r["principal"] + r["interest"] + r["fees"], penalty_amount=r["penalty"],
                principal_due=r["principal"], interest_due=r["interest"], fee_due=r["fees"],
                row_type=r["row_type"], description=r["description"],
            ))
        rows = LoanRepaymentSchedule.objects.bulk_create(rows)
        for r, obj in zip(plan.rows, rows):
            self._record(SourceRecord.Entity.SCHEDULE_ROW, f"{plan.number}|{r['date']:%Y-%m-%d}|{obj.installment_number}",
                         obj, r["raw"], plan.schedule.file, r["source_row"])

        GeneralLedgerService.record_disbursement(
            member=plan.borrower.member, loan=loan, amount=plan.principal,
            description=f"Imported loan disbursement: {plan.number}", ledger_origin="bulk_import",
            transaction_date=released_at,
        )

        seen = Counter()
        for rep in plan.repayments:
            changed = []
            for i, amt in rep["rows"].items():
                row = rows[i]
                row.amount_paid = _q(row.amount_paid + amt)
                if row.amount_paid >= row.total_due:
                    row.amount_paid, row.is_paid, row.paid_on = row.total_due, True, rep["date"]
                changed.append(row)
            LoanRepaymentSchedule.objects.bulk_update(changed, ["amount_paid", "is_paid", "paid_on"])
            method = _method(rep["method"])
            label = rep["method"] or "Loandisk"
            entry = GeneralLedgerService.record_repayment(
                member=plan.borrower.member, loan=loan, amount=rep["amount"],
                description=f"Imported repayment via {method} ({label})"
                            + (f" — {rep['description']}" if rep["description"] else ""),
                transaction_date=_aware(rep["date"]),
                transaction_type=GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ledger_origin="bulk_import", reference=(rep.get("reference") or plan.number)[:100], notify=False,
            )
            key = f"{plan.number}|{rep['date']:%Y-%m-%d}|{rep['amount']}"
            seen[key] += 1
            self._record(SourceRecord.Entity.REPAYMENT, f"{key}|{seen[key]}", entry,
                         {"schedule": rep["raw"], "repayments": rep["quick"],
                          "split": {k: str(v) for k, v in rep["split"].items()},
                          "collected_by": rep["collected_by"]},
                         plan.schedule.file, rep["source_row"])

        loan.refresh_from_db()
        if plan.status == "Written_Off" and loan.loan_status == "Active":
            write_off(loan, reason=f"Written off in Loandisk ({plan.source_status})",
                      performed_by=self.performed_by, on=self.today, sub_status=plan.sub_status)
            loan.refresh_from_db()
        elif plan.status == "Restructured" and loan.loan_status == "Active":
            self._close_restructured(loan, plan)
            loan.refresh_from_db()
        if plan.sub_status is not None and loan.effective_sub_status is None:
            from loans.models import LoanSubStatus
            from loans.services.sub_status import set_sub_status
            if plan.sub_status.group == LoanSubStatus.group_for(loan.loan_status):
                set_sub_status(loan, plan.sub_status, performed_by=self.performed_by,
                               note=f"Loandisk status: {plan.source_status}")
                loan.refresh_from_db()
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.DISBURSED,
            description=(f"Imported from Loandisk. Principal {plan.principal} | Interest {sums['interest']} | "
                         f"Fees {sums['fees']} | Penalty {sums['penalty']} | {len(plan.repayments)} repayment(s) | "
                         f"Status in Loandisk: {plan.source_status}"),
            amount=amount_due + sums["penalty"], performed_by=self.performed_by,
            metadata={"bulk_import": True, "source": SOURCE, "batch": self.batch.pk},
        )
        return loan

    def _close_restructured(self, loan, plan):
        """Loandisk 'Restructured': its balance was rolled into a new loan, so close it at zero the way
        our own rollover closes the original loan — unpaid rows marked paid, nothing posted to the ledger
        (the new loan, imported separately, carries the money)."""
        from loans.models import LoanAuditLog
        loan.recalculate_outstanding_balance()
        carried = loan.outstanding_balance
        closed_on = (plan.repayments[-1]["date"] if plan.repayments else None) or plan.maturity or self.today
        loan.repayment_schedule.filter(is_paid=False).update(is_paid=True, paid_on=closed_on)
        loan.loan_status = "Closed"
        loan.payment_complete = True
        loan.is_overdue = False
        loan.outstanding_balance = ZERO
        plan.discrepancies["restructured_balance_carried"] = str(carried)
        loan.import_discrepancies = {**(loan.import_discrepancies or {}), "restructured_balance_carried": str(carried)}
        loan.save(update_fields=["loan_status", "payment_complete", "is_overdue", "outstanding_balance",
                                 "import_discrepancies"])
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.ROLLED_OVER,
            description=f"Restructured in Loandisk: balance {carried:,.2f} rolled into a new loan. Closed at zero.",
            amount=carried, performed_by=self.performed_by,
            metadata={"bulk_import": True, "source": SOURCE, "rolled_over_balance": str(carried)},
        )
        self.counts["restructured_closed"] += 1

    def _account_manager(self, plan):
        """The client's account manager: from the client plan (the lender's list), else Loandisk's loan
        officer when staff matching is on."""
        wanted = (self.client_plan.get(plan.ref) or {}).get("account_manager")
        if wanted:
            staff = self._staff(wanted, always=True)
            if staff is None:
                self._issue("warning", "borrower", plan.ref, f"account manager '{wanted}' is not a LendPoint staff "
                                                             "member — left blank.")
            return staff
        return self._staff(plan.raw.get("Loan Officer", ""))

    def _loan_officer(self, plan):
        """A migrated loan's officer: the client's account manager, else Loandisk's (if matching staff)."""
        member = plan.borrower.member if plan.borrower else None
        if member is not None and member.account_manager_id:
            return member.account_manager
        return self._staff((plan.full or {}).get("Loan Officer") or plan.borrower.raw.get("Loan Officer", ""))

    def _staff(self, name, always=False):
        """The LendPoint staff user with this full name, or None. Loandisk's own officer names only
        count when match_staff is on (they may be former staff)."""
        if not name or not (self.match_staff or always):
            return None
        if self._staff_cache is None:
            from tenant_accounts.models import TenantUser
            self._staff_cache = {}
            for u in TenantUser.objects.exclude(role="member"):
                self._staff_cache.setdefault(_norm(f"{u.first_name} {u.last_name}"), u)
        return self._staff_cache.get(_norm(name))

    def _create_opening_loan(self, plan):
        """A running (or defaulted) loan as an opening balance: the original loan's terms, and a schedule
        of only what is still owed on each of its rows. No repayment history and no ledger entries — the
        history stays in Loandisk. Frozen: no penalties, no at-maturity rollover or penalty."""
        from loans.models import LoanApplication, LoanAuditLog, LoanRepaymentSchedule
        from loans.services.sub_status import set_sub_status
        from loans.services.write_off_service import write_off

        owed = {c: sum((r[c] for r in plan.opening_rows), ZERO) for c in R.COMPONENTS}
        amount_due = owed["principal"] + owed["interest"] + owed["fees"]
        released_at = _aware(plan.release) if plan.release else None
        all_interest = sum((r["interest"] for r in plan.rows), ZERO)
        rate = plan.rate if plan.rate else (
            _q(all_interest / plan.principal * 100) if plan.principal and all_interest else Decimal("0.01"))
        last_due = max(r["date"] for r in plan.opening_rows)

        loan = LoanApplication(
            application_ref=plan.number, applicant=plan.borrower.member, loan_product=plan.product,
            principal_amount=plan.principal, interest_rate=rate,
            loan_yield=owed["interest"], processing_fee=owed["fees"], legal_fee=ZERO, legal_fee_rate=ZERO,
            total_repayment=amount_due, net_disbursement=plan.principal,
            outstanding_balance=amount_due + owed["penalty"], loan_penalty=owed["penalty"],
            loan_status="Active", approval_date=released_at, disbursement_date=released_at,
            due_date=plan.maturity or last_due,
            penalty_waived=True, maturity_action="none",
            is_overdue=last_due < self.today,
            needs_review=plan.review, imported_from=SOURCE, imported_on=self.today,
            source_status=plan.source_status[:60], import_discrepancies=plan.discrepancies,
            custom_fields=custom_columns(plan.full or {}, "loan"),
            external_ref=((plan.full or {}).get("Loan Id") or "")[:50],
        )
        loan.assigned_officer = self._loan_officer(plan)
        loan.save(skip_conflict_check=True)
        if released_at:
            LoanApplication.objects.filter(pk=loan.pk).update(application_date=released_at)
        self._record(SourceRecord.Entity.LOAN, plan.number, loan,
                     {"loans": plan.quick or {}, "loans_full": plan.full or {},
                      "schedule_terms": plan.schedule.terms if plan.schedule else {},
                      "opening_balance": {c: str(v) for c, v in owed.items()}},
                     self.export.table("loans_full").file if self.export.table("loans_full") else "")

        LoanRepaymentSchedule.objects.bulk_create([
            LoanRepaymentSchedule(
                loan=loan, installment_number=i, due_date=r["date"],
                amount_due=r["principal"] + r["interest"] + r["fees"], penalty_amount=r["penalty"],
                principal_due=r["principal"], interest_due=r["interest"], fee_due=r["fees"],
                row_type=r["row_type"], description=f"Opening balance — {r['description']}".strip(" —")[:255],
            )
            for i, r in enumerate(plan.opening_rows, start=1)
        ])
        loan.refresh_from_db()
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.DISBURSED,
            description=(f"Opening balance migrated from Loandisk on {self.today:%d/%m/%Y}: principal "
                         f"{owed['principal']:,} | interest {owed['interest']:,} | fees {owed['fees']:,} | penalty "
                         f"{owed['penalty']:,}. Original loan {plan.principal:,} released "
                         f"{plan.release:%d/%m/%Y}; its repayment history stays in Loandisk. Status in Loandisk: "
                         f"{plan.source_status}. No new interest, penalties or rollover after the move."),
            amount=amount_due + owed["penalty"], performed_by=self.performed_by,
            metadata={"bulk_import": True, "source": SOURCE, "batch": self.batch.pk, "opening_balance": True},
        )
        if plan.status == "Written_Off":
            write_off(loan, reason=f"Defaulted in Loandisk ({plan.source_status})", performed_by=self.performed_by,
                      on=self.today, sub_status=plan.sub_status)
        elif plan.sub_status is not None:
            set_sub_status(loan, plan.sub_status, performed_by=self.performed_by,
                           note=f"Loandisk status: {plan.source_status}")
        loan.refresh_from_db()
        return loan

    # ── Guarantors, collateral, comments, audit ───────────────────────────────

    def _loan(self, number):
        plan = self.loans.get(str(number).strip())
        return plan.loan if plan else None

    def _import_guarantors(self):
        from loans.models import LoanGuarantor
        from members.models import Member
        from members.utils.normalize_phone import normalize_phone

        table = self.export.table("guarantors")
        if table is None:
            return
        for row_no, rec in table.rows:
            phone = normalize_phone(rec.get("Mobile", "")) if rec.get("Mobile") else ""
            phone = "" if phone.startswith("Invalid") else phone
            title, _ = _parse_name(rec.get("Full Name", ""), "", "")
            name = rec.get("Full Name", "")
            if title:
                name = name[len(title):].strip()
            for number in [n.strip() for n in re.split(r"[,;]", rec.get("Guarantor in Loans#", "")) if n.strip()]:
                ref = f"{number}|{phone or _norm(name)}"
                if self._existing(SourceRecord.Entity.GUARANTOR, ref):
                    continue
                loan = self._loan(number)
                if loan is None:
                    self._issue("warning", "guarantor", name, f"loan {number} wasn't imported — guarantor skipped.")
                    continue
                member = Member.objects.filter(tenant_user__phone_number=phone).first() if phone else None
                g = LoanGuarantor.objects.create(
                    loan_application=loan, member=member, full_name=name[:100], phone_number=phone[:15] or None,
                    email=rec.get("Email") or None, business_name=rec.get("Business", "")[:200],
                )
                self._record(SourceRecord.Entity.GUARANTOR, ref, g, rec, table.file, row_no)
                self.counts["guarantors"] += 1

    def _import_collateral(self):
        from loans.models import LoanCollateral

        table = self.export.table("collateral_full")
        if table is None:
            if self.export.table("collateral"):
                self._issue("warning", "collateral", "", "Only the quick collateral export was given — it has no "
                            "loan number or value. Export all pages from Collateral to import collateral.")
            return
        for row_no, rec in table.rows:
            number = rec.get("Loan #", "")
            name = rec.get("Product Name") or rec.get("Name") or rec.get("Collateral Type") or "Collateral"
            ref = f"{number}|{rec.get('Serial Number') or rec.get('Registration Number') or ''}|{_norm(name)}"
            if self._existing(SourceRecord.Entity.COLLATERAL, ref):
                continue
            loan = self._loan(number)
            if loan is None:
                skipped = (self.loans.get(str(number).strip()) or LoanPlan(number="")).skip
                if not skipped:
                    self._issue("warning", "collateral", name, f"loan {number} wasn't imported — collateral skipped.")
                continue
            made = R.dmy(rec.get("Date Of Manufacturer"))
            ctype = _collateral_type(rec.get("Collateral Type"), name)
            # Loandisk's one "Serial Number" is the chassis number on a vehicle.
            serial = rec.get("Serial Number", "") or (_custom_value(rec, "title", "number") if ctype == "land" else "")
            mileage = re.sub(r"\D", "", rec.get("Mileage", ""))
            c = LoanCollateral.objects.create(
                loan=loan, type=ctype, name=name[:200],
                description=rec.get("Description", ""), condition=rec.get("Collateral Condition", "")[:50],
                valuation=R.amount(rec.get("Collateral Value")), valuation_date=R.dmy(rec.get("Collateral Add Date")),
                custody=_custody(rec.get("Status Name")),
                custody_since=R.dmy(rec.get("Collateral Add Date")),
                registration_number=rec.get("Registration Number", "")[:50],
                serial_number=serial[:100], chassis_number=serial[:50] if ctype == "vehicle" else "",
                make_model=rec.get("Model Name", "")[:100], custom_fields=custom_columns(rec, "collateral"),
                model_number=rec.get("Model Number", "")[:100], colour=rec.get("Colour", "")[:30],
                year_of_manufacture=made.year if made else None, mileage=int(mileage) if mileage else None,
                engine_number=rec.get("Engine Number", "")[:50],
                location=(rec.get("Collateral Address") or _custom_value(rec, "location", "area") or "")[:255],
                imported_from=SOURCE,
            )
            if ctype == "other":
                self._issue("info", "collateral", name, f"type '{rec.get('Collateral Type')}' imported as Other.")
            self._record(SourceRecord.Entity.COLLATERAL, ref, c, rec, table.file, row_no)
            self.counts["collateral"] += 1

    def _import_comments(self):
        from loans.models import LoanNote

        table = self.export.table("comments")
        if table is None:
            return
        by_label = defaultdict(list)
        for b in self.borrowers.values():
            if b.member is not None:
                by_label[_norm(f"{b.first} {b.last} - {b.raw.get('Business', '')}")].append(b)
                by_label[_norm(f"{b.first} {b.last}")].append(b)
        for row_no, rec in table.rows:
            when = R.dmy_time(rec.get("Date"))
            text = rec.get("Comments", "")
            label = _norm(rec.get("Borrower", ""))
            ref = f"{label}|{when:%Y-%m-%d %H:%M}|{hashlib.sha1(text.encode()).hexdigest()[:16]}"
            if self._existing(SourceRecord.Entity.COMMENT, ref):
                continue
            matches = by_label.get(label) or by_label.get(_norm(label.split(" - ")[0]))
            if not matches or len(matches) > 1:
                self._issue("warning", "comment", rec.get("Borrower", ""),
                            "can't tell which borrower this comment belongs to — skipped.")
                continue
            borrower = matches[0]
            loans = [p for p in self.loans.values() if p.borrower is borrower and p.loan is not None]
            loan = None
            if len(loans) == 1:
                loan = loans[0].loan
            else:
                open_then = [p for p in loans if p.release and p.release <= when.date()
                             and (p.status != "Closed" or not p.repayments or p.repayments[-1]["date"] >= when.date())]
                if len(open_then) == 1:
                    loan = open_then[0].loan
                else:
                    self._issue("info", "comment", rec.get("Borrower", ""), "borrower has several loans — comment "
                                "attached to the client, not a loan.")
            note = LoanNote.objects.create(
                member=borrower.member, loan=loan, text=text, author_name=rec.get("Staff", "")[:150],
                imported_from=SOURCE, created_at=timezone.make_aware(when),
            )
            self._record(SourceRecord.Entity.COMMENT, ref, note, rec, table.file, row_no)
            self.counts["comments"] += 1

    def _import_audit(self):
        table = self.export.table("audit")
        if table is None:
            return
        loans_by_number = {n: p.loan for n, p in self.loans.items() if p.loan is not None}
        existing = set(ImportedAuditEntry.objects.filter(source=SOURCE).values_list("fingerprint", flat=True))
        new, seen = [], Counter()
        for _, rec in table.rows:
            when = R.dmy_time(rec.get("Time"))
            # Identical rows are real (three 22,700 repayments logged in the
            # same minute): the n-th copy gets its own fingerprint.
            key = "|".join([SOURCE, rec.get("Time", ""), rec.get("Staff", ""), rec.get("Category", ""),
                            rec.get("Message", ""), rec.get("Action", "")])
            seen[key] += 1
            fp = hashlib.sha256(f"{key}|{seen[key]}".encode()).hexdigest()
            if fp in existing:
                continue
            m = re.search(r"Loan#\s*(\d+)", rec.get("Message", ""))
            loan = loans_by_number.get(m.group(1)) if m else None
            new.append(ImportedAuditEntry(
                batch=self.batch, source=SOURCE, occurred_at=timezone.make_aware(when),
                branch_name=rec.get("Logged in Branch", "")[:150], staff_name=rec.get("Staff", "")[:150],
                category=rec.get("Category", "")[:100], message=rec.get("Message", ""),
                action=rec.get("Action", "")[:100], ip=rec.get("IP", "")[:64], loan=loan,
                member=loan.applicant if loan else None, fingerprint=fp,
            ))
        ImportedAuditEntry.objects.bulk_create(new)
        self.counts["audit_entries"] += len(new)
