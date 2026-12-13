"""
The LendPoint Privacy Policy, Terms of Service and account-deletion page —
ONE source for both copies:

  - the website pages (/privacy/, /terms/, /delete-account/), rendered from
    these blocks by home.views + templates/public/legal_page.html, and
  - the mobile app's in-app copy (mobile/constants/legalDocuments.ts), which
    is GENERATED from this file:  python scripts/sync_mobile_legal.py

Edit the text here, bump VERSION, then run the sync script and commit both.
Google Play compares the policy URL, the in-app text and the store listing;
they must say the same thing.

Wording rules (Play review for a lending-adjacent app in Kenya):
  - LendPoint is a RECORD-KEEPING TOOL. Every page opens with the
    NOT_A_LENDER statement below — keep it first.
  - LendPoint is SOFTWARE. The institution is the lender. Never imply that
    LendPoint lends, approves, funds or advertises loans, and never describe
    the app as a way to get or apply for a loan.
  - State plainly what the app does NOT access (contacts, SMS, call logs,
    photos, location) — reviewers look for it.
  - Deletion: say exactly what is deleted and what the institution keeps and
    why (see accounts/services/account_deletion_service.py — keep in sync).
"""

VERSION = "2026-10.5"
EFFECTIVE_DATE = "22 October 2026"
CONTACT_EMAIL = "info@briliotechnologies.com"
COMPANY = "Brilio Technologies"

# The first thing every page says. Accurate as written: each institution's
# M-Pesa paybill is its own (integrations.TenantMpesaConfig per tenant), so
# repayments never pass through Brilio Technologies.
NOT_A_LENDER = [
    ("li", "LendPoint is not a lender.", "It does not lend money, offer, arrange, approve or advertise loans, "
           "or decide who gets credit. You cannot apply for a loan in the app."),
    ("li", "LendPoint does not hold or move your money.", "Repayments go straight from your M-Pesa to your "
           "institution's own paybill. LendPoint never receives them."),
    ("li", "Your institution is your lender.", "It sets your loan terms, interest, fees and repayment "
           "schedule, keeps your records, and is responsible for your loan."),
]

# Block types: ("h", text) heading · ("p", text) paragraph ·
# ("li", text) bullet · ("li", lead, text) bullet with a bold lead-in.

