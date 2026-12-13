"""FAQ content for public pages, plus the FAQPage structured data built from it.

FAQs are (question, answer) tuples. Render them with includes/faq-accordion.html
and pass faq_schema_json() to the page's structured_data block, so what Google
reads is always exactly what visitors see.
"""

import json

HOME_FAQS = [
    (
        "What is a loan management system?",
        "A loan management system is software that runs a lender's whole loan "
        "lifecycle: onboarding borrowers, loan products, applications and approvals, "
        "disbursement, repayment schedules, collections and reporting. LendPoint does "
        "this for Kenyan SACCOs, microfinance institutions and digital lenders, with "
        "M-Pesa built in.",
    ),
    (
        "How much does LendPoint cost?",
        "The Starter plan is KES 5,000 per month and the Professional plan, for "
        "multi-branch lenders, is KES 8,000 per month. Paying yearly saves about 17%. "
        "A one-time KES 10,000 onboarding and migration fee applies, and Enterprise "
        "pricing is quoted on request.",
    ),
    (
        "Is there a free trial?",
        "Yes. Every plan starts with a 7-day free trial, and no credit card is "
        "required. You can set up your own loan products and test the full system "
        "before you pay.",
    ),
    (
        "Does LendPoint work with M-Pesa?",
        "Yes. Approved loans can be sent straight to the borrower's M-Pesa, "
        "repayments to your Paybill are matched to the right loan automatically, and "
        "you can send an STK push so borrowers pay the exact installment with their PIN.",
    ),
    (
        "Can borrowers without a smartphone use it?",
        "Yes. Borrowers can register, check their loan limit, apply, repay and get a "
        "mini-statement over USSD on any phone. USSD is on every plan: connect your own USSD "
        "code and it's ready to go. Smartphone users also get a self-service "
        "web portal, and the LendPoint app for account viewing and repayments.",
    ),
    (
        "Who is LendPoint for?",
        "SACCOs, microfinance institutions, digital credit providers and individual "
        "lenders in Kenya. LendPoint focuses on lending. For savings, shares and "
        "dividends, see our sister product ChamaPoint, with SaccoPoint coming soon.",
    ),
    (
        "Can we migrate our existing loans?",
        "Yes, from Excel or another system. Borrowers can be bulk-uploaded, and our onboarding team helps migrate "
        "active loans and balances as part of the onboarding and migration package.",
    ),
    (
        "Is our data secure?",
        "Each lender's data is kept in its own isolated database, staff access is "
        "controlled by role, and every loan action is recorded in an audit log.",
    ),
]


FAQ_PAGE_FAQS = HOME_FAQS + [
    (
        "What happens when my trial ends?",
        "If you choose a plan, your data and setup are saved and you just continue "
        "using the system. If not, your account will pause, but we keep your data for "
        "30 days in case you return.",
    ),
    (
        "Can I switch plans later?",
        "Yes. You can upgrade, downgrade, or switch between monthly and yearly plans at "
        "any time. Changes take effect immediately or at the next billing cycle.",
    ),
    (
        "Can I run several branches?",
        "Yes. The Professional plan supports unlimited branches, with a manager per "
        "branch, branch-restricted staff access and approvals, and both consolidated and "
        "per-branch views of your portfolio.",
    ),
    (
        "Does LendPoint support flat rate and reducing balance interest?",
        "Yes. Each loan product can use flat-rate or reducing-balance interest, with "
        "weekly, bi-weekly or monthly installments or a single bullet repayment, plus "
        "processing and legal fees.",
    ),
    (
        "Do you offer support or training?",
        "Yes. We offer email and chat support, onboarding sessions and step-by-step "
        "guides. Enterprise clients get 1-on-1 onboarding and priority support.",
    ),
]


SECURITY_FAQS = [
    (
        "Is each lender's data separate on LendPoint?",
        "Yes. Every institution has its own isolated database schema, and sign-in tokens are bound to one "
        "institution, so one lender's session can't read another lender's data.",
    ),
    (
        "How are M-Pesa and SMS credentials protected?",
        "Integration credentials such as M-Pesa (Daraja), SMS gateway, bank and USSD settings are stored "
        "encrypted in the database, and all traffic to LendPoint is encrypted over HTTPS.",
    ),
    (
        "What stops someone guessing a password?",
        "Accounts are locked for an hour after five failed sign-in attempts, sign-in can require a one-time "
        "passcode, and passwords are stored only as one-way hashes.",
    ),
    (
        "How often is data backed up?",
        "Production databases are backed up automatically every eight hours, and backups are copied off the "
        "server to separate cloud storage.",
    ),
    (
        "Does LendPoint access borrowers' phone contacts?",
        "No. LendPoint and the LendPoint app don't access contacts, SMS messages, call logs, photos or location.",
    ),
    (
        "Who is the data controller for borrower data?",
        "Your institution. Under Kenya's Data Protection Act, the lender is the data controller and LendPoint "
        "processes borrower data on its behalf.",
    ),
    (
        "Is LendPoint registered with the ODPC?",
        "Yes. LendPoint is registered with the Office of the Data Protection Commissioner (ODPC) under "
        "Kenya's Data Protection Act, 2019.",
    ),
]


def faq_schema_json(faqs):
    """FAQPage JSON-LD for the given (question, answer) pairs, safe to embed in <script>."""
    data = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": question,
                "acceptedAnswer": {"@type": "Answer", "text": answer},
            }
            for question, answer in faqs
        ],
    }
    # "</" escaped so answer text can never close the <script> tag early.
    return json.dumps(data).replace("</", "<\\/")
