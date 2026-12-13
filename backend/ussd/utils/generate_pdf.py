"""
ussd/utils/generate_pdf.py

PDF generation with QR code, organization branding, and password protection.
Password is NOT embedded in the PDF — deliver it separately via SMS/USSD.
"""

import hashlib
import logging
import os
import tempfile
import base64
import io
from decimal import Decimal
from django.utils import timezone
from weasyprint import HTML
from django.template.loader import render_to_string
import pypdf
import qrcode
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("ussd.tasks.mini_statement")


# Maps GeneralLedger.TransactionType codes → human-readable labels for the PDF
_TX_TYPE_LABELS = {
    "DISBURSEMENT": "Loan Disbursement",
    "REPAYMENT":    "Loan Repayment",
    "FEE":          "Fee / Charge",
    "REFUND":       "Refund",
    "ADJUSTMENT":   "Balance Adjustment",
    "REVERSAL":     "Reversal",
    "SAVINGS":      "Savings",
    "WITHDRAWAL":   "Withdrawal",
}


def _normalize_ledger_entry(tx) -> dict:
    """
    Convert a GeneralLedger ORM object → plain dict the template can safely access.

    GeneralLedger fields used:
        entry_type          DEBIT | CREDIT
        transaction_type    DISBURSEMENT | REPAYMENT | FEE | ...
        amount              always positive Decimal
        balance_after       running balance after this entry
        transaction_date    datetime of the transaction
        mpesa_receipt       M-Pesa receipt (may be None)
        reference           fallback reference (may be None)
        description         narration text
    """
    is_debit = tx.entry_type == "DEBIT"

    # Signed amount: negative = money OUT of platform, positive = money IN
    signed_amount = -abs(float(tx.amount)) if is_debit else abs(float(tx.amount))

    ref = tx.mpesa_receipt or tx.reference or str(tx.id)

    return {
        "reference":        ref,
        "created_at":       tx.transaction_date,
        "transaction_type": _TX_TYPE_LABELS.get(tx.transaction_type, tx.transaction_type),
        "description":      tx.description or "",
        "amount":           signed_amount,           # negative = out, positive = in
        "running_balance":  float(tx.balance_after),
        "status":           "Completed",             # ledger entries are committed facts
        "entry_type":       tx.entry_type,           # DEBIT / CREDIT (for template if needed)
        # The statement shows every line as one of two kinds: money paid in
        # is a repayment, money paid out is a disbursement.
        "kind":             "Disbursement" if is_debit else "Repayment",
    }