PRIVACY_POLICY = [
    ("p", f"LendPoint is a record-keeping tool made by {COMPANY}. Financial institutions in Kenya, such as "
          "microfinance institutions and licensed credit providers, use it to keep their clients' account "
          "records and offer account viewing and repayments."),
    *NOT_A_LENDER,
    ("p", "This policy "
          "explains what information the LendPoint mobile app, web portal and USSD service handle, why, "
          "who can see it, and the choices you have."),

    ("h", "Who is responsible for your information"),
    ("p", "Your institution decides what client information it collects and keeps, and is responsible for "
          "your account with it. LendPoint processes that information on the institution's behalf to run the "
          "service. For your app login and the app itself, LendPoint is responsible. If you have a question "
          "about your account or the details your institution holds, contact your institution first."),

    ("h", "What the app does, and what it does not do"),
    ("li", "Your institution creates your account and sends your login details by SMS. You cannot sign up "
           "in the app."),
    ("li", "The app lets you view your existing account with your institution: balances, repayment schedule, "
           "statements and notifications."),
    ("li", "It lets you make a repayment with M-Pesa from your registered phone number. You confirm the "
           "payment on your phone with your own M-Pesa PIN, and the money goes to your institution's own paybill."),
    ("li", "The app does not offer, arrange, approve or advertise loans, and you cannot apply for a loan in "
           "the app. LendPoint is not a lender and does not make credit decisions."),
    ("li", "The app does not check your credit, give you a credit score or loan limit, or share your "
           "information with lenders to get you offers."),

    ("h", "Information we handle"),
    ("li", "Identity and contact details:", "your name, phone number, email address (if you have one) and "
           "client number, as recorded by your institution."),
    ("li", "Account records:", "your loans, repayment schedule, payments and statement, as recorded by your "
           "institution."),
    ("li", "Payment details:", "when you pay with M-Pesa we receive your phone number, the amount and the "
           "M-Pesa transaction code. We never see or store your M-Pesa PIN."),
    ("li", "Login information:", "your password is stored only in encrypted (hashed) form. On your phone, "
           "the app keeps your session in the phone's secure storage."),
    ("li", "Notification token:", "a device token so we can send notifications you can switch off in your "
           "phone settings."),
    ("li", "Crash reports:", "technical error reports to help us fix problems. They do not include your "
           "balances or contact details."),

    ("h", "What the app never accesses"),
    ("p", "The LendPoint app does not ask for, read or upload your contacts, SMS messages, call logs, photos, "
          "camera, microphone, location or the list of other apps on your phone. It has no advertising and "
          "does not use an advertising ID."),

    ("h", "How we use information"),
    ("li", "To show you your account and to process repayments you make."),
    ("li", "To send messages about your account: one-time codes, payment confirmations and reminders."),
    ("li", "To keep the service secure, prevent fraud and investigate misuse."),
    ("li", "To meet legal obligations."),
    ("p", "We do not sell your information and we do not use it for advertising."),

    ("h", "Who can see your information"),
    ("li", "Your institution's authorised staff,", "according to the roles your institution gives them."),
    ("li", "Service providers that help us run LendPoint:", "Safaricom M-Pesa (payments), SMS and email "
           "delivery providers, cloud hosting and file storage, Expo (push notifications) and Sentry (crash "
           "reports). They may only use the information to provide their service."),
    ("li", "Authorities,", "where the law requires it."),
    ("p", "Each institution's data is kept separate. One institution cannot see another institution's clients. "
          "Your institution may also share information with credit reference bureaus where the law requires; "
          "that is covered by your institution's own privacy notice."),

    ("h", "Keeping and deleting information"),
    ("p", "You can delete your LendPoint app account at any time in the app (Account, then Delete my account) "
          "or by following the steps at lendpoint.africa/delete-account/."),
    ("p", "Deleting your account permanently removes your app login and app data: your password, profile "
          "photo, notification tokens and USSD PIN, and ends every signed-in session."),
    ("p", "Your institution keeps your client and loan records, including your identity details and repayment "
          "history, because lenders must keep them by law (in Kenya, generally for at least seven years after "
          "the relationship ends). Deleting your app account does not cancel or change any amount you owe. To "
          "ask your institution to erase records it is no longer required to keep, contact your institution."),

    ("h", "Security"),
    ("p", "Information is encrypted in transit, passwords are hashed, and staff logins are protected by "
          "one-time codes by default. "
          "Access is limited to people who need it. No system is perfectly secure, so please keep your "
          "password private and tell your institution straight away if you think someone else has used it."),

    ("h", "Your rights"),
    ("p", "Under Kenya's Data Protection Act, 2019 you may ask to access or correct your information, object to "
          "certain uses, or ask for it to be deleted where it no longer has to be kept. Contact your institution "
          f"or email {CONTACT_EMAIL}. You may also complain to the Office of the Data Protection Commissioner."),

    ("h", "Age"),
    ("p", "LendPoint is for adults (18 years and older). It is not directed at children."),

    ("h", "Changes to this policy"),
    ("p", "If we make important changes we will update the effective date above and tell you in the app."),

    ("h", "Contact us"),
    ("p", f"{COMPANY}, Mombasa, Kenya. Email: {CONTACT_EMAIL}."),
]

