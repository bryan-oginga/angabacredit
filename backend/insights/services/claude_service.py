import base64
import json
import logging

from django.conf import settings

logger = logging.getLogger("insights.claude")

_FINANCIAL_SYSTEM = (
    "You are a financial analyst specialising in microfinance credit assessment for African "
    "markets (Kenya, Uganda, Tanzania, Rwanda, Zambia, Botswana, Nigeria, Ghana, South Africa). "
    "You evaluate bank and mobile-money transaction data and return credit assessments as "
    "structured JSON. Be specific with numbers. Return ONLY valid JSON — no markdown, no prose.\n\n"
    "Write like an experienced, fair-minded loan officer who understands the local economy:\n"
    "- Most microfinance borrowers live close to the line. Spending roughly what they earn is "
    "normal for a mobile-money wallet, not a warning sign.\n"
    "- Fuliza and short-term overdrafts are everyday working capital in Kenya. Using them AND "
    "repaying them is evidence of credit discipline.\n"
    "- Lead with the borrower's strengths, then name concerns as things to manage, each with a "
    "practical mitigation (smaller first loan, weekly instalments, guarantor, savings top-up).\n"
    "- Never use alarmist words such as 'unacceptable', 'insolvency', 'chronic', 'critically', "
    "'severe' or 'distressed'. The lender makes the final decision; you help them lend safely."
)

_IDENTITY_SYSTEM = (
    "You are a document-verification expert specialising in African government identity "
    "documents: National IDs, Passports, Driving Licences from KE, UG, TZ, RW, ZM, BW, NG, GH, ZA, ET. "
    "Analyse the image for authenticity and return ONLY valid JSON — no markdown, no prose."
)

_PARSER_SYSTEM = (
    "You are a financial document parser. Extract transactions from any bank or mobile money "
    "statement — M-Pesa, Equity, KCB, Co-op, Stanbic, GTBank, FNB, Absa, Standard Bank, "
    "Zenith, Access Bank, UBA, or any other African bank or mobile money provider. "
    "Return ONLY valid JSON — no markdown, no prose."
)

_PARSER_PROMPT = """Extract the transactions from this bank or mobile money statement.

Return ONLY valid JSON with EXACTLY this structure:
{
  "bank_name": "<detected bank or mobile money provider name>",
  "currency": "<ISO code: KES|UGX|TZS|RWF|ZMW|BWP|NAD|NGN|GHS|ZAR|ETB|USD|etc>",
  "account_holder": "<name if visible, else null>",
  "period": {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"},
  "rows": [
    ["YYYY-MM-DD HH:MM:SS", "<description>", <paid_in>, <paid_out>, <balance>, "<ref or null>"]
  ]
}

One row per transaction, in this order: datetime, description, paid_in (money received,
0 if none), paid_out (money sent/spent/charged, 0 if none), running balance after it
(0 if not shown), reference/receipt number (null if none).

Rules:
- Normalise ALL dates to YYYY-MM-DD HH:MM:SS (00:00:00 if there is no time); read
  day/month order from the statement (e.g. 07-05-26 on a Kenyan statement is 7 May 2026)
- Numbers only: no currency symbols, no thousands commas (1,000.00 → 1000.00)
- Each row has EITHER paid_in > 0 OR paid_out > 0, never both
- Skip opening/closing balance and brought-forward (B/F, C/F) lines — they are not transactions
- Include EVERY transaction on these pages — do not summarise, sample or truncate
- Keep descriptions short (under 60 characters)"""

_IDENTITY_PROMPT = """Analyse this identity document image carefully.

Checks to perform:
1. Digital tampering signs (pixel inconsistencies, cloning artefacts, splicing)
2. Font and text consistency with known government ID formats
3. Presence of security features (watermark, hologram, microtext)
4. Structural and layout validity for the detected document type
5. Date extraction and logical consistency

Return ONLY valid JSON with EXACTLY this structure:
{
  "authenticityScore": <integer 0-100>,
  "isTampered": <boolean>,
  "confidence": <integer 0-100>,
  "findings": [
    {"type": "pass|warning|fail", "label": "<check name>", "description": "<specific detail>"}
  ],
  "documentType": "<National ID|Passport|Driving Licence|Other>",
  "issueDate": "<YYYY-MM-DD or Unknown>",
  "expiryDate": "<YYYY-MM-DD or Unknown>",
  "securityFeatures": {
    "watermark": <boolean>,
    "hologram": <boolean>,
    "microtext": <boolean>
  }
}

Score guidelines:
90-100 Clearly authentic — all features verified
70-89  Likely authentic — minor quality issues only
50-69  Questionable — inconsistencies present
30-49  Likely tampered
0-29   Clearly fake / heavily altered"""


