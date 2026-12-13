"""
The interface every credit bureau implements.

A provider says which settings it needs (`fields`, rendered as the setup form
on the CRB Integrations page), proves the credentials work, and turns one
look-up into a CreditReport. Saving the check, consent, reuse of a recent
report, the loan's audit trail and the client's CRB status are shared
(crb.services.checks).

Field and ProviderError are the same classes the bank integrations use, so
the setup form on the frontend renders both the same way.
"""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field as dc_field
from decimal import Decimal, InvalidOperation
from typing import Optional

from banking.providers.base import Field, ProviderError  # noqa: F401  (re-exported)

IDENTITY_TYPES = [
    ("national_id", "National ID"),
    ("passport", "Passport"),
    ("alien_id", "Alien ID"),
    ("company_reg", "Company registration number"),
]

ENVIRONMENT_FIELD = Field(
    "environment", "Environment", type="choice",
    choices=[("sandbox", "Sandbox (testing)"), ("live", "Live")], default="sandbox",
)


@dataclass
class Subject:
    """Who is being checked."""
    identity_number: str
    identity_type: str = "national_id"
    full_name: str = ""
    phone: str = ""
    loan_amount: Optional[Decimal] = None


@dataclass
class CreditReport:
    """What a bureau said, in the same shape for every bureau."""
    found: bool = True
    score: Optional[int] = None
    grade: str = ""
    listing: str = ""                     # positive | negative | ""
    open_accounts: Optional[int] = None
    non_performing_accounts: Optional[int] = None
    total_outstanding: Optional[Decimal] = None
    total_arrears: Optional[Decimal] = None
    reference: str = ""
    raw: dict = dc_field(default_factory=dict)

    def finalise(self):
        """Infer the listing from the accounts when the bureau didn't state it."""
        if not self.listing and self.non_performing_accounts is not None:
            self.listing = "negative" if self.non_performing_accounts > 0 else "positive"
        return self

    def summary(self, bureau: str) -> str:
        if not self.found:
            return f"{bureau} has no credit record for this client."
        parts = []
        if self.score is not None:
            parts.append(f"score {self.score}" + (f" (grade {self.grade})" if self.grade else ""))
        elif self.grade:
            parts.append(f"grade {self.grade}")
        if self.listing == "negative":
            parts.append("adverse listing on file")
        elif self.listing == "positive":
            parts.append("no adverse listing")
        if self.open_accounts is not None:
            parts.append(f"{self.open_accounts} open account(s)")
        if self.non_performing_accounts:
            parts.append(f"{self.non_performing_accounts} non-performing")
        if self.total_arrears:
            parts.append(f"KES {self.total_arrears:,.2f} in arrears")
        return f"{bureau}: " + (", ".join(parts) if parts else "report received") + "."


class CRBProvider:
    key = ""
    name = ""
    short_name = ""
    description = ""
    available = True
    fields: list = []
    setup_steps: list = []
    identity_types = [k for k, _ in IDENTITY_TYPES]

    def __init__(self, connection):
        self.connection = connection
        self.creds = connection.credentials

    @classmethod
    def describe(cls) -> dict:
        return {
            "key": cls.key, "name": cls.name, "short_name": cls.short_name or cls.name,
            "description": cls.description, "available": cls.available,
            "fields": [f.as_dict() for f in cls.fields], "setup_steps": cls.setup_steps,
            "identity_types": [{"value": k, "label": l} for k, l in IDENTITY_TYPES if k in cls.identity_types],
        }

    @property
    def environment(self):
        return self.creds.get("environment") or "sandbox"

    def test_connection(self) -> str:
        raise ProviderError("This bureau can't be tested yet.")

    def fetch_report(self, subject: Subject) -> CreditReport:
        raise NotImplementedError


# ── Helpers for reading bureau answers ───────────────────────────────────────
# Bureaus nest the same facts under different names; these look for the first
# key that matches, anywhere in the answer, so one field rename at a bureau
# doesn't break the report.

def _norm(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def find_value(data, names):
    """First value whose key matches one of `names` (case/underscore-insensitive), depth-first."""
    wanted = {_norm(n) for n in names}
    stack = [data]
    while stack:
        cur = stack.pop(0)
        if isinstance(cur, dict):
            for k, v in cur.items():
                if _norm(k) in wanted and v not in (None, "", [], {}):
                    return v
            stack.extend(v for v in cur.values() if isinstance(v, (dict, list)))
        elif isinstance(cur, list):
            stack.extend(x for x in cur if isinstance(x, (dict, list)))
    return None


def to_int(value) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(Decimal(str(value).replace(",", "").strip()))
    except (InvalidOperation, ValueError):
        return None


def to_decimal(value) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").strip()).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def xml_to_dict(text: str) -> dict:
    """A SOAP/XML answer as nested dicts (namespaces dropped), so find_value works on it too."""
    def strip(tag):
        return tag.split("}", 1)[-1]

    def walk(el):
        children = list(el)
        if not children:
            return (el.text or "").strip()
        out = {}
        for c in children:
            k, v = strip(c.tag), walk(c)
            if k in out:
                out[k] = out[k] if isinstance(out[k], list) else [out[k]]
                out[k].append(v)
            else:
                out[k] = v
        return out

    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ProviderError(f"The bureau sent an answer we couldn't read ({e}).")
    return {strip(root.tag): walk(root)}


def soap_fault(data: dict) -> str:
    fault = find_value(data, ["Fault"])
    if isinstance(fault, dict):
        return str(find_value(fault, ["faultstring", "Reason", "Text"]) or "The bureau refused the request.")
    return ""
