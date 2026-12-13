import io
import logging
import re
from typing import Dict, List, Optional

logger = logging.getLogger("mpesa_parser_service")

_RECEIPT_START = re.compile(
    r"^([A-Z0-9]{8,12})\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s+"
)
_TX_PATTERN = re.compile(
    r"^([A-Z0-9]{8,12})\s+"
    r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s+"
    r"(.+?)\s+"
    r"(Completed|Failed)\s+"
    r"(-?[\d,]+\.?\d*)\s+"
    r"(-?[\d,]+\.?\d*)",
    re.IGNORECASE,
)
_HOLDER_LABELS = r"(?:Customer Name|Mobile Number|Email Address|Statement Period|Request Date)"
# Value runs up to the next header label — some layouts put several on one line.
_HOLDER_VALUE = r"(.*?)(?=[ \t]+" + _HOLDER_LABELS + r"|$)"
_HOLDER_LABEL_RE = re.compile(r"^\s*" + _HOLDER_LABELS, re.I)
_HOLDER_FIELDS = {
    "name":  re.compile(r"Customer Name" + _HOLDER_VALUE, re.I | re.M),
    "phone": re.compile(r"Mobile Number" + _HOLDER_VALUE, re.I | re.M),
    "email": re.compile(r"Email Address" + _HOLDER_VALUE, re.I | re.M),
}
# A receipt + timestamp anywhere on the page = a transaction row.
_ANY_RECEIPT = re.compile(r"\b[A-Z0-9]{8,12}\s+\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}")
_SUMMARY_STATEMENT_ERROR = (
    "summary_statement: This is an M-PESA Summary Statement — it only has totals, "
    "not individual transactions, so it can't be scored. Ask the client for the "
    "full M-PESA statement (all transactions) for the last 6 months."
)
_SKIP = {
    "Receipt No.", "Completion Time", "Page ", "M-PESA STATEMENT",
    "DETAILED STATEMENT", "SUMMARY", "TRANSACTION TYPE",
    "Statement Verification", "Disclaimer", "For self-help",
    "conditions apply", "www.safaricom", "Twitter", "Facebook",
}


def _workspace_is_kenyan() -> bool:
    """M-Pesa wording only for Kenyan workspaces (Settings → Localization)."""
    try:
        from settings.models.localization_settings import DEFAULT_COUNTRY, LocalizationSettings
        code = LocalizationSettings.objects.values_list("country_code", flat=True).first()
        return (code or DEFAULT_COUNTRY) == "KE"
    except Exception:
        return True


