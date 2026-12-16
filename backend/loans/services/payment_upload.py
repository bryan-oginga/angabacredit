"""
Upload a file of payments received (an MTN MoMo or Airtel Money statement, a
bank statement, or a sheet a cashier kept) and post each one as a repayment.

Unlike the loan-book import (loan_bulk_import, for migrating history), this
is for day-to-day money that came in outside the automatic payment callbacks:

  - A row finds its loan with the same rules as a live paybill payment
    (repayment_allocation.open_loan_for_payment): the Account column (the
    reference / message the payer typed) as loan ref, ID, membership number or
    phone, then the payer's number (an MTN statement's "From", e.g.
    "FRI:256772123456/MSISDN"). Several clients fitting means no match — the
    row is reported, never guessed. A client with several open loans pays them
    in the organisation's repayment order; any excess follows spill-over.
  - Each payment goes through record_manual_repayment — the same path as
    "Record repayment" on the loan page — so the schedule, ledger, wallet
    spill-over, audit log and the borrower's SMS receipt all behave the same.
  - Re-uploading the same file is safe: a reference (MoMo transaction ID / bank ref)
    already on the ledger is skipped.
  - dry_run=True validates and previews; dry_run=False posts the valid rows.
"""
import logging
import re
from datetime import date
from decimal import Decimal

from django.db.models import Q

from finance.models.general_ledger import GeneralLedger
from loans.services.loan_bulk_import import (
    COLUMNS_BY_KIND, SAMPLE_ROWS, BulkImportFileError, Column, RowResult, _date, _flatten, _money,
    build_template, read_table,
)
from loans.services.manual_repayment_service import RepaymentNotAllowed, record_manual_repayment
from loans.services.repayment_allocation import open_loan_for_payment
from settings.utils import tenant_localdate

logger = logging.getLogger("loans.payment_upload")

KIND = "payments"

PAYMENT_COLUMNS = [
    Column("account", "Account", False,
           ("loan number", "loan no", "loan ref", "loan reference", "loan id", "loan account",
            "a c no", "ac no", "account no", "account number", "account reference",
            "note", "message", "note message", "payer note", "payer message", "reason", "narration",
            "description", "remarks", "details"),
           "Loan Number, ID number, phone or membership number — whatever the borrower typed as the "
           "reference / message. MTN MoMo's 'Note' or 'Message' column works."),
    Column("phone", "Phone", False,
           ("phone number", "mobile", "mobile number", "msisdn", "sender phone", "sender", "sender number",
            "sender msisdn", "sender mobile number", "from", "from msisdn", "from number", "payer",
            "payer number", "payer msisdn", "paid by", "customer phone", "customer number", "subscriber"),
           "Who paid. Used when Account doesn't match. MTN MoMo's 'From' (FRI:2567…/MSISDN) works."),
    Column("id_number", "ID Number", False, ("id no", "national id", "national id number", "nin")),
    Column("amount", "Amount", True,
           ("amount paid", "paid in", "credit", "credit amount", "paid", "payment amount", "deposit",
            "deposits", "money in", "amount ugx", "transaction amount", "received"),
           "Rows with no amount paid in (withdrawals, or negative amounts on a MoMo statement) are skipped."),
    Column("payment_date", "Payment Date", True,
           ("date", "date time", "transaction date", "transaction date time", "transaction time",
            "value date", "paid on", "payment date", "posting date"),
           "YYYY-MM-DD or DD/MM/YYYY; a time after the date is ignored."),
    Column("reference", "Reference", False,
           ("id", "financial transaction id", "external transaction id", "transaction id", "txn id",
            "receipt", "receipt no", "receipt number", "trans id", "transaction code", "transaction ref",
            "ref", "bank ref", "bank reference", "cheque no"),
           "MoMo transaction ID or bank reference. Strongly recommended: it's how re-uploads are detected."),
    Column("method", "Method", False, ("payment method", "mode", "payment mode", "channel"),
           "MTN, Airtel, Bank or Cash. Blank uses the method chosen on upload."),
    Column("status", "Transaction Status", False, ("transaction status", "status"),
           "If present, only 'Completed' rows are posted."),
]

COLUMNS_BY_KIND[KIND] = PAYMENT_COLUMNS
SAMPLE_ROWS[KIND] = {
    "account": "1000001", "phone": "0772123456", "id_number": "", "amount": 50000,
    "payment_date": "2026-11-05", "reference": "12345678901", "method": "MTN", "status": "",
}