def _strip_code_fence(text: str) -> str:
    """Remove ```json ... ``` wrappers Claude sometimes adds despite instructions."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        inner = lines[1:-1] if lines[-1].strip() == "```" else lines[1:]
        text = "\n".join(inner).strip()
    return text


# Statement parsing limits (see ClaudeService.parse_statement).
PAGES_PER_CHUNK = 3
TEXT_CHUNK_CHARS = 12000
CHUNK_MAX_TOKENS = 32000   # streamed, so no HTTP timeout


def _chunk_note(first_page, last_page, total_pages):
    if total_pages <= 1:
        return "This is the whole statement."
    return (f"These are pages {first_page}-{last_page} of a {total_pages}-page statement. "
            "Extract only the transactions on these pages.")


def _num(value):
    if value in (None, ""):
        return 0.0
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return 0.0


def _merge_parts(parts):
    """Combine chunk results into the parser's usual shape: header fields + transaction dicts."""
    merged = {"bank_name": None, "currency": None, "account_holder": None,
              "period": {"from": None, "to": None}, "transactions": []}
    for part in parts:
        if not part:
            continue
        if "transactions" in part and "rows" not in part:   # already merged (a split chunk)
            rows, ready = [], part["transactions"]
        else:
            rows, ready = part.get("rows") or [], []
        for key in ("bank_name", "currency", "account_holder"):
            merged[key] = merged[key] or part.get(key)
        period = part.get("period") or {}
        if period.get("from") and (not merged["period"]["from"] or period["from"] < merged["period"]["from"]):
            merged["period"]["from"] = period["from"]
        if period.get("to") and (not merged["period"]["to"] or period["to"] > merged["period"]["to"]):
            merged["period"]["to"] = period["to"]
        merged["transactions"].extend(ready)
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 4:
                continue
            row = list(row) + [None] * (6 - len(row))
            paid_in, paid_out = _num(row[2]), _num(row[3])
            if paid_in <= 0 and paid_out <= 0:
                continue
            merged["transactions"].append({
                "receipt": row[5], "datetime": row[0], "details": row[1] or "", "status": "Completed",
                "paid_in": paid_in, "paid_out": paid_out, "balance": _num(row[4]),
            })
    return merged