TERMS_OF_SERVICE = [
    ("p", f"These terms apply to your use of the LendPoint mobile app, web portal and USSD service, made by "
          f"{COMPANY}. By creating an account or signing in, you agree to them."),

    ("h", "What LendPoint is"),
    ("p", "LendPoint is a record-keeping tool used by independent financial institutions. It shows you the "
          "records your institution keeps and lets you make repayments to your institution."),
    *NOT_A_LENDER,

    ("h", "Institutions that use LendPoint"),
    ("p", "Each institution that uses LendPoint is an independent business. It is responsible for holding any "
          "licence it needs, for its own lending decisions, terms and charges, and for following Kenyan law, "
          "including the rules on how lenders treat and contact their clients. LendPoint does not act as the "
          "institution's agent in lending or collecting debts."),
    ("p", "Messages you receive about your account, such as payment confirmations and reminders, are sent on "
          "your institution's behalf using the contact details it holds for you."),

    ("h", "Your account"),
    ("li", "Your institution creates your account and decides whether to give you access; your login "
           "details are sent by SMS when it does."),
    ("li", "You must be 18 or older and the person the account belongs to."),
    ("li", "Keep your password and one-time codes private. You are responsible for activity on your account."),
    ("li", "What you can see and do depends on the role your institution gives you."),

    ("h", "Payments"),
    ("li", "Repayments in the app are made with M-Pesa to your institution's own paybill, from your registered "
           "phone number. You approve each payment on your phone with your M-Pesa PIN."),
    ("li", "LendPoint does not charge you a fee for using the app or making a payment. Standard M-Pesa "
           "charges set by Safaricom may apply."),
    ("li", "A payment is applied to your loan by your institution's records. If a payment does not show, "
           "contact your institution with the M-Pesa transaction code."),

    ("h", "Accuracy of records"),
    ("p", "Balances, schedules and statements come from your institution's records. If something looks wrong, "
          "contact your institution. Questions or disputes about a loan are between you and your institution."),

    ("h", "Acceptable use"),
    ("li", "Do not try to access another person's account or another institution's data."),
    ("li", "Do not interfere with or try to get around the service's security."),
    ("li", "Do not use LendPoint for anything unlawful."),

    ("h", "Suspension and ending access"),
    ("p", "Your institution can switch off your access. We may suspend an account that breaks these terms or "
          "puts the service or other users at risk."),

    ("h", "Deleting your account"),
    ("p", "You can delete your app account at any time in the app or at lendpoint.africa/delete-account/. "
          "This removes your app login and app data. Your institution keeps your client and loan records as "
          "the law requires, and deleting your account does not change any amount you owe. See the Privacy "
          "Policy for details."),

    ("h", "No warranty and limits"),
    ("p", "We work to keep LendPoint accurate and available, but it is provided \"as is\" and we cannot "
          "promise it will always be error-free or uninterrupted. To the extent the law allows, we are not "
          "liable for losses caused by your institution's records or decisions, or by events outside our "
          "control."),

    ("h", "Governing law"),
    ("p", "These terms are governed by the laws of Kenya."),

    ("h", "Changes to these terms"),
    ("p", "If we make important changes we will update the effective date above and tell you in the app."),

    ("h", "Contact us"),
    ("p", f"{COMPANY}, Mombasa, Kenya. Email: {CONTACT_EMAIL}."),
]

