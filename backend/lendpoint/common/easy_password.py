"""
Starting passwords we send people by SMS/email — every user: business
owners (welcome email), staff and clients (members).

6 small letters and digits, minus the ones people misread (i/l/1, o/0), and
always at least one of each — e.g. "hd7k4m". No capitals or symbols, so
nothing needs Shift on a phone keyboard.

Replaces 10-character mixed-case/symbol passwords ("Kx7#mP2!qN") that
clients and staff, many of them older, found hard to read off an SMS and
type (2026-12-04). 31^6 ≈ 890 million combinations; guessing is bounded by
the login lockouts (axes), per-IP throttles and automatic IP bans, and staff
logins also need the emailed/SMS login code.
"""
import secrets
import string

EASY_PASSWORD_ALPHABET = "".join(
    c for c in string.ascii_lowercase + string.digits if c not in "il1o0"
)


def easy_password(length: int = 6) -> str:
    while True:
        password = "".join(secrets.choice(EASY_PASSWORD_ALPHABET) for _ in range(length))
        if any(c.isalpha() for c in password) and any(c.isdigit() for c in password):
            return password
