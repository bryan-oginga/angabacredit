"""
Catch mistyped email addresses at signup, before the workspace's login
details go to an inbox nobody reads (Thusano Cash Loan, 2026-12-05: signed
up with one spelling, tried to log in seven times with another, never got
in).

suggest_email() fixes common slips in the big providers' domains
("gmial.com", "gmail.co"); slips in the name part are caught by the signup
form's "Confirm email" field instead.
"""

DOMAIN_TYPOS = {
    # Gmail
    "gmial.com": "gmail.com", "gmal.com": "gmail.com", "gmai.com": "gmail.com", "gamil.com": "gmail.com",
    "gnail.com": "gmail.com", "gmaill.com": "gmail.com", "gmail.co": "gmail.com", "gmail.con": "gmail.com",
    "gmail.cm": "gmail.com", "gmail.om": "gmail.com", "gmail.cim": "gmail.com", "gmail.comm": "gmail.com",
    "gmail.com.com": "gmail.com", "gmail.ocm": "gmail.com", "gmali.com": "gmail.com", "gmeil.com": "gmail.com",
    "gimail.com": "gmail.com", "gmail.coom": "gmail.com", "gmail.co.ke": "gmail.com", "g.mail.com": "gmail.com",
    "googlemail.co": "googlemail.com",
    # Yahoo
    "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com", "yahoo.co": "yahoo.com", "yahoo.con": "yahoo.com",
    "yhoo.com": "yahoo.com", "yaoo.com": "yahoo.com", "yahho.com": "yahoo.com",
    # Outlook / Hotmail / iCloud
    "hotmial.com": "hotmail.com", "hotmai.com": "hotmail.com", "hotmail.co": "hotmail.com",
    "hotmail.con": "hotmail.com", "homail.com": "hotmail.com", "hotmal.com": "hotmail.com",
    "outlok.com": "outlook.com", "outllook.com": "outlook.com", "outlook.co": "outlook.com",
    "outlook.con": "outlook.com", "icloud.co": "icloud.com", "iclod.com": "icloud.com", "icoud.com": "icloud.com",
}


def suggest_email(email: str):
    """The corrected address if the domain is a known slip, else None."""
    email = (email or "").strip()
    if "@" not in email:
        return None
    local, domain = email.rsplit("@", 1)
    fixed = DOMAIN_TYPOS.get(domain.lower().rstrip("."))
    return f"{local}@{fixed}" if fixed else None
