"""
Metropol CRB — MA Kenya REST API (developer guide v3.8, July 2022).

Every request is a JSON POST with four headers:
  Content-Type                   application/json
  X-METROPOL-REST-API-KEY        the lender's public key
  X-METROPOL-REST-API-TIMESTAMP  UTC now, YYYYMMDDHHMMSS + 6 sub-second digits (20 chars);
                                 Metropol rejects a clock more than 45 s off (E025)
  X-METROPOL-REST-API-HASH       hex sha256 of private key + JSON body + public key + timestamp

The body is compact JSON (no spaces) and is sent byte-for-byte as hashed.

Every answer carries has_error / api_code / api_code_description. On error
has_error is true and api_code is an E-code (E017 = identity not found, E018 =
not one of the sandbox's test IDs, E027 = hash mismatch, ...).

We ask for report type 8 (Credit Info) at /report/credit_info: the guide's
replacement for the Full JSON report. It gives the Metro score, a delinquency
code, every account and per-sector NPA counts.

NOT IN THE GUIDE: the port and API version for test and live ("contact
Metropol"). The defaults below are from Metropol's older public guide; set
METROPOL_SANDBOX_URL / METROPOL_LIVE_URL in the env file to override them
without a code change.
"""
import hashlib
import json
import logging
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

import requests
from django.conf import settings

from crb.providers.base import (
    CRBProvider, CreditReport, ENVIRONMENT_FIELD, Field, ProviderError, Subject, to_decimal, to_int,
)

logger = logging.getLogger("crb.metropol")

DEFAULT_BASE_URLS = {
    "sandbox": "https://api.metropol.co.ke:22225/v2_1",
    "live": "https://api.metropol.co.ke:5555/v2_1",
}

# report_type → endpoint (guide §4.3)
REPORT_PATHS = {
    1: "/identity/verify",
    2: "/delinquency/status",
    3: "/score/consumer",
    4: "/report/pdf",
    5: "/report/json",
    6: "/identity/scrub",
    8: "/report/credit_info",
    10: "/report/credit_info_enhanced",
    11: "/report/creditinfo/mobile",
    12: "/report/credit_info",
    13: "/report/credit_info",
    14: "/report/json",
    16: "/report/credit_info",
    22: "/report/credit_info",
}
HEALTH_PATH = "/health"
REPORT_TYPE = 8                  # Credit Info
REPORT_REASON_NEW_CREDIT = 1     # §5.2: 1 new credit application, 2 review, 3 verify details, 4 customer request

# §5.3 identity types. 003 is Service ID, which we don't offer.
IDENTITY_CODES = {"national_id": "001", "passport": "002", "alien_id": "004", "company_reg": "005"}

# Dummy IDs the test environment answers for (§4.3 note 1); anything else gets E018.
TEST_IDS = ("550000055", "660000066", "770000077", "880000088", "990000099")

# §5.4 delinquency codes
DELINQ_NOT_FOUND = "001"         # ID not in the bureau
DELINQ_NO_ACCOUNTS = "002"       # ID known, no credit information
DELINQ_CLEAN = "003"             # credit info, no NPA
DELINQ_CURRENT_NPA = "004"       # at least one current NPA → adverse listing
DELINQ_PAST_NPA = "005"          # at least one historical NPA, none current

# §5.7 account status codes; reports 10+ send the letter, 5/8/12/14 the name.
ACCOUNT_STATUS = {
    "A": "Closed", "B": "Dormant", "C": "Performing", "D": "Non-Performing", "E": "Write-Off",
    "F": "Legal", "G": "Collection", "H": "Active", "I": "Terms Extended", "J": "Early Settlement",
    "K": "Fully Settled", "L": "Revoked", "M": "Suspended", "P": "Paid Up",
    "Q": "Disability, Deceased, Insurance Claim", "R": "Deferred", "N": "Not Updated", "-": "Unknown",
}
CLOSED_STATUSES = {"closed", "fully settled", "early settlement", "paid up", "revoked"}
NPA_STATUSES = {"non-performing", "write-off", "legal", "collection"}

