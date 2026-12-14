"""
Curated metadata for the notification-events self-service settings page
(Organization → Notifications). Presentation only — grouping, labels,
descriptions for the UI — never consulted by the dispatcher or the
template loader. Keeps notifications/template_map.py (load-bearing for
send behavior) untouched.

Only "tenant"-scope events from template_map.py are eligible here — those
are tenant → member messages a business_admin should be able to configure.
"shared"-scope events (trial expiring, account suspended, invoices, etc.)
are about the tenant's own relationship with Lendpoint, not something a
tenant admin configures for themselves, so they're deliberately excluded.

contact_change_otp is also excluded — it's the delivery mechanism for an
active verification flow; letting a tenant disable its only channel would
silently break that feature rather than just changing a preference.

loan_approval and loan_repayment_reminder_2days are ALSO excluded even
though they're valid "tenant"-scope TEMPLATE_MAP entries with real template
files — nothing in the codebase actually calls
NotificationDispatcher().trigger() with either event key (confirmed by
grepping the whole backend), so a toggle or template for them would be
inert. Re-add them here the day something actually dispatches them.
"""

NOTIFICATION_CATEGORIES = [
    "Client Lifecycle",
    "Loan Reminders",
    "Loan Status Changes",
    "Payments",
    "Statements",
]

EVENT_CATALOG = {
    "member_registration": {
        "label": "Client Registration",
        "category": "Client Lifecycle",
        "description": "Sent when a new client is registered.",
    },
    "member_activation": {
        "label": "Client Activation",
        "category": "Client Lifecycle",
        "description": "Sent when a client's account is activated.",
    },
    "pin_changed": {
        "label": "PIN Changed",
        "category": "Client Lifecycle",
        "description": "Security alert sent when a client's PIN is set or changed.",
    },

    "loan_repayment_reminder": {
        "label": "Repayment Reminder",
        "category": "Loan Reminders",
        "description": "Advance reminder that a loan repayment is coming due.",
    },
    "loan_repayment_reminder_today": {
        "label": "Due-Today Reminder",
        "category": "Loan Reminders",
        "description": "Sent on the day a loan repayment is due.",
    },
    "loan_missed_payment": {
        "label": "Missed Payment Reminder",
        "category": "Loan Reminders",
        "description": "Sent to clients who are behind, on the schedule set in Automations → Loan Reminder.",
    },

    "loan_guarantor_notice": {
        "label": "Guarantor Notice",
        "category": "Loan Status Changes",
        "description": "Tell each guarantor, when a loan is approved, that they are guaranteeing it.",
    },
    "loan_guarantor_recovery": {
        "label": "Guarantor Recovery (Guarantor)",
        "category": "Loan Status Changes",
        "description": "Tell a guarantor when an overdue installment was paid from their account.",
    },
    "loan_guarantor_recovery_borrower": {
        "label": "Guarantor Recovery (Borrower)",
        "category": "Loan Status Changes",
        "description": "Tell the borrower when their guarantor's account paid an overdue installment.",
    },
    "loan_disbursement": {
        "label": "Loan Disbursed",
        "category": "Loan Status Changes",
        "description": "Notify clients when their loan has been disbursed.",
    },
    "loan_topup": {
        "label": "Loan Top-up",
        "category": "Loan Status Changes",
        "description": "Notify clients when their top-up is paid out: old balance cleared, cash sent, new total to repay.",
    },
    "loan_overdue": {
        "label": "Loan Overdue",
        "category": "Loan Status Changes",
        "description": "Notify clients when their loan is overdue.",
    },
    "loan_penalty_applied": {
        "label": "Loan Default / Penalty",
        "category": "Loan Status Changes",
        "description": "Notify clients when a penalty is applied to an overdue loan.",
    },
    "loan_rollover_created": {
        "label": "Loan Restructured",
        "category": "Loan Status Changes",
        "description": "Notify clients when their loan is rolled over into a new one.",
    },
    "loan_fully_repaid": {
        "label": "Loan Completion",
        "category": "Loan Status Changes",
        "description": "Notify clients when their loan is fully repaid.",
    },

    "loan_repayment_received": {
        "label": "Payment Received",
        "category": "Payments",
        "description": "Notify clients when a payment is made on their loan.",
    },

    "mini_statement": {
        "label": "Mini Statement",
        "category": "Statements",
        "description": "Sent when a client requests a mini statement (e.g. via USSD).",
    },
}

CONFIGURABLE_EVENT_KEYS = list(EVENT_CATALOG.keys())
