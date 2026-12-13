"""
A local stand-in for Metropol's API, for building and testing without keys.

Metropol only issues API keys (and its developer guide) to subscribed
lenders. Until a lender asks for Metropol, this simulator lets the whole
path run end to end: our provider signs a request, this side checks it the
way Metropol's guide describes, and answers in Metropol's shape.

What it enforces, per the guide:
  - the four headers; sha256(private + body + public + timestamp) must match (E027)
  - UTC timestamp, 20 digits, within 45 s (E024/E025)
  - report_type, identity_number, identity_type, loan_amount, report_reason (E007–E033)
  - only the test IDs are answered (E018)
  - the same request again within 60 s is refused (E409)
  - errors come back with HTTP 200 and has_error=true, as Metropol live does
    (observed 2026-11-13; the guide says 4xx)

Which test ID gives which result is OUR choice, not Metropol's. The real
test environment's answers per ID are unknown until a lender has keys:
  880000088  clean report, positive listing
  770000077  current non-performing (written-off) account → negative listing
  660000066  past NPA only, none current → positive, delinquency 005
  550000055  ID known, no credit accounts (delinquency 002) → no record
  990000099  identity not found (E017)

All names, numbers and account data below are made up.
"""
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone

SIM_PUBLIC_KEY = "SIM-METROPOL-PUBLIC"
SIM_PRIVATE_KEY = "SIM-METROPOL-PRIVATE"
CLOCK_WINDOW = timedelta(seconds=45)
DUPLICATE_WINDOW = timedelta(seconds=60)

PATH_REPORTS = {
    "/identity/verify": {1},
    "/report/credit_info": {8, 12, 13, 16, 22},
}
NEEDS_LOAN = {2, 4, 5, 8, 10, 11, 12, 13, 14, 16, 22}
IDENTITY_TYPES = {"001", "002", "003", "004", "005"}
REPORT_REASONS = {1, 2, 3, 4}


def _account(number, status, balance, overdue, opened, delinq="003", days=0, product=14):
    return {
        "account_number": number, "account_status": status, "current_balance": f"{balance:.5f}",
        "date_opened": opened, "days_in_arrears": days, "delinquency_code": delinq,
        "highest_days_in_arrears": days, "is_your_account": False, "original_amount": f"{balance * 1.2:.5f}",
        "overdue_balance": f"{overdue:.5f}", "product_type_id": product,
    }


def _sectors(bank_npa=0, bank_ok=0, other_npa=0, other_ok=0, history=0):
    return {
        "sector_bank": {"account_npa": bank_npa, "account_performing": bank_ok, "account_performing_npa_history": history},
        "sector_other": {"account_npa": other_npa, "account_performing": other_ok, "account_performing_npa_history": 0},
    }


def _counts(n3=0, n6=0, n12=0):
    return {"last_3_months": n3, "last_6_months": n6, "last_12_months": n12}


PEOPLE = {
    "880000088": {
        "name": ("Amani", "Wanjiru"),
        "credit": {
            "credit_score": 642, "delinquency_code": "003", "has_fraud": False, "is_guarantor": False,
            "account_info": [
                _account("SIM-CLEAN-001", "Active", 48250.0, 0.0, "2024-03-11"),
                _account("SIM-CLEAN-002", "Active", 3200.0, 0.0, "2025-08-02", product=18),
                _account("SIM-CLEAN-003", "Fully Settled", 0.0, 0.0, "2022-01-20", product=7),
            ],
            "lender_sector": _sectors(bank_ok=1, other_ok=1),
            "no_of_enquiries": _counts(1, 2, 3),
        },
    },
    "770000077": {
        "name": ("Otieno", "Kamau"),
        "credit": {
            "credit_score": 288.4, "delinquency_code": "004", "has_fraud": False, "is_guarantor": True,
            "account_info": [
                _account("SIM-NEG-001", "Write-Off", 18640.0, 18640.0, "2021-06-30", delinq="004", days=410, product=3),
                _account("SIM-NEG-002", "Non-Performing", 7350.5, 4100.0, "2024-11-15", delinq="004", days=120, product=18),
                _account("SIM-NEG-003", "Closed", 0.0, 0.0, "2019-02-01"),
            ],
            "lender_sector": _sectors(bank_npa=1, other_npa=1),
            "no_of_enquiries": _counts(6, 11, 19),
        },
    },
    "660000066": {
        "name": ("Fatuma", "Achieng"),
        "credit": {
            "credit_score": 515, "delinquency_code": "005", "has_fraud": False, "is_guarantor": False,
            "account_info": [
                _account("SIM-HIST-001", "Active", 22000.0, 0.0, "2025-01-09"),
                _account("SIM-HIST-002", "Paid Up", 0.0, 0.0, "2020-05-14", delinq="005", product=18),
            ],
            "lender_sector": _sectors(bank_ok=1, history=1),
            "no_of_enquiries": _counts(0, 1, 2),
        },
    },
    "550000055": {
        "name": ("Brian", "Mutua"),
        "credit": {"credit_score": None, "delinquency_code": "002", "account_info": [], "lender_sector": {}},
    },
    "990000099": None,   # identity not found
}