# §5.8 response codes, grouped by what staff should do about them.
AUTH_CODES = {"E002", "E003", "E004", "E026", "E027", "E028", "E030"}
CLOCK_CODES = {"E023", "E024", "E025"}
NOT_FOUND_CODES = {"E017"}
FRIENDLY_ERRORS = {
    "E001": "Metropol had an internal error. Try again shortly, or contact Metropol.",
    "E002": "Metropol didn't receive the API key. Check the public key.",
    "E003": "Metropol says these API keys aren't authorised for this service.",
    "E004": "Metropol says the public key has expired or is invalid.",
    "E018": "The Metropol test environment only answers for its test IDs "
            f"({', '.join(TEST_IDS)}). Use one of those, or switch to Live.",
    "E019": "Metropol doesn't allow checks on this ID type on your account yet.",
    "E023": "Metropol rejected the request time. Check the server clock.",
    "E024": "Metropol rejected the request time. Check the server clock.",
    "E025": "The server clock is more than 45 seconds off Metropol's. Sync the server time (NTP) and retry.",
    "E026": "Metropol didn't receive the request signature.",
    "E027": "Metropol couldn't verify the request signature. Check the private key matches the public key.",
    "E028": "Your Metropol API account isn't fully set up yet. Contact Metropol.",
    "E029": "Your Metropol subscription doesn't include this report. Ask Metropol to enable Credit Info (report 8).",
    "E030": "Metropol has invalidated the private key. Contact Metropol for a new one.",
    "E409": "The same check reached Metropol less than a minute ago. Wait a minute and try again.",
}
TIMEOUT = (10, 45)


def _status_name(raw) -> str:
    s = str(raw or "").strip()
    return ACCOUNT_STATUS.get(s, s) if len(s) <= 1 else s


def _is_true(v) -> bool:
    return v in (True, 1, "1") or str(v).lower() == "true"