# "mpesa" is the engine's stored value for the main mobile-money account: MTN Mobile Money here.
METHODS = {"bank": "bank", "eft": "bank", "rtgs": "bank", "cheque": "bank", "transfer": "bank",
           "bank transfer": "bank", "cash": "cash",
           "mtn": "mpesa", "mtn momo": "mpesa", "momo": "mpesa", "mtn mobile money": "mpesa", "mobile money": "mpesa",
           "momopay": "mpesa", "momo pay": "mpesa",
           "airtel": "airtel", "airtel money": "airtel"}


def build_payments_template() -> bytes:
    return build_template(KIND)


def _date_loose(text, errors, date_order):
    """Statement dates often carry a time ('05-11-2026 14:33:12'); fall back to the date part."""
    text = (text or "").strip()
    first_try = []
    value = _date(text, "Payment Date", first_try, date_order, required=True)
    if value is None and " " in text and ":" in text:
        value = _date(text.split(" ")[0], "Payment Date", [], date_order, required=True)
    if value is None:
        errors.extend(first_try)
    return value


def _msisdn_from(text):
    """
    The payer's number from a Phone / From cell: MTN MoMo's 'FRI:256772123456/MSISDN' or
    'ID:256772123456/MSISDN', '256772123456 - JOHN DOE', or plain '0772123456'.
    Masked numbers ('2567****456') are useless → None.
    """
    text = (text or "").strip()
    if not text:
        return None
    momo = re.search(r"(?:FRI|ID):\+?(\d{9,15})", text, re.IGNORECASE)
    if momo:
        return momo.group(1)
    number = text.split(" - ")[0].strip()
    return None if "*" in number else number


HOW = {"id_number": "ID number", "membership_number": "membership number", "phone": "phone (account)",
       "msisdn": "payer's phone", "msisdn_hash": "payer's phone"}


