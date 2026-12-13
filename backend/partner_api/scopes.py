"""
What an API key may do (ApiKey.scopes) and which events a webhook may
subscribe to (WebhookEndpoint.events). The admin screen and the
validation in the management serializers both read these lists.
"""

SCOPES = [
    ("members:read", "Look up clients"),
    ("members:write", "Register and update clients"),
    ("loans:read", "View loans, schedules and loan products"),
    ("loans:write", "Submit loan applications"),
    ("repayments:read", "View repayments"),
    ("repayments:write", "Post repayments"),
    ("sms:send", "Send SMS (e.g. sign-in codes) through your SMS setup"),
]
SCOPE_KEYS = [key for key, _ in SCOPES]

EVENTS = [
    ("member.created", "A client was registered"),
    ("member.activated", "A client was activated"),
    ("loan.created", "A loan application was submitted"),
    ("loan.approved", "A loan was approved"),
    ("loan.rejected", "A loan was rejected"),
    ("loan.disbursed", "A loan was disbursed"),
    ("loan.disbursement_failed", "A disbursement failed"),
    ("loan.overdue", "A loan went overdue"),
    ("loan.closed", "A loan was fully repaid"),
    ("loan.written_off", "A loan was written off"),
    ("repayment.received", "A repayment was received (any channel)"),
    ("collateral.added", "A collateral item was added to a loan"),
    ("collateral.repossessed", "A collateral item was repossessed"),
    ("collateral.sold", "A collateral item was sold"),
    ("collateral.released", "A collateral item was released to the client"),
]
EVENT_KEYS = [key for key, _ in EVENTS]