class MetropolProvider(CRBProvider):
    key = "metropol"
    name = "Metropol CRB"
    short_name = "Metropol"
    description = "Metro score, listings and account history."
    fields = [
        Field("public_key", "API public key", help="From Metropol, for your own subscription"),
        Field("private_key", "API private key", type="secret", help="From Metropol, for your own subscription"),
        ENVIRONMENT_FIELD,
    ]
    setup_steps = [
        "Subscribe with Metropol.",
        "Get your API public and private keys.",
        "Enter them, test on Sandbox.",
        "Switch to Live.",
    ]

    # ── Transport ────────────────────────────────────────────────────────────

    def _base_url(self) -> str:
        override = getattr(settings, "METROPOL_LIVE_URL" if self.environment == "live" else "METROPOL_SANDBOX_URL", "")
        base = override or DEFAULT_BASE_URLS.get(self.environment, DEFAULT_BASE_URLS["sandbox"])
        return base.rstrip("/")

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(dt_timezone.utc).strftime("%Y%m%d%H%M%S%f")

    def _headers(self, body: str) -> dict:
        public, private = self.creds.get("public_key", "").strip(), self.creds.get("private_key", "").strip()
        if not public or not private:
            raise ProviderError("Enter Metropol's public and private API keys first.")
        ts = self._timestamp()
        digest = hashlib.sha256(f"{private}{body}{public}{ts}".encode("utf-8")).hexdigest()
        return {
            "Content-Type": "application/json",
            "X-METROPOL-REST-API-KEY": public,
            "X-METROPOL-REST-API-HASH": digest,
            "X-METROPOL-REST-API-TIMESTAMP": ts,
        }

    def _send(self, method: str, path: str, payload=None) -> dict:
        body = json.dumps(payload, separators=(",", ":")) if payload is not None else ""
        try:
            resp = requests.request(method, self._base_url() + path, data=body or None,
                                    headers=self._headers(body), timeout=TIMEOUT)
        except requests.RequestException as e:
            logger.warning("[Metropol] %s failed: %s", path, e)
            raise ProviderError("Couldn't reach Metropol. Try again in a minute.")
        try:
            data = resp.json()
        except ValueError:
            raise ProviderError(f"Metropol answered with HTTP {resp.status_code} and no readable body.")
        if not isinstance(data, dict):
            raise ProviderError("Metropol sent an answer we couldn't read.")
        return self.check_error(data, resp.status_code)

    @staticmethod
    def check_error(data: dict, http_status: int = 200) -> dict:
        """Raise ProviderError for an error answer; E017 (identity not found) is returned as data."""
        code = str(data.get("api_code") or "").strip().upper()
        failed = _is_true(data.get("has_error")) or http_status >= 400
        if not failed or code in NOT_FOUND_CODES:
            return data
        detail = data.get("api_code_description") or data.get("error_message") or data.get("error") or ""
        msg = FRIENDLY_ERRORS.get(code) or (f"Metropol: {detail}" if detail else f"Metropol refused the request (HTTP {http_status}).")
        if code and code not in msg:
            msg = f"{msg} [{code}]"
        if code in AUTH_CODES:
            err_code = "auth"
        elif code in CLOCK_CODES:
            err_code = "clock"
        else:
            err_code = code
        raise ProviderError(msg, code=err_code)

    # ── Calls ────────────────────────────────────────────────────────────────

    @staticmethod
    def _identity(subject: Subject) -> dict:
        return {
            "identity_number": subject.identity_number,
            "identity_type": IDENTITY_CODES.get(subject.identity_type, "001"),
        }

    def test_connection(self) -> str:
        health = self._send("GET", HEALTH_PATH)
        if self.environment == "live":
            # A signed request with an empty ID, so no real person is looked up.
            # Bad keys/hash come back as an auth code; a good signature should
            # get E012 (empty identity_number). Whether Metropol checks auth
            # before the body, and bills this, is not in the guide.
            probe = {"report_type": 1, "identity_number": "", "identity_type": "001"}
        else:
            probe = {"report_type": 1, "identity_number": TEST_IDS[3], "identity_type": "001"}
        try:
            self._send("POST", REPORT_PATHS[1], probe)
        except ProviderError as e:
            if e.code in ("auth", "clock", "E029"):
                raise
        status = health.get("api_code_description") or "reachable"
        return f"Metropol accepted the API keys ({self.environment}; {str(status).lower()})."

    def build_payload(self, subject: Subject, report_type: int = REPORT_TYPE) -> dict:
        amount = subject.loan_amount if subject.loan_amount is not None else Decimal("0")
        return {
            "report_type": report_type,
            **self._identity(subject),
            "loan_amount": int(Decimal(str(amount))),
            "report_reason": REPORT_REASON_NEW_CREDIT,
        }

    def fetch_report(self, subject: Subject) -> CreditReport:
        data = self._send("POST", REPORT_PATHS[REPORT_TYPE], self.build_payload(subject))
        return self.parse(data)

    # ── Reading the report ───────────────────────────────────────────────────

    @staticmethod
    def parse(data: dict) -> CreditReport:
        """Report types 5/8/10/11/12/14 share this shape; 22's totals are used when present."""
        code = str(data.get("api_code") or "").upper()
        delinq = str(data.get("delinquency_code") or "").strip()
        reference = str(data.get("trx_id") or "")
        accounts = [a for a in (data.get("account_info") or []) if isinstance(a, dict)]

        if code in NOT_FOUND_CODES or delinq in (DELINQ_NOT_FOUND, DELINQ_NO_ACCOUNTS):
            return CreditReport(found=False, reference=reference, raw=data)

        statuses = [_status_name(a.get("account_status") or a.get("account_status_name")).lower() for a in accounts]
        open_idx = [i for i, s in enumerate(statuses) if s not in CLOSED_STATUSES]

        # Per-sector counts are Metropol's own tally; the account list is the fallback.
        sectors = [s for s in (data.get("lender_sector") or {}).values() if isinstance(s, dict)]
        if sectors:
            npa = sum(to_int(s.get("account_npa")) or 0 for s in sectors)
        elif accounts:
            npa = sum(1 for s in statuses if s in NPA_STATUSES)
        else:
            npa = None

        if delinq == DELINQ_CURRENT_NPA or (npa or 0) > 0:
            listing = "negative"
        elif delinq in (DELINQ_CLEAN, DELINQ_PAST_NPA) or npa == 0:
            listing = "positive"
        else:
            listing = ""

        outstanding = to_decimal(data.get("total_outstanding_amount"))
        if outstanding is None and accounts:
            outstanding = sum((to_decimal(accounts[i].get("current_balance")) or Decimal("0")) for i in open_idx)
            outstanding = Decimal(outstanding).quantize(Decimal("0.01"))
        arrears = to_decimal(data.get("total_overdue_amount"))
        if arrears is None and accounts:
            arrears = sum((to_decimal(a.get("overdue_balance")) or Decimal("0")) for a in accounts)
            arrears = Decimal(arrears).quantize(Decimal("0.01"))

        score = to_int(data.get("credit_score"))
        if score is None and data.get("monthly_score"):            # report 22: latest month
            months = sorted((m for m in data["monthly_score"] if isinstance(m, dict)), key=lambda m: str(m.get("month")))
            score = to_int(months[-1].get("credit_score")) if months else None

        ppi = data.get("ppi_analysis") if isinstance(data.get("ppi_analysis"), dict) else {}
        return CreditReport(
            found=True,
            score=score,
            grade=str(ppi.get("ppi_rank") or ""),
            listing=listing,
            open_accounts=len(open_idx) if accounts else None,
            non_performing_accounts=npa,
            total_outstanding=outstanding,
            total_arrears=arrears,
            reference=reference,
            raw=data,
        ).finalise()