class PaymentUploadService:

    def __init__(self, request, *, date_order="dmy", default_method="mpesa"):
        self.request = request
        self.date_order = date_order if date_order in ("dmy", "mdy") else "dmy"
        self.default_method = default_method if default_method in ("mpesa", "airtel", "bank", "cash") else "mpesa"
        self.today = tenant_localdate()
        self.performed_by = getattr(request.user, "email", None) or str(request.user)
        self._access = {}
        self._matches = {}

    # ── Lookups ────────────────────────────────────────────────────────────────

    def _can_post_to(self, loan):
        """Same branch/officer scoping as the loan page; cached — the check reads plan features."""
        from loans.api.permissions.loan_permissions import CanViewLoan
        key = (loan.branch_id, loan.assigned_officer_id)
        if key not in self._access:
            self._access[key] = CanViewLoan().has_object_permission(self.request, None, loan)
        return self._access[key]

    # ── Run ────────────────────────────────────────────────────────────────────

    def run(self, uploaded_file, dry_run=True):
        # Statement exports carry a block of account details above the header row.
        records, present = read_table(uploaded_file, KIND, header_scan=20)
        if not records:
            raise BulkImportFileError("The file has no data rows.")
        if not ({"account", "phone", "id_number"} & present):
            raise BulkImportFileError(
                "The file needs a column saying who paid: Account / Loan Number, Phone or ID Number."
            )

        refs = {r.get("reference", "").strip() for _, r in records if r.get("reference", "").strip()}
        on_ledger = set()
        if refs:
            on_ledger = {
                v for pair in GeneralLedger.objects.filter(
                    Q(reference__in=refs) | Q(mpesa_receipt__in=refs),
                    entry_type=GeneralLedger.EntryType.CREDIT,
                ).values_list("reference", "mpesa_receipt") for v in pair if v
            }

        parsed = []
        for row_no, rec in records:
            errors, notes = [], []
            amount = _money(rec.get("amount"), "Amount", [], required=False)
            txn_status = rec.get("status", "").strip().lower()
            reference = rec.get("reference", "").strip()[:100]

            if not amount or amount <= 0:
                result = RowResult(row=row_no, loan_number=rec.get("account", ""), label="—", status="skipped")
                result.notes = ["No amount paid in — skipped."]
                parsed.append((row_no, result, None, None, None, None, None))
                continue
            if txn_status and txn_status not in ("completed", "complete", "success", "successful"):
                result = RowResult(row=row_no, loan_number=rec.get("account", ""), label=f"{amount:,}",
                                   status="skipped")
                result.notes = [f"Transaction status is '{rec.get('status')}' — skipped."]
                parsed.append((row_no, result, None, None, None, None, None))
                continue

            paid_on = _date_loose(rec.get("payment_date"), errors, self.date_order)
            if paid_on and paid_on > self.today:
                errors.append("Payment Date: is in the future.")

            loan, how = self._match(rec)
            if loan is None:
                errors.append(how)
            else:
                if how:
                    notes.append(how)
                if not self._can_post_to(loan):
                    errors.append("You don't have access to this client's loans.")
                elif paid_on and loan.disbursement_date and paid_on < loan.disbursement_date.date():
                    errors.append("Payment Date: before the loan was released — check the date format.")

            method = METHODS.get(rec.get("method", "").strip().lower(), self.default_method)
            label = f"{loan.applicant.full_name if loan else '?'} · {amount:,} · {paid_on or rec.get('payment_date', '')}"
            result = RowResult(row=row_no, loan_number=loan.application_ref if loan else rec.get("account", ""),
                               label=label, errors=errors, notes=notes)
            parsed.append((row_no, result, loan, amount, paid_on, reference, method))

        # Oldest first, so each payment settles installments in the order it happened.
        parsed.sort(key=lambda p: (p[4] or date.max, p[0]))
        seen_refs = set()
        results = []
        for row_no, result, loan, amount, paid_on, reference, method in parsed:
            results.append(result)
            if result.status == "skipped":
                continue
            if not result.errors and reference:
                if reference in on_ledger:
                    result.errors.append(f"Reference {reference} is already recorded — skipped.")
                elif reference in seen_refs:
                    result.errors.append(f"Reference {reference} appears twice in this file.")
                seen_refs.add(reference)
            if not result.errors and not reference:
                result.notes.append("No reference — uploading this row again would post it twice.")
            if not result.errors and amount > (loan.outstanding_balance or 0):
                result.notes.append(
                    f"More than the loan's balance ({loan.outstanding_balance:,}) — the excess goes to the "
                    "client's other loans or wallet."
                )
            if result.errors:
                result.status = "error"
                continue
            if dry_run:
                continue
            try:
                record_manual_repayment(
                    loan=loan, amount=amount, payment_date=paid_on, payment_method=method,
                    reference=reference, notes="Uploaded payment",
                    performed_by=self.performed_by,
                    audit_metadata={"payment_upload": True},
                )
                result.status = "imported"
            except RepaymentNotAllowed as exc:
                result.status, result.errors = "error", [str(exc)]
            except Exception as exc:
                logger.warning("[PaymentUpload] row %s (%s) failed: %s", row_no, loan.application_ref, exc)
                result.status, result.errors = "error", _flatten(exc)

        results.sort(key=lambda r: r.row)
        summary = {
            "total": len(results),
            "valid": sum(r.status in ("valid", "imported") for r in results),
            "errors": sum(r.status == "error" for r in results),
            "skipped": sum(r.status == "skipped" for r in results),
            "imported": sum(r.status == "imported" for r in results),
            "amount": str(sum(
                (p[3] for p in parsed if p[3] and p[1].status in ("valid", "imported")), Decimal("0.00"),
            )),
        }
        return {"dry_run": dry_run, "kind": KIND, "summary": summary, "rows": [r.as_dict() for r in results]}

    def _match(self, rec):
        """→ (loan, note) or (None, error). Cached: statements repeat the same payer."""
        account = rec.get("account", "").strip()
        msisdn = _msisdn_from(rec.get("phone", ""))
        id_number = rec.get("id_number", "").strip()
        key = (account.lower(), msisdn, id_number.lower())
        if key not in self._matches:
            loan, how = open_loan_for_payment(account, msisdn) if (account or msisdn) else (None, None)
            if loan is None and id_number and not how:
                loan, how = open_loan_for_payment(id_number)
            self._matches[key] = (loan, how)
        loan, how = self._matches[key]

        told = account or id_number or rec.get("phone", "").strip()
        if loan is None:
            if how:
                return None, (f"'{told}' matches more than one client, or a client with no open loan. "
                              "Record this one from the loan page.")
            return None, (f"No open loan matches '{told}'." if told else
                          "No Account, Phone or ID Number to match a loan.")
        if how in (None, "loan_ref"):
            return loan, ""
        return loan, f"Matched {loan.applicant.full_name} by {HOW.get(how, how)} → loan {loan.application_ref}."