DELETE_ACCOUNT = [
    ("p", f"This page explains how to delete your account in the LendPoint app (by {COMPANY}) and what happens "
          "to your information when you do. LendPoint is a record-keeping tool used by financial institutions; "
          "it is not a lender."),

    ("h", "Option 1: Delete it in the app"),
    ("li", "Sign in to the LendPoint app."),
    ("li", "Open the Account tab."),
    ("li", "Under Danger zone, tap Delete my account."),
    ("li", "Enter your password to confirm."),
    ("p", "Your account is deleted straight away and you are signed out."),

    ("h", "Option 2: Ask us by email"),
    ("p", f"If you cannot sign in, email {CONTACT_EMAIL} from the email address or phone number registered on "
          "your account, with the subject \"Delete my LendPoint account\". Include your full name, the phone "
          "number on your account and the name of your institution. We will confirm the request came from you "
          "before deleting the account, and tell you when it is done."),

    ("h", "What is deleted"),
    ("li", "Your app login: you can no longer sign in, and every signed-in session is ended."),
    ("li", "App data: your password, profile photo, notification tokens and USSD PIN."),

    ("h", "What your institution keeps"),
    ("p", "Your client and loan records, including your identity details, loans, repayments and statement, are "
          "kept by your institution. Lenders must keep these records by law (in Kenya, generally for at least "
          "seven years after the relationship ends), and they are needed for audits and to prevent fraud."),
    ("p", "Deleting your app account does not close your loan or change any amount you owe. To ask your "
          "institution to erase records it no longer has to keep, contact your institution."),
    ("p", "More detail is in our Privacy Policy at lendpoint.africa/privacy/."),
]

# lendpoint.africa/mobile-app/ — the store listing's website link. Says what
# the app is (and is not) before anything else.
MOBILE_APP = [
    ("p", f"The LendPoint app, by {COMPANY}, is a record-keeping app for clients and staff of financial "
          "institutions in Kenya that use LendPoint: account viewing and repayments."),
    *NOT_A_LENDER,

    ("h", "For clients"),
    ("li", "See your existing account with your institution: balance, repayment schedule and statement."),
    ("li", "Repay with M-Pesa from your registered phone. You confirm each payment with your own M-Pesa PIN."),
    ("li", "Get payment confirmations and reminders before an instalment is due."),
    ("li", "Your institution sets up your account and sends your login details by SMS."),

    ("h", "For staff"),
    ("li", "View your institution's client records, balances and the day's payments."),
    ("li", "See each client's statement and repayment history, and activate client logins."),
    ("p", "Lending decisions are made by the institution itself, outside the app."),

    ("h", "What the app never accesses"),
    ("p", "The app does not read your contacts, SMS messages, call logs, photos or location, and it has no "
          "advertising."),

    ("h", "Privacy, terms and deleting your account"),
    ("li", "Privacy Policy: lendpoint.africa/privacy/"),
    ("li", "Terms of Service: lendpoint.africa/terms/"),
    ("li", "Delete your account: lendpoint.africa/delete-account/"),

    ("h", "Help"),
    ("p", "Questions about your loan, balance or a payment: contact your institution. Problems with the app: "
          f"email {CONTACT_EMAIL}."),
]

PAGES = {
    "privacy": {"title": "Privacy Policy", "blocks": PRIVACY_POLICY,
                "description": "How LendPoint collects, uses and protects your information across the LendPoint app, web portal and USSD service, and the choices and rights you have."},
    "terms": {"title": "Terms of Service", "blocks": TERMS_OF_SERVICE,
              "description": "The terms for using LendPoint loan management software, the LendPoint app, web portal and USSD service: accounts, payments and your obligations."},
    "mobile-app": {"title": "The LendPoint App", "blocks": MOBILE_APP,
                   "description": "The LendPoint app: a record-keeping app for clients and staff of financial "
                                  "institutions: account viewing and repayments. LendPoint is not a lender."},
    "delete-account": {"title": "Delete Your Account", "blocks": DELETE_ACCOUNT,
                       "description": "How to delete your LendPoint app account from the app or by request, what happens to your data, and what your lender must keep by law after deletion."},
}


def as_template_blocks(blocks):
    """(type, ...) tuples → dicts the legal_page.html template can render,
    grouping consecutive bullets into one list."""
    out = []
    for block in blocks:
        kind = block[0]
        if kind == "li":
            item = {"lead": block[1], "text": block[2]} if len(block) == 3 else {"lead": "", "text": block[1]}
            if out and out[-1]["type"] == "ul":
                out[-1]["items"].append(item)
            else:
                out.append({"type": "ul", "items": [item]})
        else:
            out.append({"type": kind, "text": block[1]})
    return out