class ClaudeService:

    def __init__(self):
        try:
            import anthropic as _anthropic
        except ImportError as e:
            raise ImportError(
                "anthropic package is required. Install it: pip install anthropic"
            ) from e

        api_key = settings.ANTHROPIC_API_KEY
        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. "
                "Add it to your .env file and restart the server."
            )
        self.client = _anthropic.Anthropic(api_key=api_key)
        self.model  = getattr(settings, "CLAUDE_INSIGHTS_MODEL", "claude-sonnet-4-6")

    # ── Universal statement parser ────────────────────────────────────────────
    #
    # Statements are read a few pages at a time and the rows merged. One call
    # for a whole statement had to return every row in one reply, and a bank
    # statement with a month of activity ran past the output cap, came back
    # cut off and failed to parse ("Could not parse statement structure.",
    # I&M statement, 2026-12-03). If a chunk still hits the cap it is split in
    # half and retried, so any length of statement works.

    def parse_statement(self, file_bytes: bytes, media_type: str) -> dict:
        """
        Universal parser — any bank or mobile money provider, any country.
        PDFs (decrypted) are read PAGES_PER_CHUNK pages at a time; images in one call.
        For text-based PDFs prefer parse_statement_from_text (cheaper).
        """
        if media_type == "application/pdf":
            import io
            import pypdf
            reader = pypdf.PdfReader(io.BytesIO(file_bytes))
            total = len(reader.pages)
            parts = [self._parse_pdf_pages(reader, i, min(i + PAGES_PER_CHUNK, total), total)
                     for i in range(0, total, PAGES_PER_CHUNK)]
            return _merge_parts(parts)

        if media_type == "image/jpg":
            media_type = "image/jpeg"
        b64 = base64.standard_b64encode(file_bytes).decode("utf-8")
        block = {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": b64}}
        data, stop = self._extract([block], _chunk_note(1, 1, 1))
        if stop == "max_tokens":
            raise ValueError("This statement image has too many rows to read in one go. Upload it as a PDF.")
        return _merge_parts([data])

    def parse_statement_from_text(self, raw_text: str) -> dict:
        """
        Cheaper path for text-based PDFs — the text pdfplumber extracted, read in
        chunks of whole lines (nothing is cut off, however long the statement).
        """
        lines = raw_text.splitlines()
        chunks, current, size = [], [], 0
        for line in lines:
            if current and size + len(line) > TEXT_CHUNK_CHARS:
                chunks.append(current)
                current, size = [], 0
            current.append(line)
            size += len(line) + 1
        if current:
            chunks.append(current)
        parts = []
        for i, chunk in enumerate(chunks):
            parts.extend(self._parse_text_lines(chunk, i + 1, len(chunks)))
        return _merge_parts(parts)

    # ── helpers ───────────────────────────────────────────────────────────────

    def _parse_pdf_pages(self, reader, start, end, total):
        """Rows on pages [start, end). Splits the range in half if the reply is cut off."""
        import io
        import pypdf
        writer = pypdf.PdfWriter()
        for i in range(start, end):
            writer.add_page(reader.pages[i])
        buf = io.BytesIO()
        writer.write(buf)
        b64 = base64.standard_b64encode(buf.getvalue()).decode("utf-8")
        block = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
        data, stop = self._extract([block], _chunk_note(start + 1, end, total))
        if stop != "max_tokens":
            return data
        if end - start == 1:
            raise ValueError(f"Page {start + 1} has too many rows to read. Try a shorter statement period.")
        mid = (start + end) // 2
        logger.info("[Parser] Pages %s-%s too long for one reply — splitting", start + 1, end)
        return _merge_parts([self._parse_pdf_pages(reader, start, mid, total),
                             self._parse_pdf_pages(reader, mid, end, total)])

    def _parse_text_lines(self, lines, n, of):
        text = "\n".join(lines)
        data, stop = self._extract([{"type": "text", "text": f"STATEMENT TEXT:\n{text}"}],
                                   f"This is part {n} of {of} of the statement text.")
        if stop != "max_tokens":
            return [data]
        if len(lines) < 2:
            raise ValueError("A statement line is too long to read.")
        mid = len(lines) // 2
        return self._parse_text_lines(lines[:mid], n, of) + self._parse_text_lines(lines[mid:], n, of)

    def _extract(self, content_blocks, note):
        """One extraction call. Returns (parsed dict, stop_reason)."""
        with self.client.messages.stream(
            model=self.model,
            max_tokens=CHUNK_MAX_TOKENS,
            system=[{"type": "text", "text": _PARSER_SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": [
                *content_blocks,
                {"type": "text", "text": f"{_PARSER_PROMPT}\n\n{note}"},
            ]}],
        ) as stream:
            message = stream.get_final_message()

        text = "".join(b.text for b in message.content if b.type == "text")
        if message.stop_reason == "max_tokens":
            return None, "max_tokens"
        if message.stop_reason == "refusal":
            raise ValueError("The statement could not be read.")
        raw = _strip_code_fence(text)
        try:
            return json.loads(raw), message.stop_reason
        except json.JSONDecodeError:
            logger.error("Claude returned non-JSON for statement parsing: %s", raw[:400])
            raise ValueError("Could not parse statement structure.")

    # ── Financial analysis ────────────────────────────────────────────────────

    def generate_financial_summary(
        self,
        transactions: list,
        score_data: dict,
        currency: str = "KES",
        country: str = "KE",
    ) -> dict:
        """
        Use Claude to write the narrative summary + identify risk factors.

        The deterministic credit score comes from CreditScoreService — we do NOT
        let Claude decide the score, only the human-readable explanation.

        currency: ISO currency code detected from the statement (KES, UGX, NGN, etc.)
        country:  the workspace's country (Settings → Localization), e.g. "KE", "UG"
        """
        prompt = self._build_financial_prompt(transactions, score_data, currency, country)

        response = self.client.messages.create(
            model=self.model,
            max_tokens=1024,
            system=[{
                "type":          "text",
                "text":          _FINANCIAL_SYSTEM,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=[{"role": "user", "content": prompt}],
        )

        raw = _strip_code_fence(response.content[0].text)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.error("Claude returned non-JSON for financial analysis: %s", raw[:400])
            raise ValueError("AI returned an unexpected response format.")

    # ── Identity analysis ─────────────────────────────────────────────────────

    def analyze_identity_document(self, file_bytes: bytes, media_type: str) -> dict:
        """Send an ID document image/PDF to Claude Vision and return analysis."""
        b64 = base64.standard_b64encode(file_bytes).decode("utf-8")

        if media_type == "application/pdf":
            doc_block = {
                "type":   "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": b64},
            }
        else:
            if media_type == "image/jpg":
                media_type = "image/jpeg"
            doc_block = {
                "type":   "image",
                "source": {"type": "base64", "media_type": media_type, "data": b64},
            }

        response = self.client.messages.create(
            model=self.model,
            max_tokens=1500,
            system=[{
                "type":          "text",
                "text":          _IDENTITY_SYSTEM,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=[{
                "role":    "user",
                "content": [
                    doc_block,
                    {"type": "text", "text": _IDENTITY_PROMPT},
                ],
            }],
        )

        raw = _strip_code_fence(response.content[0].text)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.error("Claude returned non-JSON for identity analysis: %s", raw[:400])
            raise ValueError("AI returned an unexpected response format.")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _build_financial_prompt(
        self,
        transactions: list,
        score_data: dict,
        currency: str = "KES",
        country: str = "KE",
    ) -> str:
        total_in  = score_data.get("total_in",  0)
        total_out = score_data.get("total_out", 0)
        balance   = score_data.get("final_balance", 0)
        score     = score_data.get("clamped_score", 0)
        decision  = score_data.get("decision", "Review")
        loan_amt  = score_data.get("loan_amount", "0")
        tx_count  = score_data.get("tx_count", 0)
        m         = score_data.get("metrics", {})

        monthly_income = m.get("monthly_income", 0)
        spend_ratio    = m.get("spend_ratio") or 0
        week_share     = m.get("income_week_share", 0)
        avg_balance    = m.get("avg_daily_balance", 0)
        fuliza_drawn   = m.get("fuliza_drawn", 0)
        fuliza_repaid  = m.get("fuliza_repaid", 0)
        # Capped at 100%: repayments include fees, and some statement layouts
        # hide draw lines, so the raw ratio can read as e.g. "713% repaid".
        fuliza_cover   = min(1.0, fuliza_repaid / fuliza_drawn) if fuliza_drawn else 0
        fuliza_days    = m.get("fuliza_days_per_month", 0)
        empty_days     = m.get("empty_day_share", 0)
        limit_basis    = score_data.get("limit_basis", "")
        gambling_share = m.get("gambling_share", 0)
        lenders_repaid = m.get("lenders_repaid", [])
        lenders_unpaid = m.get("lenders_unpaid", [])
        bill_months    = m.get("bill_months", 0)
        savings_out    = m.get("savings_out", 0)
        is_bank        = m.get("source") == "bank"
        transfers_in   = m.get("transfers_in", 0)
        account_word   = "account" if is_bank else "wallet"
        # M-Pesa, Fuliza and M-Shwari are Kenyan (Safaricom). Name them only for
        # a Kenyan statement in a Kenyan workspace; everywhere else say what
        # they are: mobile money, an overdraft, savings.
        kenyan         = country == "KE" and currency == "KES"
        mobile_money   = "M-Pesa" if kenyan else "mobile money"
        overdraft_word = "Fuliza" if kenyan and not is_bank else "overdraft"
        savings_where  = "M-Shwari / Sacco / chama" if kenyan else "savings accounts / Sacco / savings groups"

        dates  = sorted(t.get("datetime", "") for t in transactions if t.get("datetime"))
        period = f"{dates[0][:10]} to {dates[-1][:10]}" if len(dates) >= 2 else "Unknown period"

        deposits    = sum(1 for t in transactions if t.get("paid_in", 0) > 0)
        withdrawals = sum(1 for t in transactions if t.get("paid_out", 0) > 0)

        # Built deterministically from the same metrics the score uses, so the
        # report always agrees with the number. "negative" is kept for real red
        # flags only; everything else is a strength or something to monitor.
        risk_factors = []

        def add(kind, text):
            risk_factors.append({"type": kind, "text": text})

        if monthly_income > 0:
            excluded = ("loans and transfers from mobile money excluded" if is_bank
                        else f"loans, {overdraft_word} and own-account transfers excluded")
            add("positive", f"Average real income of {currency} {monthly_income:,.0f} per month ({excluded})")
        if is_bank and transfers_in > 0 and total_in > 0:
            add("warning", f"{transfers_in / total_in:.0%} of money in ({currency} {transfers_in:,.0f}) came from "
                           f"{'M-Pesa / ' if kenyan else ''}mobile money top-ups — not counted as income. Ask for the mobile money "
                           "statement to see where it was earned")
        if monthly_income <= 0 and is_bank and transfers_in > 0:
            pass   # covered by the mobile-money line above
        elif monthly_income <= 0:
            add("warning", "No income shows on this statement — ask for proof of income")
        elif week_share >= 0.65:
            add("positive", f"Money comes in regularly — income received in {week_share:.0%} of weeks")
        elif week_share >= 0.45:
            add("warning", f"Income received in {week_share:.0%} of weeks — weekly instalments "
                           "aligned to income days will suit this borrower")
        else:
            add("warning", f"Irregular income (received in {week_share:.0%} of weeks) — "
                           "consider a shorter first loan")

        if spend_ratio and spend_ratio <= 1.1:
            add("positive", f"Spending is in line with income — normal for an active {'bank account' if is_bank else mobile_money + ' wallet'}")
        elif spend_ratio:
            add("warning", f"Spending is {spend_ratio:.0%} of income over the period — "
                           "worth asking about other income sources")

        if fuliza_drawn <= 0 and fuliza_days <= 0:
            add("positive", "No overdraft needed during the period" if is_bank or not kenyan
                            else "No Fuliza or overdraft needed during the period")
        elif fuliza_drawn > 0 and fuliza_cover < 0.5:
            add("negative", f"Only {fuliza_cover:.0%} of {currency} {fuliza_drawn:,.0f} {overdraft_word} repaid")
        elif fuliza_days > 10:
            add("warning", f"{overdraft_word.capitalize() if overdraft_word == 'overdraft' else overdraft_word} repaid, but needed on about {fuliza_days:.0f} days a month — "
                           "relies on it between income days; keep the first loan modest")
        else:
            add("positive", f"Uses {'an ' if overdraft_word == 'overdraft' else ''}{overdraft_word} on about {fuliza_days:.0f} days a month and repays it — "
                            "a proven repayment record")

        if lenders_repaid and not lenders_unpaid:
            add("positive", f"Repaid digital loans: {', '.join(lenders_repaid)}")
        if lenders_unpaid:
            add("negative", f"Digital loans not yet repaid: {', '.join(lenders_unpaid)}")
        lenders_pending = sorted(set(m.get("lenders_all", [])) - set(lenders_repaid) - set(lenders_unpaid))
        if lenders_pending:
            add("warning", f"Recent digital loans still running: {', '.join(lenders_pending)} — "
                           "check the outstanding balance before lending")

        if empty_days > 0.5:
            add("warning", f"{account_word.capitalize()} ends {empty_days:.0%} of days nearly empty — "
                           "instalments timed to income days will suit this borrower")
        elif avg_balance >= 1000:
            add("positive", f"Keeps an average daily balance of {currency} {avg_balance:,.0f}")
        else:
            add("warning", f"Low average balance ({currency} {avg_balance:,.0f}) — "
                           "a small savings top-up or guarantor would strengthen the loan")

        if bill_months:
            add("positive", f"Pays household bills (rent, power, water, fees) in {bill_months} month(s)")
        if savings_out > 0:
            add("positive", f"Saves through {savings_where} ({currency} {savings_out:,.0f})")

        if gambling_share >= 0.05:
            add("negative", f"Betting is {gambling_share:.0%} of spending")
        elif gambling_share > 0:
            add("warning", f"Occasional betting ({gambling_share:.1%} of spending)")
        else:
            add("positive", "No betting activity detected")

        statement_kind = (f"BANK ACCOUNT statement — money moved in from the customer's own {mobile_money} "
                          "is not income; mobile money overdrafts do not apply (bank overdraft only)"
                          if is_bank else "MOBILE MONEY (wallet) statement")
        country_note = ("" if kenyan else
                        f"\nWORKSPACE COUNTRY: {country}. Do not mention M-Pesa, Fuliza, M-Shwari or any "
                        "other Kenyan product; say mobile money, overdraft and savings instead.\n")
        return f"""Generate a credit assessment for this {statement_kind}.
{country_note}
STATEMENT DETAILS
- Currency: {currency}
- Moved in from mobile money (not income): {currency} {transfers_in:,.0f}
- Transaction count: {tx_count}  |  Period: {period}
- Average real monthly income: {currency} {monthly_income:,.0f}
- Weeks with income: {week_share:.0%}
- Spending vs real income: {spend_ratio:.0%}
- Average daily balance: {currency} {avg_balance:,.0f}  |  Closing balance: {currency} {balance:,.0f}
- {overdraft_word.capitalize() if overdraft_word == "overdraft" else overdraft_word} drawn: {currency} {fuliza_drawn:,.0f}  |  share repaid: {fuliza_cover:.0%}  |  used on ~{fuliza_days:.0f} days a month
- Days ending with a near-empty {account_word}: {empty_days:.0%}
- Digital lenders repaid: {", ".join(lenders_repaid) or "none"}  |  unpaid: {", ".join(lenders_unpaid) or "none"}  |  still running: {", ".join(sorted(set(m.get("lenders_all", [])) - set(lenders_repaid) - set(lenders_unpaid))) or "none"}
- Betting share of spending: {gambling_share:.1%}
- Months with bill payments: {bill_months}  |  Saved: {currency} {savings_out:,.0f}

DETERMINISTIC CREDIT SCORE (do NOT change this): {score}/100
LOAN RECOMMENDATION: {decision}  |  SUGGESTED LIMIT: {loan_amt}
LIMIT BASED ON: {limit_basis}

STRENGTHS AND WATCH-OUTS (already decided — reproduce exactly):
{json.dumps(risk_factors)}

Return ONLY valid JSON with EXACTLY this structure:
{{
  "creditScore": {score},
  "summary": "<90-110 WORDS (hard maximum 115 — the report must fit on one page), 4 sentences, written for a loan officer: (1) the borrower's main strengths, naming 3-4 specific numbers (income, weeks with income, {overdraft_word} use, savings, repaid loans); (2) the main thing to watch, with the numbers, and why it is common or manageable for this kind of borrower; (3) how to manage it in practice (e.g. weekly instalments timed to income days, guarantor, savings top-up); (4) the suggested limit in plain words and what it rests on (e.g. 'set at 1.5x the largest {overdraft_word} balance already repaid') so the lender understands why that amount.>",
  "totals": {{
    "totalIncome":       {total_in:.0f},
    "totalExpenses":     {total_out:.0f},
    "netFlow":           {total_in - total_out:.0f},
    "transactionCount":  {tx_count}
  }},
  "breakdown": {{
    "deposits":    {deposits},
    "withdrawals": {withdrawals},
    "transfers":   0
  }},
  "riskFactors": {json.dumps(risk_factors)},
  "period": "{period}"
}}"""
