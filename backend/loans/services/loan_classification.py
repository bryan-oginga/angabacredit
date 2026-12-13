"""
Loan risk classification by days in arrears, and the minimum provision per class.

Defaults come from CBK Prudential Guideline CBK/PG/04 (Risk Classification of
Assets and Provisioning, effective 1 Jan 2013), section 3.3 and Part IV(b),
the basis of return CBK/PR4-1:

    Normal       up to date (under 30 days)     1%
    Watch        30 to 90 days past due         3%
    Substandard  over 90 to 180 days           20%   } non-performing
    Doubtful     over 180 to 360 days         100%   }
    Loss         over 360 days                100%   }

Each organisation can change the bands, names and rates in Settings → Governance
(GovernanceSettings.loan_classification) to match the return it files.
"""
from decimal import Decimal, InvalidOperation

CBK_DEFAULT = [
    {"label": "Normal", "from_days": 0, "provision_pct": "1", "non_performing": False},
    {"label": "Watch", "from_days": 30, "provision_pct": "3", "non_performing": False},
    {"label": "Substandard", "from_days": 91, "provision_pct": "20", "non_performing": True},
    {"label": "Doubtful", "from_days": 181, "provision_pct": "100", "non_performing": True},
    {"label": "Loss", "from_days": 361, "provision_pct": "100", "non_performing": True},
]

MAX_BANDS = 10


class Band:
    __slots__ = ("label", "from_days", "to_days", "rate", "non_performing")

    def __init__(self, label, from_days, to_days, rate, non_performing):
        self.label, self.from_days, self.to_days = label, from_days, to_days
        self.rate, self.non_performing = rate, non_performing

    @property
    def days_label(self):
        if self.to_days is None:
            return f"Over {self.from_days - 1} days" if self.from_days else "Any"
        return f"{self.from_days}-{self.to_days} days"


def validate_bands(raw):
    """Clean a settings payload → list of dicts, or raise ValueError with a readable message."""
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list) or not 2 <= len(raw) <= MAX_BANDS:
        raise ValueError(f"Give between 2 and {MAX_BANDS} classes.")
    out, seen = [], set()
    for i, b in enumerate(raw, start=1):
        if not isinstance(b, dict):
            raise ValueError(f"Class {i} is not valid.")
        label = str(b.get("label") or "").strip()[:40]
        if not label:
            raise ValueError(f"Class {i} needs a name.")
        if label.lower() in seen:
            raise ValueError(f"'{label}' is listed twice.")
        seen.add(label.lower())
        try:
            from_days = int(b.get("from_days"))
            rate = Decimal(str(b.get("provision_pct"))).quantize(Decimal("0.01"))
        except (TypeError, ValueError, InvalidOperation):
            raise ValueError(f"{label}: days and provision % must be numbers.")
        if from_days < 0 or rate < 0 or rate > 100:
            raise ValueError(f"{label}: days can't be negative and provision must be 0-100%.")
        if i == 1 and from_days != 0:
            raise ValueError("The first class must start at 0 days.")
        if out and from_days <= out[-1]["from_days"]:
            raise ValueError(f"{label}: must start after {out[-1]['label']} ({out[-1]['from_days']} days).")
        out.append({"label": label, "from_days": from_days, "provision_pct": str(rate),
                    "non_performing": bool(b.get("non_performing"))})
    return out


def get_bands():
    """The organisation's bands (CBK defaults when not set), as Band objects."""
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.only("loan_classification").first()
    raw = (gov.loan_classification if gov else None) or CBK_DEFAULT
    try:
        raw = validate_bands(raw) or CBK_DEFAULT
    except ValueError:
        raw = CBK_DEFAULT
    bands = []
    for i, b in enumerate(raw):
        nxt = raw[i + 1]["from_days"] - 1 if i + 1 < len(raw) else None
        bands.append(Band(b["label"], int(b["from_days"]), nxt, Decimal(str(b["provision_pct"])),
                          bool(b["non_performing"])))
    return bands


def cbk_reports_on_plan():
    """CBK reports come with Professional and up (plan feature cbk_reporting)."""
    from settings.models.tenant_features import TenantFeatures
    return TenantFeatures.for_tenant().is_enabled("cbk_reporting")


def cbk_reports_enabled():
    """
    CBK reports are in use: on the plan AND switched on by the organisation
    (Settings → CBK Reports, off unless turned on).
    """
    if not cbk_reports_on_plan():
        return False
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.only("cbk_reports_enabled").first()
    return bool(gov and gov.cbk_reports_enabled)


def classify(days, bands):
    for band in reversed(bands):
        if days >= band.from_days:
            return band
    return bands[0]


def provision(balance, band):
    return (Decimal(balance) * band.rate / 100).quantize(Decimal("0.01"))