class MpesaParserService:

    def extract_statement_data_from_bytes(
        self, pdf_bytes: bytes, password: Optional[str] = None
    ) -> Dict:
        buf = self._handle_encryption(pdf_bytes, password)
        data = self._parse_buffer(buf)
        # Decrypted copy for the Claude fallback — the API rejects
        # password-protected PDFs.
        data["pdf_bytes"] = buf.getvalue()
        return data

    def extract_statement_data(self, pdf_path: str, password: Optional[str] = None) -> Dict:
        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()
        return self.extract_statement_data_from_bytes(pdf_bytes, password)

    @staticmethod
    def _unlocked_reader(pdf_bytes: bytes, password: Optional[str]):
        """
        A pypdf reader with the password checked (and applied, if encrypted).
        pypdf.decrypt() gives a clear PasswordType result:
          NOT_DECRYPTED (0) = wrong password
          USER_PASSWORD (1) = correct
          OWNER_PASSWORD(2) = correct

        Raises ValueError with a prefix tag so the view can classify exactly:
          "requires_password:..." — no password provided for encrypted PDF
          "incorrect_password:..." — wrong password provided
        """
        import pypdf
        from pypdf import PasswordType

        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))

        if not reader.is_encrypted:
            return reader

        kenya = _workspace_is_kenyan()
        if not password:
            raise ValueError(
                "requires_password: This document is password protected. "
                + ("Enter the 6-digit passcode M-Pesa sent to your phone."
                   if kenya else "Enter the password or code sent with the statement.")
            )

        result = reader.decrypt(password)

        if result == PasswordType.NOT_DECRYPTED:
            raise ValueError(
                "incorrect_password: The passcode you entered is incorrect. "
                + ("Please check the 6-digit code sent to your phone by M-Pesa and try again."
                   if kenya else "Please check the password sent with the statement and try again.")
            )
        return reader

    @staticmethod
    def precheck(pdf_bytes: bytes, password: Optional[str]) -> None:
        """Fast checks for the upload request — password, then summary
        statement — without rewriting the whole PDF (that happens in the worker)."""
        reader = MpesaParserService._unlocked_reader(pdf_bytes, password)
        if len(reader.pages) <= 2:
            MpesaParserService.check_not_summary_statement(pdf_bytes, password)

    @staticmethod
    def _handle_encryption(pdf_bytes: bytes, password: Optional[str]) -> io.BytesIO:
        """Decrypted copy of the PDF (the original bytes if it isn't encrypted)."""
        reader = MpesaParserService._unlocked_reader(pdf_bytes, password)
        if not reader.is_encrypted:
            return io.BytesIO(pdf_bytes)

        import pypdf
        writer = pypdf.PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        out = io.BytesIO()
        writer.write(out)
        out.seek(0)
        return out

    @staticmethod
    def _page_texts(buf: io.BytesIO):
        """Yield (page_number, text) for every page.

        pdfium (PDFium's C text extractor) reads a page in ~10 ms; pdfplumber
        takes ~0.5 s a page locally and several times that on the throttled
        worker, so a 250-page M-Pesa statement ran past the task's time limit,
        the worker was killed and staff saw "File too large" (2026-12-04).
        pdfplumber stays as the fallback if pdfium can't open the file.
        """
        buf.seek(0)
        try:
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(buf.getvalue())
        except Exception as exc:
            logger.warning("pdfium could not open the PDF (%s) — using pdfplumber", exc)
            pdf = None

        if pdf is not None:
            try:
                logger.info("PDF has %d page(s)", len(pdf))
                for i in range(len(pdf)):
                    page = pdf[i]
                    textpage = page.get_textpage()
                    try:
                        text = textpage.get_text_range() or ""
                        yield i + 1, text.replace("\r\n", "\n").replace("\r", "\n")
                    finally:
                        textpage.close()
                        page.close()
            finally:
                pdf.close()
            return

        import pdfplumber
        buf.seek(0)
        with pdfplumber.open(buf) as plumber:
            logger.info("PDF has %d page(s)", len(plumber.pages))
            for page in plumber.pages:
                try:
                    yield page.page_number, page.extract_text() or ""
                finally:
                    page.flush_cache()   # free memory after every page

    def _parse_buffer(self, buf: io.BytesIO) -> Dict:
        n_pages      = 0
        holder       = {}
        current_line = None   # carries an incomplete transaction line across page boundaries
        joined_lines = []     # fully assembled transaction lines ready for field extraction

        for page_number, page_text in self._page_texts(buf):
            n_pages = page_number
            if page_number == 1:
                holder = self._extract_holder(page_text)

            for raw in page_text.splitlines():
                line = raw.strip()
                if not line:
                    continue
                if any(tok in line for tok in _SKIP):
                    continue
                if _RECEIPT_START.match(line):
                    if current_line:
                        joined_lines.append(current_line)
                    current_line = line
                else:
                    if current_line:
                        current_line = current_line + " " + line

        # flush the last in-flight line
        if current_line:
            joined_lines.append(current_line)

        transactions = self._extract_fields(joined_lines)
        transactions = sorted(
            transactions, key=lambda x: x.get("datetime", ""), reverse=True
        )
        logger.info("Extracted %d transactions from %d pages", len(transactions), n_pages)

        return {
            "raw_text":    "",   # intentionally empty — not accumulated to save memory
            "transactions": transactions,
            "holder":       holder,
        }

    @staticmethod
    def check_not_summary_statement(pdf_bytes: bytes, password: Optional[str] = None) -> None:
        """Raise ValueError("summary_statement: …") for Safaricom's one-page
        Summary Statement, which has category totals but no transactions."""
        import pdfplumber
        buf = MpesaParserService._handle_encryption(pdf_bytes, password)
        with pdfplumber.open(buf) as pdf:
            if len(pdf.pages) > 2:
                return
            text = (pdf.pages[0].extract_text() or "").upper()
        if "SUMMARY STATEMENT" in text and not _ANY_RECEIPT.search(text):
            raise ValueError(_SUMMARY_STATEMENT_ERROR)

    @staticmethod
    def _extract_holder(page_text: str) -> Dict:
        """Account holder name/phone/email from the statement header, so a
        report can be printed before the analysis is assigned to a member."""
        holder = {}
        for key, rx in _HOLDER_FIELDS.items():
            m = rx.search(page_text)
            value = m.group(1).strip(" \t:") if m else ""
            # An empty field is followed straight by the next label.
            if value and not _HOLDER_LABEL_RE.match(value):
                holder[key] = value
        return holder

    @staticmethod
    def _extract_fields(joined: List[str]) -> List[Dict]:
        """
        Pass 2 — regex field extraction from already-joined transaction lines.
        Kept separate so _parse_transactions() can reuse it for single-page callers.
        """
        txs = []
        for line in joined:
            m = _TX_PATTERN.match(line)
            if not m:
                continue
            amount  = float(m.group(5).replace(",", ""))
            balance = float(m.group(6).replace(",", ""))
            txs.append({
                "receipt":  m.group(1),
                "datetime": m.group(2),
                "details":  m.group(3).strip(),
                "status":   m.group(4),
                "paid_in":  round(amount  if amount > 0 else 0.0, 2),
                "paid_out": round(abs(amount) if amount < 0 else 0.0, 2),
                "balance":  round(balance, 2),
            })
        logger.info("Parsed %d transactions", len(txs))
        return txs

    @staticmethod
    def _parse_transactions(lines: List[str]) -> List[Dict]:
        """
        Legacy single-page entry point — joins continuation lines then delegates
        to _extract_fields. Kept for any callers outside _parse_buffer.
        """
        joined  = []
        current = None
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            if any(tok in line for tok in _SKIP):
                continue
            if _RECEIPT_START.match(line):
                if current:
                    joined.append(current)
                current = line
            else:
                if current:
                    current = current + " " + line
        if current:
            joined.append(current)
        return MpesaParserService._extract_fields(joined)