def _generate_pdf(
    member,
    tenant_user,
    transactions: list,       # list of GeneralLedger ORM objects
    months: int,
    total_repaid,
    current_balance,
    schema_name: str,
) -> tuple[str, str]:
    """
    Render HTML → password-protected PDF with QR code and org branding.
    Returns (pdf_path, plain_text_password).

    The password is intentionally NOT included inside the PDF itself.
    Deliver it to the member via SMS or USSD after calling this function.
    """
    from clients.models import Client

    # ── 1. Fetch organization details (public schema) ─────────────────
    from lendpoint.pdf.brand import tenant_letterhead

    try:
        client      = Client.objects.get(schema_name=schema_name)
        org_name    = client.organization_name
        org_address = (
            getattr(client, "address", None)
            or getattr(client, "physical_address", None)
        )
    except Client.DoesNotExist:
        org_name    = schema_name
        org_address = None

    # ── 2. Normalize GeneralLedger ORM objects → plain dicts ──────────
    # This is the fix for: 'GeneralLedger' object has no attribute 'type'
    # The template only ever sees plain dicts — no ORM attribute lookups.
    from ussd.utils.org_name import member_facing_name
    org_name = member_facing_name(schema_name=schema_name)
    lh = tenant_letterhead(org_name)
    lh["name"] = lh["footer_name"] = org_name  # trading name first, as on USSD

    normalized_txs = [_normalize_ledger_entry(tx) for tx in transactions]

    # ── 3. Compute totals from normalized data ─────────────────────────
    total_disbursed  = sum(abs(tx["amount"]) for tx in normalized_txs if tx["amount"] < 0)
    total_repaid_pdf = sum(tx["amount"]      for tx in normalized_txs if tx["amount"] > 0)

    # ── 4. Summary: one row per kind (Repayment / Disbursement) ───────
    summary_rows = [
        {
            "label":  kind,
            "count":  sum(1 for tx in normalized_txs if tx["kind"] == kind),
            "amount": sum(abs(tx["amount"]) for tx in normalized_txs if tx["kind"] == kind),
        }
        for kind in ("Repayment", "Disbursement")
    ]

    # ── 5. Generate QR code ────────────────────────────────────────────
    qr_data = (
        f"Statement\n"
        f"Member: {tenant_user.first_name} {tenant_user.last_name}\n"
        f"ID: {getattr(member, 'membership_number', member.id)}\n"
        f"Period: {months} month(s)\n"
        f"Balance: {_cur()} {current_balance:,.2f}\n"
        f"Date: {timezone.now().strftime('%Y-%m-%d %H:%M')}"
    )
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(qr_data)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#194335", back_color="white")

    buffer = io.BytesIO()
    qr_img.save(buffer, format="PNG")
    qr_base64 = base64.b64encode(buffer.getvalue()).decode()

    # ── 6. Verification code (deterministic, refreshes daily) ──────────
    raw = f"{member.id}{months}{timezone.now().date()}"
    verification_code = hashlib.sha256(raw.encode()).hexdigest()[:6].upper()

    # ── 7. Build template context ──────────────────────────────────────
    period_label = {1: "1 Month", 3: "3 Months", 6: "6 Months", 12: "12 Months"}
    now = timezone.now()

    html_content = render_to_string(
        "statement/mini_statement.html",
        {
            "lh":                 lh,
            "currency":           _cur(),
            "member":             member,
            "tenant_user":        tenant_user,
            "transactions":       normalized_txs,   # plain dicts — safe for template
            "period_label":       period_label.get(months, f"{months} Months"),
            "total_repaid":       total_repaid_pdf,
            "total_disbursed":    total_disbursed,
            "current_balance":    current_balance,
            "generated_at":       now,
            "organization":       org_name,
            "tenant_address":     org_address,
            "qr_code_base64":     qr_base64,
            "summary_rows":       summary_rows,
            "verification_code":  verification_code,
            # pdf_password intentionally NOT in template — send via SMS/USSD
        },
    )

    # ── 9. Render to temp file ─────────────────────────────────────────
    with tempfile.NamedTemporaryFile(
        suffix=".pdf", delete=False, prefix=f"stmt_{member.id}_"
    ) as tmp:
        raw_pdf_path = tmp.name

    HTML(string=html_content).write_pdf(raw_pdf_path)

    # ── 10. Generate password ──────────────────────────────────────────
    membership_no = getattr(member, "membership_number", str(member.id))
    first_initial = (tenant_user.first_name or "X")[0].upper()
    last_initial  = (tenant_user.last_name  or "X")[0].upper()
    password      = f"{membership_no}{first_initial}{last_initial}".upper()

    # ── 11. Encrypt PDF ────────────────────────────────────────────────
    protected_path = raw_pdf_path.replace(".pdf", "_protected.pdf")
    reader = pypdf.PdfReader(raw_pdf_path)
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(password)

    with open(protected_path, "wb") as out:
        writer.write(out)

    os.remove(raw_pdf_path)  # Wipe unencrypted copy immediately

    logger.info(
        f"[PDF] Generated statement for member={member.id} "
        f"months={months} txns={len(normalized_txs)} password={password[:2]}***"
    )

    return protected_path, password
    # ↑ Caller must send `password` to the member via SMS/USSD.