_recent = {}   # (public key, body) → when it was last seen, for E409


def _error(code, description):
    return 200, {"has_error": True, "api_code": code, "api_code_description": description}


def _ok(payload, **extra):
    out = {"has_error": False, "api_code": None, "api_code_description": None,
           "trx_id": str(uuid.uuid4()), **extra}
    out.update(payload)
    return 200, out


def reset():
    _recent.clear()


def respond(method, path, headers, body, *, public_key=SIM_PUBLIC_KEY, private_key=SIM_PRIVATE_KEY, now=None):
    """(HTTP status, JSON dict) for one request, as Metropol would answer it."""
    now = now or datetime.now(timezone.utc)
    h = {k.lower(): v for k, v in (headers or {}).items()}
    body = body.decode("utf-8") if isinstance(body, bytes) else (body or "")
    parts = path.split("?", 1)[0].strip("/").split("/")
    if parts and parts[0][:1] == "v" and parts[0][1:2].isdigit():                      # drop /v2_1
        parts = parts[1:]
    path = "/" + "/".join(parts)

    if method == "GET" and path == "/health":
        return 200, {"api_code": "E200", "api_code_description": "API SERVICES AVAILABLE", "has_error": False}

    key = h.get("x-metropol-rest-api-key", "")
    if not key:
        return _error("E002", "Empty API Key")
    if key != public_key:
        return _error("E003", "Not authorized")
    ts = h.get("x-metropol-rest-api-timestamp", "")
    if not ts:
        return _error("E023", "Empty Time Stamp")
    try:
        sent_at = datetime.strptime(ts[:20], "%Y%m%d%H%M%S%f").replace(tzinfo=timezone.utc)
        if len(ts) < 20:
            raise ValueError
    except ValueError:
        return _error("E024", "Invalid Time Stamp")
    if abs(now - sent_at) > CLOCK_WINDOW:
        return _error("E025", "Time Mismatch")
    given = h.get("x-metropol-rest-api-hash", "")
    if not given:
        return _error("E026", "Empty Hash")
    if given != hashlib.sha256(f"{private_key}{body}{public_key}{ts}".encode("utf-8")).hexdigest():
        return _error("E027", "Hash Mismatch")
    if "application/json" not in h.get("content-type", ""):
        return _error("E005", "Invalid Content Type")
    try:
        req = json.loads(body)
        assert isinstance(req, dict)
    except (ValueError, AssertionError):
        return _error("E006", "Invalid JSON object")

    for field, missing, empty in (("report_type", "E007", "E010"), ("identity_number", "E008", "E012"),
                                  ("identity_type", "E009", "E013")):
        if field not in req:
            return _error(missing, f"Missing parameter: {field}")
        if req[field] in ("", None):
            return _error(empty, f"Empty {field}")
    report_type = req["report_type"]
    if not isinstance(report_type, int) or report_type not in PATH_REPORTS.get(path, set()):
        return _error("E011", "Invalid report type")
    if req["identity_type"] not in IDENTITY_TYPES:
        return _error("E014", "Invalid identity_type")
    if report_type in NEEDS_LOAN:
        if "loan_amount" not in req:
            return _error("E020", "Missing parameter: loan_amount")
        if not isinstance(req["loan_amount"], int) or req["loan_amount"] < 0:
            return _error("E022", "Invalid loan_amount")
        if "report_reason" not in req:
            return _error("E031", "Missing Parameter: report_reason")
        if req["report_reason"] not in REPORT_REASONS:
            return _error("E033", "Unknown report_reason code")

    number = str(req["identity_number"])
    if number not in PEOPLE:
        return _error("E018", "ID Number passed not among test set")

    seen = _recent.get((key, body))
    if seen and now - seen < DUPLICATE_WINDOW:
        return _error("E409", "Duplicate Request")
    _recent[(key, body)] = now

    person = PEOPLE[number]
    if person is None:
        return _error("E017", "Identity not found")
    ident = {"identity_number": number, "identity_type": req["identity_type"]}
    first, last = person["name"]
    if report_type == 1:
        return _ok({"first_name": first, "surname": last.upper(), "last_name": last, "id_number": number,
                    "success": True, "citizenship": "Kenyan"}, **ident)
    credit = dict(person["credit"])
    credit.setdefault("no_of_enquiries", _counts())
    credit.setdefault("no_of_bounced_cheques", _counts())
    credit.setdefault("no_of_credit_applications", _counts())
    credit["verified_name"] = {"first_name": first, "other_name": None, "surname": last}
    return _ok(credit, **ident)
