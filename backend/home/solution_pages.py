"""Keyword landing pages ("solutions") for the public site.

Each entry is rendered by SolutionPageView through public/solution.html. The
long-form body lives in templates/public/solutions/<key>.html; the FAQs live
here so the visible FAQ section and the FAQPage structured data come from one
source and can never drift apart.

Keep claims factual: only describe what the product actually does, and keep
pricing in sync with includes/pricing-plans.html.
"""

import datetime

# Shown under each page's H1 and in its WebPage structured data. Bump when the
# pages are reviewed; a page can override with its own "updated" date.
PAGES_UPDATED = datetime.date(2026, 11, 25)
PAGES_AUTHOR = "Brian Oginga"

SOLUTION_PAGES = {
    "sacco_loan_management": {
        "title": "SACCO Loan Management System in Kenya | LendPoint",
        "description": (
            "SACCO loan management system for Kenya: guarantors, M-Pesa disbursement and repayments, arrears tracking and audit trails. From KES 5,000/month."
        ),
        "h1": "SACCO Loan Management System for Kenyan SACCOs",
        "breadcrumb": "SACCO Loan Management",
        "faqs": [
            (
                "What is a SACCO loan management system?",
                "It is software that runs the credit side of a SACCO: setting up loan "
                "products, taking applications, checking guarantors and limits, approving "
                "and disbursing loans, generating repayment schedules, receiving repayments "
                "and following up arrears. It replaces paper loan forms, Excel ledgers and "
                "manual M-Pesa reconciliation with one system and one audit trail.",
            ),
            (
                "Does LendPoint handle SACCO savings, shares and dividends?",
                "No. LendPoint focuses on lending. Savings, share capital and dividends are "
                "covered by our sister products: ChamaPoint for chamas and investment groups "
                "today, and SaccoPoint for full SACCO operations, which is coming soon. Many "
                "SACCOs use LendPoint to run their loan book alongside their existing "
                "savings system.",
            ),
            (
                "Can members apply for loans without a smartphone?",
                "Yes. Members can register, check their loan limit, apply for a loan, repay "
                "and get a mini-statement over USSD on any phone. Members with smartphones "
                "can also use the self-service web portal, and the LendPoint app for account "
                "viewing and repayments.",
            ),
            (
                "Does LendPoint support guarantors and collateral?",
                "Yes. You can record guarantors and collateral against a member and their "
                "loan, and use credit scores and loan limits to control how much each member "
                "can borrow under each product.",
            ),
            (
                "Is LendPoint SASRA compliant?",
                "SASRA regulates SACCOs, not software, so no system is \"SASRA approved\". "
                "What LendPoint gives you is what a regulated SACCO needs from its loan "
                "system: a complete audit log of every loan action, role-based staff access, "
                "a general ledger behind every money movement, and exportable reports for "
                "your returns and auditors.",
            ),
            (
                "How much does a SACCO loan management system cost in Kenya?",
                "LendPoint costs KES 5,000 per month on the Starter plan and KES 8,000 per "
                "month on the Professional plan (multi-branch), or about 17% less when paid "
                "yearly. A one-time KES 10,000 onboarding and migration fee applies. "
                "Enterprise pricing is quoted on request.",
            ),
            (
                "Can we migrate our existing loans from Excel or another system?",
                "Yes. Members can be bulk-uploaded, and our onboarding team helps migrate "
                "active loans and balances as part of the onboarding and migration package.",
            ),
            (
                "How long does it take to get started?",
                "You can open a 7-day free trial immediately with no credit card. Most "
                "SACCOs configure their loan products and go live within a couple of weeks, "
                "depending on how much historical data is migrated and how quickly M-Pesa "
                "Paybill access is set up.",
            ),
        ],
        "related": [
            ("home:mpesa_loan_management", "M-Pesa loan management system"),
            ("home:microfinance_software", "Microfinance management system"),
            ("post:loan-arrears-management-kenya-penalties-grace-periods", "Loan arrears management in Kenya"),
            ("post:loan-management-system-in-kenya-complete-guide-for-saccos-mfis-2026", "Loan management system in Kenya: complete guide"),
        ],
    },
    "microfinance_software": {
        "title": "Microfinance Management System in Kenya | LendPoint",
        "description": (
            "Microfinance management system for Kenyan MFIs: weekly or monthly loans, M-Pesa disbursement, automated collections and branches. 7-day free trial."
        ),
        "h1": "Microfinance Management System Built for Kenyan MFIs",
        "breadcrumb": "Microfinance Software",
        "faqs": [
            (
                "What is a microfinance management system?",
                "A microfinance management system is software that runs an MFI's lending "
                "operations end to end: client onboarding and KYC, loan products, "
                "applications and approvals, disbursement, repayment schedules, collections, "
                "accounting and reporting. In Kenya it also needs to disburse and collect "
                "through M-Pesa.",
            ),
            (
                "What is the best microfinance software in Kenya?",
                "The best system is the one that fits how you lend. For most Kenyan MFIs and "
                "micro lenders that means native M-Pesa disbursement and repayment matching, "
                "weekly or bi-weekly installment products, USSD access for borrowers, "
                "branch-level controls and transparent pricing in KES. LendPoint is built "
                "around exactly those needs.",
            ),
            (
                "Can LendPoint handle weekly and daily-style micro loans?",
                "Yes. Products can be weekly, bi-weekly or monthly installment loans, or "
                "single-payment bullet loans, with terms from one week upwards. Fees can be "
                "deducted at disbursement or collected with repayments.",
            ),
            (
                "Does it support flat rate and reducing balance interest?",
                "Yes. LendPoint calculates flat-rate and reducing-balance interest and "
                "generates the full repayment schedule at approval, including processing "
                "and legal fees.",
            ),
            (
                "Can I manage several branches?",
                "Yes. The Professional plan supports unlimited branches with a manager per "
                "branch, branch-restricted staff access and approvals, and both consolidated "
                "and per-branch views of your portfolio.",
            ),
            (
                "How does LendPoint help reduce defaults?",
                "Automated SMS reminders before due dates, instant repayment matching from "
                "M-Pesa, configurable penalties and grace handling for overdue installments, "
                "credit scores and loan limits per borrower, and dashboards that show "
                "arrears as they build up rather than at month end.",
            ),
            (
                "How much does microfinance software cost in Kenya?",
                "LendPoint starts at KES 5,000 per month (Starter) and KES 8,000 per month "
                "for multi-branch MFIs (Professional), with about 17% off when paid yearly "
                "and a one-time KES 10,000 onboarding and migration fee.",
            ),
            (
                "Is my borrowers' data secure?",
                "Each lender's data is held in its own isolated database schema, access is "
                "controlled by staff roles, and every loan action is written to an audit log. "
                "This supports your obligations as a data controller under Kenya's Data "
                "Protection Act, 2019.",
            ),
        ],
        "related": [
            ("home:digital_lending_software", "Digital lending software"),
            ("home:mpesa_loan_management", "M-Pesa loan management system"),
            ("post:best-loan-management-system-in-kenya-scale-your-lending-business-with-lendpoint", "Microfinance loan software: cutting NPLs"),
            ("post:loan-arrears-management-kenya-penalties-grace-periods", "Loan arrears management in Kenya"),
        ],
    },
    "digital_lending_software": {
        "title": "Digital Lending Software for Kenyan Lenders | LendPoint",
        "description": (
            "Digital lending software for Kenyan lenders: USSD and web applications, credit scoring, instant M-Pesa disbursement and automated collections."
        ),
        "h1": "Digital Lending Software for Kenyan Credit Providers",
        "breadcrumb": "Digital Lending Software",
        "faqs": [
            (
                "What is digital lending software?",
                "Digital lending software lets borrowers apply, get approved, receive funds "
                "and repay without visiting a branch. In Kenya that usually means "
                "applications over USSD or a web portal, automated scoring and limits, "
                "disbursement to M-Pesa and repayments via Paybill or STK push, with the "
                "back office handled in the same system.",
            ),
            (
                "Do I need a CBK licence to run a lending business?",
                "Yes. Since the 2026 Non-Deposit-Taking Credit Providers Regulations, "
                "every lender that lends its own money without taking deposits must be "
                "registered or licensed by the Central Bank of Kenya, whether it lends "
                "through an app, USSD or an office. Google Play also only lists Kenyan loan "
                "apps from lenders in the CBK directory. Software does not replace the "
                "licence, but it should help you meet its disclosure, data protection and "
                "record-keeping expectations.",
            ),
            (
                "Can borrowers apply over USSD?",
                "Yes. Borrowers can register, set a PIN, check their limit, apply, repay and "
                "get a mini-statement over USSD, so you can lend to customers on any phone.",
            ),
            (
                "How fast can loans be disbursed?",
                "Once a loan is approved, LendPoint can send the funds to the borrower's "
                "M-Pesa automatically through the M-Pesa B2C API. Repayments made through "
                "your Paybill are matched to the right loan automatically.",
            ),
            (
                "How does credit scoring work in LendPoint?",
                "Each borrower has a credit score and a loan limit, and each loan product "
                "sets a minimum score and minimum and maximum amounts. Repayment behaviour "
                "feeds back into what a borrower can access next time.",
            ),
            (
                "Can I offer rollovers and early repayment discounts?",
                "Yes. Rollovers close the original loan and open a linked new one with a "
                "full audit trail, and each product can offer a discount for early full "
                "repayment.",
            ),
            (
                "What does LendPoint cost for a digital lender?",
                "Plans start at KES 5,000 per month, with a one-time KES 10,000 onboarding "
                "fee. High-volume lenders that need custom integrations can request "
                "Enterprise pricing.",
            ),
        ],
        "related": [
            ("home:mpesa_loan_management", "M-Pesa loan management system"),
            ("home:microfinance_software", "Microfinance management system"),
            ("post:digital-lending-platform-in-kenya-how-mfis-and-saccos-are-cutting-loan-processing-time-by-80-with-lendpoint", "How digital lending cuts processing time"),
            ("post:automate-mpesa-loan-repayments-kenya", "Automating M-Pesa loan repayments"),
        ],
    },
    "mpesa_loan_management": {
        "title": "M-Pesa Loan Management System for Kenya | LendPoint",
        "description": (
            "Disburse loans to M-Pesa and match Paybill and STK push repayments automatically. The M-Pesa loan management system for Kenyan lenders."
        ),
        "h1": "M-Pesa Loan Management System: Disburse and Collect Automatically",
        "breadcrumb": "M-Pesa Loan Management",
        "faqs": [
            (
                "Can a loan management system disburse loans directly to M-Pesa?",
                "Yes. LendPoint uses Safaricom's M-Pesa B2C API to send approved loans "
                "straight to the borrower's phone, and records the disbursement against the "
                "loan and in the general ledger.",
            ),
            (
                "How are M-Pesa repayments matched to loans?",
                "Repayments to your Paybill arrive through the M-Pesa C2B API and are "
                "matched to the borrower's loan automatically. You can also send an STK "
                "push so the borrower just enters their M-Pesa PIN to pay the exact "
                "installment.",
            ),
            (
                "What do I need to connect M-Pesa?",
                "A Paybill (or till) number registered to your business and access to "
                "Safaricom's Daraja API. Our onboarding team helps you set up the "
                "credentials and connect them to LendPoint.",
            ),
            (
                "Can I also accept bank payments?",
                "Yes. Alongside M-Pesa, LendPoint integrates with KCB through the Buni "
                "API, and payments recorded manually are posted to the same ledger.",
            ),
            (
                "Does LendPoint send SMS reminders?",
                "Yes. Borrowers get SMS notifications for approval, disbursement, upcoming "
                "due dates, payments received and overdue installments.",
            ),
            (
                "What happens if a borrower pays the wrong amount?",
                "Payments are applied to installments in due-date order, so a partial "
                "payment reduces the oldest installment and a larger payment clears "
                "several. Anything above the total outstanding is credited to the "
                "borrower's wallet. Every movement is recorded in the ledger with the "
                "balance before and after.",
            ),
        ],
        "related": [
            ("post:automate-mpesa-loan-repayments-kenya", "Paybill, STK push and C2B explained"),
            ("home:sacco_loan_management", "SACCO loan management system"),
            ("home:loan_repayment_software", "Loan repayment software"),
            ("home:microfinance_software", "Microfinance management system"),
        ],
    },
    "loan_tracking_software": {
        "title": "Loan Tracking Software for Kenyan Lenders | LendPoint",
        "description": "Track every loan, installment and payment in one place: daily collection sheets, missed-payment lists, M-Pesa matching and SMS reminders. Free trial.",
        "h1": "Loan Tracking Software: Know Who Owes What, Every Day",
        "breadcrumb": "Loan Tracking Software",
        "faqs": [
            (
                "What is loan tracking software?",
                "Software that keeps a live record of every loan you have issued: the amount, the repayment "
                "schedule, what has been paid, what is overdue and what is left. It replaces the spreadsheet or "
                "notebook most small lenders start with, and updates balances as payments arrive.",
            ),
            (
                "Can I see which borrowers missed a payment today?",
                "Yes. LendPoint's collection sheets list loans with an installment due on a given date (with "
                "any arrears), loans with at least one missed installment, and loans past their final due date "
                "with a balance left. Each sheet can be filtered by branch or loan officer and printed for "
                "field collectors.",
            ),
            (
                "Does loan tracking work with M-Pesa?",
                "Yes. Paybill and STK push repayments arrive through the M-Pesa API and are matched to the "
                "borrower's loan automatically, so balances are up to date without anyone reconciling "
                "statements by hand.",
            ),
            (
                "Can I import loans from Excel or another system?",
                "Yes. Existing borrowers and running loans can be imported in bulk, and our onboarding team "
                "helps you move your data from spreadsheets or another system such as Loandisk.",
            ),
            (
                "Can loan officers only see their own borrowers?",
                "Yes. Staff permissions are set per person, and lists can be scoped to a branch or loan "
                "officer, so each officer works their own portfolio while managers see everything.",
            ),
            (
                "How much does LendPoint cost?",
                "KES 5,000 a month (Starter) or KES 8,000 a month (Professional, multi-branch), plus a "
                "one-time KES 10,000 onboarding fee, with a 7-day free trial.",
            ),
        ],
        "related": [
            ("home:loan_repayment_software", "Loan repayment software"),
            ("home:mpesa_loan_management", "M-Pesa loan management"),
            ("post:loan-collection-software-kenya", "Loan collection software in Kenya"),
            ("home:microfinance_software", "Microfinance management system"),
        ],
    },
    "loan_repayment_software": {
        "title": "Loan Repayment Software with M-Pesa | LendPoint Kenya",
        "description": "Repayment schedules, M-Pesa Paybill and STK push collection, automatic reminders, penalties and early settlement quotes for Kenyan lenders.",
        "h1": "Loan Repayment Software: Schedules, M-Pesa Collection and Reminders",
        "breadcrumb": "Loan Repayment Software",
        "faqs": [
            (
                "What does loan repayment software do?",
                "It builds each borrower's repayment schedule, collects and records payments, applies them to "
                "the right installments, reminds borrowers before and after due dates, and charges any "
                "penalties your loan product sets. LendPoint does all of this and posts every payment to the "
                "general ledger.",
            ),
            (
                "Which repayment methods does LendPoint support?",
                "Flat rate and reducing balance interest, repaid in daily, weekly, fortnightly or monthly "
                "installments, or as one lump sum (a bullet loan), set per loan product. Payments come in through M-Pesa Paybill, STK push, USSD, "
                "KCB bank integration or as cash and bank payments recorded by staff.",
            ),
            (
                "What happens when a borrower has more than one loan?",
                "If the Paybill account number is the loan reference, the payment goes to that loan. If it is "
                "the borrower's ID number, it goes to their open loans in the order you choose in settings: "
                "newest, oldest or most overdue first. You can let any overpayment spill over to their other "
                "loans, and what is left goes to their wallet.",
            ),
            (
                "Can a borrower pay off a loan early?",
                "Yes. LendPoint gives an early settlement quote for any date, with the option to charge "
                "interest pro rata, up to the next installment, or in full, and closes the loan once the "
                "quoted amount is paid.",
            ),
            (
                "Does it send repayment reminders?",
                "Yes. SMS reminders go out a set number of days before the due date and on the due date, and "
                "overdue reminders repeat on a schedule you set until the installment is paid.",
            ),
            (
                "Can I waive a penalty?",
                "Yes. Staff with the right permission can waive unpaid penalties on a loan, and the daily "
                "penalty run will not charge the same penalty again.",
            ),
        ],
        "related": [
            ("home:loan_tracking_software", "Loan tracking software"),
            ("home:mpesa_loan_management", "M-Pesa loan management"),
            ("post:flat-rate-vs-reducing-balance-interest-kenya", "Flat rate vs reducing balance interest"),
            ("post:automate-mpesa-loan-repayments-kenya", "Automating M-Pesa loan repayments"),
        ],
    },
}


# ── Location pages ────────────────────────────────────────────────────────────
# A Kenya hub plus one page per major city. Each city page has its own body
# (local lending context, products, support) so they are not template clones.
# "location": True hides the generic "lenders anywhere in Kenya" block, which
# these pages cover in their own words.
_PRICE_ANSWER = (
    "KES 5,000 a month (Starter) or KES 8,000 a month (Professional, multi-branch), plus a one-time "
    "KES 10,000 onboarding fee, with a 7-day free trial."
)

LOCATION_PAGES = {
    "loan_management_kenya": {
        "location": True,
        "title": "Loan Management System & Software in Kenya | LendPoint",
        "description": (
            "Loan management software for Kenyan lenders in Nairobi, Mombasa, Kisumu, Nakuru and "
            "Eldoret: who regulates you, a KES loan example and M-Pesa built in."
        ),
        "h1": "Loan Management System in Kenya for Lenders in Nairobi, Mombasa and Kisumu",
        "breadcrumb": "Loan Management System in Kenya",
        "faqs": [
            ("Which regulator oversees my lending business in Kenya?",
             "It depends on the institution. Banks and microfinance banks are licensed by the Central Bank of "
             "Kenya. Lenders that lend their own money without taking deposits must be licensed or registered "
             "by CBK under the 2026 Non-Deposit Taking Credit Providers Regulations. Deposit-taking SACCOs are "
             "supervised by SASRA, other SACCOs by the Commissioner for Co-operative Development, and every "
             "lender must comply with the Data Protection Act."),
            ("Can lenders anywhere in Kenya use LendPoint?",
             "Yes. LendPoint runs in the cloud, so lenders in Nairobi, Mombasa, Kisumu, Nakuru, Eldoret or any "
             "other town use the same system through a browser, and their clients can use the portal, the "
             "LendPoint app or USSD."),
            ("Does LendPoint work in Kenyan shillings with M-Pesa?",
             "Yes. Amounts, schedules and statements are in KES, approved loans can be sent to M-Pesa through "
             "the B2C API, and Paybill repayments are matched to loans automatically."),
            ("How much does a loan management system cost in Kenya?",
             "LendPoint costs " + _PRICE_ANSWER),
            ("What does a KES 50,000 loan over six months cost?",
             "At 3% a month, a flat rate charges KES 9,000 interest (six installments of KES 9,833.33), while a "
             "reducing balance with equal installments charges KES 5,379.25 (six installments of KES 9,229.88)."),
            ("Can I move my existing loans into LendPoint?",
             "Yes. Borrowers can be bulk-uploaded, and the onboarding team helps migrate active loans and "
             "balances, wherever in Kenya you are."),
        ],
        "related": [
            ("post:loan-management-system-in-kenya-complete-guide-for-saccos-mfis-2026", "Loan management system in Kenya: complete guide"),
            ("post:cbk-digital-credit-provider-licence-kenya", "How to get a CBK lending licence"),
            ("post:loan-management-software-cost-kenya", "Loan management software cost in Kenya"),
            ("home:microfinance_software", "Microfinance management system"),
        ],
    },
    "loan_management_nairobi": {
        "location": True,
        "title": "Loan Management System in Nairobi | LendPoint",
        "description": (
            "Loan management software for Nairobi SACCOs, MFIs and lenders: M-Pesa built in, check-off "
            "and digital lending, CBK-ready records. From KES 5,000/month."
        ),
        "h1": "Loan Management System for Lenders in Nairobi",
        "breadcrumb": "Nairobi",
        "faqs": [
            ("Is LendPoint available to lenders in Nairobi?",
             "Yes. LendPoint is cloud-based, so Nairobi lenders sign up online, and onboarding, training and "
             "support are done remotely, with no office visit needed."),
            ("Can LendPoint handle check-off loans for Nairobi employers?",
             "Lenders run check-off loans as monthly installment products and record each employer remittance "
             "against the borrower's loan. LendPoint doesn't have a dedicated employer check-off module."),
            ("Does LendPoint help Nairobi digital lenders with CBK compliance?",
             "LendPoint fixes interest, fees and the schedule at approval, logs every action on a loan, and "
             "never accesses borrowers' phone contacts, which supports CBK's disclosure, record-keeping and "
             "collection rules. Licensing itself is between you and CBK."),
            ("How much does LendPoint cost for a Nairobi lender?", _PRICE_ANSWER),
        ],
        "related": [
            ("home:loan_management_kenya", "Loan management system in Kenya"),
            ("post:check-off-loans-kenya", "Check-off loans and the two-thirds rule"),
            ("home:digital_lending_software", "Digital lending software"),
            ("post:cbk-digital-credit-provider-licence-kenya", "How to get a CBK lending licence"),
        ],
    },
    "loan_management_mombasa": {
        "location": True,
        "title": "Loan Management System in Mombasa | LendPoint",
        "description": (
            "Loan management software built in Mombasa for coast SACCOs, MFIs and lenders: weekly "
            "loans, M-Pesa built in and local support. From KES 5,000/month."
        ),
        "h1": "Loan Management System Built in Mombasa for Coast Lenders",
        "breadcrumb": "Mombasa",
        "faqs": [
            ("Is LendPoint based in Mombasa?",
             "Yes. LendPoint is built by Brilio Technologies in Mombasa (Bamburi), so coast lenders get "
             "support from a team in the same town."),
            ("Can LendPoint handle weekly loans for traders?",
             "Yes. Products can be weekly, bi-weekly or monthly, or a single bullet payment, with flat or "
             "reducing-balance interest and fees deducted at disbursement or repaid with the loan."),
            ("Does LendPoint work for lenders elsewhere on the coast?",
             "Yes. It runs in the cloud, so lenders in Kilifi, Malindi, Kwale, Diani or anywhere else on the "
             "coast use the same system, and clients can use the portal, the LendPoint app or USSD."),
            ("How much does LendPoint cost?", _PRICE_ANSWER),
        ],
        "related": [
            ("home:loan_management_kenya", "Loan management system in Kenya"),
            ("home:microfinance_software", "Microfinance management system"),
            ("post:flat-rate-vs-reducing-balance-interest-kenya", "Flat rate vs reducing balance"),
            ("post:loan-arrears-management-kenya-penalties-grace-periods", "Loan arrears management"),
        ],
    },
    "loan_management_kisumu": {
        "location": True,
        "title": "Loan Management System in Kisumu | LendPoint",
        "description": (
            "Loan management software for Kisumu and western Kenya SACCOs, MFIs and lenders: weekly "
            "loans, M-Pesa and USSD for any phone. From KES 5,000/month."
        ),
        "h1": "Loan Management System for Lenders in Kisumu and Western Kenya",
        "breadcrumb": "Kisumu",
        "faqs": [
            ("Is LendPoint available to lenders in Kisumu?",
             "Yes. LendPoint is cloud-based, so Kisumu lenders sign up online, and onboarding, training and "
             "support are done remotely."),
            ("Can borrowers without smartphones use LendPoint?",
             "Yes. Borrowers can check their limit, repay and get a mini-statement over USSD on any phone, "
             "which matters for clients outside town centres."),
            ("Does LendPoint support short weekly loans?",
             "Yes. Weekly and bi-weekly installment products with terms from one week are supported, with SMS "
             "reminders before each due date."),
            ("How much does LendPoint cost?", _PRICE_ANSWER),
        ],
        "related": [
            ("home:loan_management_kenya", "Loan management system in Kenya"),
            ("post:micro-loan-software-kenya", "Micro loan software: how to choose"),
            ("post:how-to-start-micro-lending-business-kenya", "How to start a micro lending business"),
            ("home:mpesa_loan_management", "M-Pesa loan management system"),
        ],
    },
    "loan_management_nakuru": {
        "location": True,
        "title": "Loan Management System in Nakuru | LendPoint",
        "description": (
            "Loan management software for Nakuru SACCOs, MFIs and lenders: seasonal and monthly loans, "
            "guarantors, M-Pesa built in. From KES 5,000/month."
        ),
        "h1": "Loan Management System for Lenders in Nakuru",
        "breadcrumb": "Nakuru",
        "faqs": [
            ("Is LendPoint available to lenders in Nakuru?",
             "Yes. LendPoint is cloud-based, so Nakuru lenders sign up online, and onboarding, training and "
             "support are done remotely."),
            ("Can LendPoint handle loans repaid after harvest?",
             "Yes. A single-payment (bullet) product can be timed to the expected repayment date, alongside "
             "monthly installment products for salaried borrowers."),
            ("Does LendPoint support guarantors for SACCO loans?",
             "Yes. Guarantors and collateral are recorded against each loan, and credit scores and loan "
             "limits control what each member can borrow."),
            ("How much does LendPoint cost?", _PRICE_ANSWER),
        ],
        "related": [
            ("home:loan_management_kenya", "Loan management system in Kenya"),
            ("home:sacco_loan_management", "SACCO loan management system"),
            ("post:sasra-reporting-requirements-saccos-kenya", "SASRA reporting requirements"),
            ("post:check-off-loans-kenya", "Check-off loans in Kenya"),
        ],
    },
    "loan_management_eldoret": {
        "location": True,
        "title": "Loan Management System in Eldoret | LendPoint",
        "description": (
            "Loan management software for Eldoret and North Rift SACCOs, MFIs and lenders: seasonal "
            "loans, check-off, M-Pesa built in. From KES 5,000/month."
        ),
        "h1": "Loan Management System for Lenders in Eldoret and the North Rift",
        "breadcrumb": "Eldoret",
        "faqs": [
            ("Is LendPoint available to lenders in Eldoret?",
             "Yes. LendPoint is cloud-based, so Eldoret lenders sign up online, and onboarding, training and "
             "support are done remotely."),
            ("Can LendPoint handle seasonal loans for farmers?",
             "Yes. Bullet loans can be timed to an expected repayment date, and installment products can be "
             "weekly, bi-weekly or monthly, with flat or reducing-balance interest."),
            ("Does LendPoint work for SACCOs in the North Rift?",
             "Yes, for the lending side: loan products, guarantors, approvals, M-Pesa disbursement and "
             "repayments, arrears and audit trails. LendPoint doesn't run savings, shares or dividends."),
            ("How much does LendPoint cost?", _PRICE_ANSWER),
        ],
        "related": [
            ("home:loan_management_kenya", "Loan management system in Kenya"),
            ("home:sacco_loan_management", "SACCO loan management system"),
            ("post:in-duplum-rule-kenya", "The in duplum rule in Kenya"),
            ("post:loan-collection-software-kenya", "Loan collection software"),
        ],
    },
    "loan_management_narok": {
        "location": True,
        "title": "Loan Management System in Narok | LendPoint",
        "description": (
            "Loan management software for Narok lenders and SACCOs: seasonal loans for farming, "
            "livestock and tourism, M-Pesa built in. From KES 5,000/month."
        ),
        "h1": "Loan Management System for Lenders in Narok",
        "breadcrumb": "Narok",
        "faqs": [
            ("Is LendPoint used by lenders in Narok?",
             "Yes. Copperhorn Capital runs its loans on LendPoint in Narok, and because LendPoint is "
             "cloud-based, onboarding, training and support are done remotely."),
            ("Can LendPoint handle seasonal loans for farmers and tourism businesses?",
             "Yes. Single-payment (bullet) loans can be timed to an expected repayment date, such as after "
             "harvest or the tourist season, alongside weekly or monthly installment products."),
            ("Can borrowers in rural areas repay without a smartphone?",
             "Yes. Borrowers can repay with M-Pesa and check balances over USSD on any phone."),
            ("How much does LendPoint cost?", _PRICE_ANSWER),
        ],
        "related": [
            ("home:loan_management_kenya", "Loan management system in Kenya"),
            ("home:microfinance_software", "Microfinance management system"),
            ("post:in-duplum-rule-kenya", "The in duplum rule in Kenya"),
            ("post:how-to-start-micro-lending-business-kenya", "How to start a micro lending business"),
        ],
    },
}

SOLUTION_PAGES.update(LOCATION_PAGES)


# ── Pages for lenders beyond Kenya ────────────────────────────────────────────
# "market": "africa" switches the shared template to USD pricing and drops the
# Kenya-only blocks. Kenyan pages above are untouched, so these add reach
# without diluting the Kenya pages. Only claim what works in each country:
# local currency, phone format and timezone (settings COUNTRIES), SMS,
# and mobile money set up per lender during onboarding.
_USD_PRICE_ANSWER = (
    "USD 39 a month (Starter) or USD 62 a month (Professional, multi-branch), plus a one-time "
    "USD 78 onboarding fee, with a 7-day free trial. Your loans and reports run in your own currency."
)
_MOMO_ANSWER = (
    "Yes. During onboarding we connect your MTN MoMo or Airtel Money collection account, so borrower "
    "repayments post to the right loan automatically. Bank and cash payments recorded by staff go to "
    "the same ledger."
)

INTL_PAGES = {
    "loan_management_software": {
        "market": "africa",
        "title": "Loan Management Software & System for Lenders | LendPoint",
        "description": "Cloud loan management software for microfinance lenders, SACCOs and digital lenders: schedules, mobile money, SMS reminders and accounting. Free trial.",
        "h1": "Loan Management Software for Microfinance Lenders, SACCOs and Digital Lenders",
        "breadcrumb": "Loan Management Software",
        "faqs": [
            (
                "What is loan management software?",
                "Loan management software (also called a loan management system, or LMS) runs a lender's loan book: "
                "loan products, applications and approvals, disbursement, repayment schedules, collections, "
                "penalties, accounting and reports. It replaces spreadsheets and keeps every loan's balance correct "
                "as payments arrive.",
            ),
            (
                "Is a loan management system the same as loan management software?",
                "Yes. The terms are used interchangeably. Some vendors split the market into a loan origination "
                "system (applications and approval) and a loan servicing or management system (everything after "
                "disbursement). LendPoint covers both in one system.",
            ),
            (
                "Which countries does LendPoint work in?",
                "LendPoint is built in Kenya and set up for lenders in Kenya, Uganda, Tanzania, Rwanda, Zambia, "
                "Botswana, Namibia, Malawi, Ghana, Nigeria, Cameroon, South Africa and Ethiopia, with each lender's own currency, phone format "
                "and time zone.",
            ),
            (
                "Does it work with mobile money?",
                "Yes. In Kenya, M-Pesa disbursement, Paybill matching and STK push are built in. Elsewhere, we "
                "connect your MTN MoMo or Airtel Money collection account during onboarding so repayments post to "
                "the right loan.",
            ),
            ("How much does LendPoint cost?", _USD_PRICE_ANSWER + " In Kenya: KES 5,000 or KES 8,000 a month."),
            (
                "Can I move my loans from Excel or another system?",
                "Yes. Existing borrowers and running loans are imported in bulk with their current balances, and "
                "our team helps you move your data during onboarding, done remotely.",
            ),
        ],
        "related": [
            ("home:loan_management_africa", "Loan management system for lenders in Africa"),
            ("home:loan_management_kenya", "Loan management system in Kenya"),
            ("home:loan_repayment_software", "Loan repayment software"),
            ("home:loan_tracking_software", "Loan tracking software"),
        ],
    },
    "loan_management_africa": {
        "market": "africa",
        "location": True,
        "title": "Loan Management System for Lenders in Africa | LendPoint",
        "description": "Loan management system for lenders in Uganda, Tanzania, Nigeria, Ghana, Zambia, Kenya and more: your currency, mobile money and SMS. From USD 39.",
        "h1": "Loan Management System for Lenders Across Africa",
        "breadcrumb": "Lenders in Africa",
        "faqs": [
            (
                "Is LendPoint only for Kenyan lenders?",
                "No. LendPoint is built in Kenya, where most of our clients are, and is set up for lenders in "
                "Uganda, Tanzania, Rwanda, Zambia, Botswana, Namibia, Malawi, Ghana, Nigeria, Cameroon, South Africa and Ethiopia too. Each "
                "lender works in its own currency, phone format and time zone.",
            ),
            ("Does LendPoint support MTN MoMo and Airtel Money?", _MOMO_ANSWER),
            (
                "Do you need an office in my country to support us?",
                "No. Onboarding, data migration, training and support are done remotely, the same way we serve "
                "lenders across Kenya.",
            ),
            (
                "Will LendPoint handle my country's lending rules?",
                "LendPoint gives you the records regulators ask for: a full repayment history per loan, an audit "
                "trail, arrears and a general ledger. Licensing, interest caps and reporting rules differ by country, "
                "so confirm current requirements with your regulator.",
            ),
            ("How much does it cost outside Kenya?", _USD_PRICE_ANSWER),
        ],
        "related": [
            ("home:loan_management_software", "Loan management software: features and how to choose"),
            ("home:loan_management_uganda", "Loan management system in Uganda"),
            ("home:loan_management_tanzania", "Loan management system in Tanzania"),
            ("home:loan_management_nigeria", "Loan management software in Nigeria"),
        ],
    },
}

_COUNTRIES = {
    "uganda": dict(
        name="Uganda",
        guide=("post:how-to-start-money-lending-business-uganda", "How to start a money lending business in Uganda: UMRA licence and the 2.8% cap"),
        title="Loan Management System in Uganda for Money Lenders | LendPoint",
        description="Loan management system for money lenders, MFIs and SACCOs in Uganda: loans in UGX, MTN MoMo and Airtel Money, SMS reminders, UMRA-ready records.",
        h1="Loan Management System for Money Lenders, MFIs and SACCOs in Uganda",
        faqs=[
            ("Does LendPoint work in Uganda shillings?",
             "Yes. Loans, schedules, receipts and reports run in UGX, with Ugandan phone numbers (+256) and "
             "Kampala time."),
            ("Does LendPoint support MTN MoMo and Airtel Money in Uganda?", _MOMO_ANSWER),
            ("Who regulates money lenders in Uganda?",
             "The Uganda Microfinance Regulatory Authority (UMRA) licenses and supervises money lenders, "
             "non-deposit-taking microfinance institutions and SACCOs under the Tier 4 Microfinance Institutions "
             "and Money Lenders Act, 2016. Confirm current requirements with UMRA."),
            ("Can LendPoint help with UMRA reporting?",
             "LendPoint keeps the records you report from: every loan's schedule and payments, arrears, an audit "
             "trail and a general ledger, all exportable."),
            ("How much does LendPoint cost in Uganda?", _USD_PRICE_ANSWER),
        ],
    ),
    "tanzania": dict(
        name="Tanzania",
        guide=("post:how-to-start-money-lending-business-tanzania", "How to start a money lending business in Tanzania: Tier 2 licence and digital lending rules"),
        title="Loan Management System in Tanzania | LendPoint",
        description="Loan management system for Tier 2 microfinance lenders and money lenders in Tanzania: loans in TZS, mobile money, SMS reminders. From USD 39.",
        h1="Loan Management System for Microfinance Lenders in Tanzania",
        faqs=[
            ("Does LendPoint work in Tanzanian shillings?",
             "Yes. Loans, schedules, receipts and reports run in TZS, with Tanzanian phone numbers (+255) and Dar es "
             "Salaam time."),
            ("Which mobile money services can borrowers use?",
             "During onboarding we connect the mobile money collection account your business uses, such as M-Pesa "
             "(Vodacom), Airtel Money or Mixx by Yas, so repayments post to the right loan automatically."),
            ("Who regulates microfinance lenders in Tanzania?",
             "The Bank of Tanzania licenses Tier 2 non-deposit-taking microfinance service providers, including "
             "credit companies, individual money lenders and digital lenders, under the Microfinance Act, 2018. "
             "Confirm current requirements with the Bank of Tanzania."),
            ("Can LendPoint be used for digital lending in Tanzania?",
             "Yes. LendPoint keeps the full application, approval, disbursement and repayment record for each loan, "
             "which digital lenders need under the Bank of Tanzania's 2024 guidance on digital lending."),
            ("How much does LendPoint cost in Tanzania?", _USD_PRICE_ANSWER),
        ],
    ),
    "rwanda": dict(
        name="Rwanda",
        guide=("post:start-lending-business-rwanda-bnr-rules", "Starting a lending business in Rwanda: BNR's licensing pause and capital rules"),
        title="Loan Management System in Rwanda | LendPoint",
        description="Loan management system for lenders, MFIs and SACCOs in Rwanda: loans in RWF, MTN MoMo and Airtel Money, SMS reminders, audit trails. From USD 39.",
        h1="Loan Management System for Lenders and SACCOs in Rwanda",
        faqs=[
            ("Does LendPoint work in Rwandan francs?",
             "Yes. Loans, schedules, receipts and reports run in RWF, with Rwandan phone numbers (+250) and Kigali "
             "time."),
            ("Does LendPoint support MTN MoMo and Airtel Money in Rwanda?", _MOMO_ANSWER),
            ("Who regulates lenders in Rwanda?",
             "The National Bank of Rwanda (BNR) licenses and supervises microfinance institutions, SACCOs and "
             "non-deposit-taking financial service providers. Its rules were updated in 2026, so confirm current "
             "requirements with the BNR."),
            ("Does LendPoint keep the records BNR inspections look at?",
             "Yes: each loan's schedule and payment history, arrears, staff actions in the audit trail, and a "
             "general ledger, all exportable."),
            ("How much does LendPoint cost in Rwanda?", _USD_PRICE_ANSWER),
        ],
    ),
    "zambia": dict(
        name="Zambia",
        guide=("post:how-to-start-money-lending-business-zambia", "How to start a money lending business in Zambia under the 2026 Act"),
        title="Loan Management System in Zambia | LendPoint",
        description="Loan management system for money lenders and microfinance in Zambia: loans in ZMW, mobile money and payroll collections, SMS reminders. From USD 39.",
        h1="Loan Management System for Money Lenders and Microfinance in Zambia",
        faqs=[
            ("Does LendPoint work in Zambian kwacha?",
             "Yes. Loans, schedules, receipts and reports run in ZMW, with Zambian phone numbers (+260) and Lusaka "
             "time."),
            ("Which mobile money services can borrowers use?",
             "During onboarding we connect the collection account your business uses, such as MTN MoMo, Airtel Money "
             "or Zamtel Kwacha, so repayments post to the right loan automatically."),
            ("Who regulates lenders in Zambia?",
             "The Bank of Zambia supervises microfinance institutions, and money lenders are licensed separately. "
             "Zambia's financial services law is being overhauled to bring non-bank and digital lenders under "
             "closer Bank of Zambia supervision, so confirm current requirements with the Bank of Zambia."),
            ("Can I import my existing loans?",
             "Yes. Borrowers and running loans are imported in bulk with their current balances during onboarding."),
            ("How much does LendPoint cost in Zambia?", _USD_PRICE_ANSWER),
        ],
    ),
    "nigeria": dict(
        name="Nigeria",
        guide=("post:how-to-start-money-lending-business-nigeria", "How to start a money lending business in Nigeria: state licence and FCCPC registration"),
        title="Loan Management Software in Nigeria | LendPoint",
        description="Loan management software for money lenders, digital lenders and cooperatives in Nigeria: loans in NGN, repayment tracking, SMS reminders. From USD 39.",
        h1="Loan Management Software for Lenders in Nigeria",
        faqs=[
            ("Does LendPoint work in naira?",
             "Yes. Loans, schedules, receipts and reports run in NGN, with Nigerian phone numbers (+234) and Lagos "
             "time."),
            ("How do borrowers repay?",
             "By bank transfer, card or wallet. During onboarding we connect your collection account so repayments "
             "post to the right loan automatically, and staff can record any other payment against the loan."),
            ("Do digital lenders in Nigeria need to register with the FCCPC?",
             "Yes. Under the FCCPC's Digital, Electronic, Online or Non-Traditional Consumer Lending Regulations, "
             "2025, digital lenders need FCCPC approval before operating. Money lenders may also need a state "
             "licence. Confirm current requirements with the regulators."),
            ("Does LendPoint help with fair-lending and data rules?",
             "LendPoint records every loan's terms, payments and staff actions, does not access borrowers' phone "
             "contacts, and limits each staff member to what their role needs."),
            ("How much does LendPoint cost in Nigeria?", _USD_PRICE_ANSWER),
        ],
    ),
    "ghana": dict(
        name="Ghana",
        guide=("post:how-to-start-money-lending-business-ghana", "How to start a money lending business in Ghana: Bank of Ghana licence and rules"),
        title="Loan Management System in Ghana | LendPoint",
        description="Loan management system for microfinance and money lenders in Ghana: loans in GHS, MTN MoMo collection, SMS reminders, audit-ready records. From USD 39.",
        h1="Loan Management System for Microfinance and Money Lenders in Ghana",
        faqs=[
            ("Does LendPoint work in Ghana cedis?",
             "Yes. Loans, schedules, receipts and reports run in GHS, with Ghanaian phone numbers (+233) and Accra "
             "time."),
            ("Does LendPoint support MTN MoMo in Ghana?",
             "Yes. During onboarding we connect your MTN MoMo, Telecel Cash or AT Money collection account, so "
             "borrower repayments post to the right loan automatically."),
            ("Who regulates lenders in Ghana?",
             "The Bank of Ghana licenses microfinance institutions, money lenders and, since its 2025 directive, "
             "digital credit services providers. Lending terms are governed by the Borrowers and Lenders Act, 2020 "
             "(Act 1052). Confirm current requirements with the Bank of Ghana."),
            ("Does LendPoint keep records for Bank of Ghana returns?",
             "Yes: every loan's schedule and payments, arrears, an audit trail of staff actions and a general ledger, "
             "all exportable."),
            ("How much does LendPoint cost in Ghana?", _USD_PRICE_ANSWER),
        ],
    ),
}

_MORE_COUNTRIES = {
    "botswana": dict(
        name="Botswana",
        guide=("post:how-to-start-micro-lending-business-botswana", "How to start a micro lending business in Botswana: NBFIRA licence and rules"),
        title="Loan Management System in Botswana | LendPoint",
        description="Loan management system for micro lenders in Botswana: loans in pula, payroll and mobile money collections, NBFIRA-ready schedules. From USD 39.",
        h1="Loan Management System for Micro Lenders in Botswana",
        faqs=[
            ("Does LendPoint work in Botswana pula?",
             "Yes. Loans, schedules, receipts and reports run in BWP, with Botswana's 8-digit mobile numbers (+267) "
             "and Gaborone time."),
            ("Can LendPoint produce the repayment schedule NBFIRA requires?",
             "Yes. Every loan gets a full repayment schedule on approval, showing each installment's principal, "
             "interest, fees and due date, which you can share with the borrower before they sign."),
            ("Who regulates micro lenders in Botswana?",
             "The Non-Bank Financial Institutions Regulatory Authority (NBFIRA) licenses and supervises micro lenders "
             "under the NBFIRA Act and the Micro Lending Regulations. Confirm current requirements with NBFIRA."),
            ("Does LendPoint handle payroll-deduction loans?",
             "Yes. Employer deductions are recorded against each borrower's loan, and mobile money and bank "
             "payments go to the same ledger."),
            ("How much does LendPoint cost in Botswana?", _USD_PRICE_ANSWER),
        ],
    ),
    "south_africa": dict(
        name="South Africa",
        guide=("post:how-to-start-micro-lending-business-south-africa", "How to start a micro lending business in South Africa: NCR registration and interest caps"),
        url="south-africa",
        title="Loan Management Software in South Africa | LendPoint",
        description="Loan management software for micro lenders and NCR-registered credit providers in South Africa: loans in rand, collections, SMS. From USD 39.",
        h1="Loan Management Software for Micro Lenders in South Africa",
        faqs=[
            ("Does LendPoint work in rand?",
             "Yes. Loans, schedules, receipts and reports run in ZAR, with South African mobile numbers (+27) and "
             "Johannesburg time."),
            ("Who regulates credit providers in South Africa?",
             "The National Credit Regulator (NCR) registers credit providers under the National Credit Act, 2005, "
             "which also caps interest rates and fees by type of credit. Confirm current limits with the NCR."),
            ("Can LendPoint keep my charges within National Credit Act limits?",
             "LendPoint lets you set the interest rate, fees and a penalty cap on each loan product, and records every "
             "charge in the audit trail. You set the product limits to match the caps for that type of credit."),
            ("How are repayments recorded?",
             "Debit order, EFT and cash collections are recorded against each loan, and we connect your collection "
             "account during onboarding where your bank or collection partner allows it."),
            ("How much does LendPoint cost in South Africa?", _USD_PRICE_ANSWER),
        ],
    ),
    "cameroon": dict(
        name="Cameroon",
        guide=("post:how-to-start-microfinance-cameroon", "How to start a microfinance business in Cameroon: EMF categories and approval"),
        title="Loan Management System in Cameroon | LendPoint",
        description="Loan management system for microfinance in Cameroon: loans in FCFA, MTN MoMo and Orange Money collection, SMS reminders, COBAC-ready records.",
        h1="Loan Management System for Microfinance in Cameroon",
        faqs=[
            ("Does LendPoint work in CFA francs?",
             "Yes. Loans, schedules, receipts and reports run in XAF (FCFA), with Cameroonian mobile numbers (+237) "
             "and Douala time."),
            ("Does LendPoint support MTN MoMo and Orange Money?",
             "Yes. During onboarding we connect your MTN Mobile Money or Orange Money collection account, so borrower "
             "repayments post to the right loan automatically."),
            ("Who regulates microfinance in Cameroon?",
             "Microfinance establishments (EMF) operate under the CEMAC microfinance regulation supervised by COBAC, "
             "and are approved by the Ministry of Finance after COBAC's opinion. Confirm current requirements with "
             "the Ministry of Finance and COBAC."),
            ("Is LendPoint available in French?",
             "LendPoint's interface and borrower messages are in English today. Talk to us if your team works in "
             "French."),
            ("How much does LendPoint cost in Cameroon?", _USD_PRICE_ANSWER),
        ],
    ),
    "malawi": dict(
        name="Malawi",
        guide=("post:how-to-start-money-lending-business-malawi", "How to start a money lending business in Malawi: Reserve Bank licence"),
        title="Loan Management System in Malawi | LendPoint",
        description="Loan management system for microfinance lenders in Malawi: loans in kwacha, Airtel Money and TNM Mpamba collection, SMS reminders. From USD 39.",
        h1="Loan Management System for Microfinance Lenders in Malawi",
        faqs=[
            ("Does LendPoint work in Malawi kwacha?",
             "Yes. Loans, schedules, receipts and reports run in MWK, with Malawian mobile numbers (+265) and "
             "Blantyre time."),
            ("Does LendPoint support Airtel Money and TNM Mpamba?",
             "Yes. During onboarding we connect your Airtel Money or TNM Mpamba collection account, so borrower "
             "repayments post to the right loan automatically."),
            ("Who regulates microfinance lenders in Malawi?",
             "The Reserve Bank of Malawi, through the Registrar of Financial Institutions, licenses and supervises "
             "microfinance institutions under the Financial Services Act and the Microfinance Act, 2010. Confirm "
             "current requirements with the Reserve Bank of Malawi."),
            ("Can I import my existing loans?",
             "Yes. Borrowers and running loans are imported in bulk with their current balances during onboarding."),
            ("How much does LendPoint cost in Malawi?", _USD_PRICE_ANSWER),
        ],
    ),
    "ethiopia": dict(
        name="Ethiopia",
        guide=("post:how-to-start-microfinance-ethiopia", "How to start a microfinance business in Ethiopia: NBE licence and data rules"),
        title="Loan Management System in Ethiopia | LendPoint",
        description="Loan management system for microfinance institutions in Ethiopia: loans in birr, telebirr and mobile money collection, SMS reminders. From USD 39.",
        h1="Loan Management System for Microfinance Institutions in Ethiopia",
        faqs=[
            ("Does LendPoint work in Ethiopian birr?",
             "Yes. Loans, schedules, receipts and reports run in ETB, with Ethiopian mobile numbers (+251) and Addis "
             "Ababa time."),
            ("Which mobile money services can borrowers use?",
             "During onboarding we connect the collection account your institution uses, such as telebirr or M-Pesa "
             "Ethiopia, so repayments post to the right loan automatically."),
            ("Who regulates microfinance institutions in Ethiopia?",
             "The National Bank of Ethiopia licenses and supervises microfinance institutions under the Microfinance "
             "Business Proclamation. Rules for digital credit are being developed, so confirm current requirements "
             "with the National Bank of Ethiopia."),
            ("Is LendPoint available in Amharic?",
             "LendPoint's interface and borrower messages are in English today. Talk to us if your team needs "
             "Amharic."),
            ("How much does LendPoint cost in Ethiopia?", _USD_PRICE_ANSWER),
        ],
    ),
    "namibia": dict(
        name="Namibia",
        guide=("post:how-to-start-micro-lending-business-namibia", "How to start a microlending business in Namibia: NAMFISA registration"),
        title="Loan Management System in Namibia | Microlenders | LendPoint",
        description="Loan management system for NAMFISA-registered microlenders in Namibia: loans in NAD, payroll and bank collections, SMS reminders. From USD 39.",
        h1="Loan Management System for Microlenders in Namibia",
        faqs=[
            ("Does LendPoint work in Namibian dollars?",
             "Yes. Loans, schedules, receipts and reports run in NAD, with Namibian mobile numbers (+264) and Windhoek "
             "time."),
            ("Who regulates microlenders in Namibia?",
             "NAMFISA registers and supervises microlenders under the Microlending Act, 2018, and registration is "
             "renewed every year. Confirm current requirements with NAMFISA."),
            ("Can LendPoint limit penalty interest after default?",
             "Yes. Each product's penalty rule has a cap and a maximum number of charges, so you can set penalties to "
             "stop within the period the regulations allow."),
            ("Does LendPoint handle payroll-deduction loans?",
             "Yes. Employer deductions are recorded against each borrower's loan, and bank and cash payments go to the "
             "same ledger."),
            ("How much does LendPoint cost in Namibia?", _USD_PRICE_ANSWER),
        ],
    ),
    "zimbabwe": dict(
        name="Zimbabwe",
        guide=("post:how-to-start-microfinance-zimbabwe", "How to start a microfinance business in Zimbabwe: RBZ credit-only licence"),
        title="Loan Management System in Zimbabwe | LendPoint",
        description=("Loan management system for credit-only microfinance institutions in Zimbabwe: loans in US dollars, "
                     "EcoCash and payroll collections, SMS reminders and RBZ-ready records. From USD 39."),
        h1="Loan Management System for Microfinance Institutions in Zimbabwe",
        faqs=[
            ("Does LendPoint work in US dollars for Zimbabwe?",
             "Yes. Zimbabwean lenders run loans, schedules, receipts and reports in US dollars, with Zimbabwean mobile "
             "numbers (+263) and Harare time."),
            ("Does LendPoint support EcoCash?",
             "Yes. During onboarding we connect your EcoCash or other mobile money collection account, so borrower "
             "repayments post to the right loan automatically. Payroll deductions and bank payments go to the same ledger."),
            ("Who regulates microfinance lenders in Zimbabwe?",
             "The Reserve Bank of Zimbabwe licenses credit-only microfinance institutions under the Microfinance Act, "
             "through the Registrar of Microfinance Institutions. Confirm current requirements with the Reserve Bank."),
            ("Can LendPoint handle payroll-deduction loans?",
             "Yes. Employer deductions are recorded against each borrower's loan, so one payroll remittance clears many "
             "installments."),
            ("How much does LendPoint cost in Zimbabwe?", _USD_PRICE_ANSWER),
        ],
    ),
    "lesotho": dict(
        name="Lesotho",
        guide=("post:how-to-start-money-lending-business-lesotho", "How to start a money lending business in Lesotho: Central Bank licence"),
        title="Loan Management System in Lesotho | LendPoint",
        description=("Loan management system for money lenders and microfinance institutions in Lesotho: loans in maloti, "
                     "M-Pesa and EcoCash collection, SMS reminders and audit-ready records. From USD 39."),
        h1="Loan Management System for Money Lenders in Lesotho",
        faqs=[
            ("Does LendPoint work in maloti?",
             "Yes. Loans, schedules, receipts and reports run in LSL, with Lesotho mobile numbers (+266) and Maseru time."),
            ("Does LendPoint support M-Pesa and EcoCash in Lesotho?",
             "Yes. During onboarding we connect your M-Pesa or EcoCash collection account, so borrower repayments post "
             "to the right loan automatically."),
            ("Who regulates money lenders in Lesotho?",
             "The Central Bank of Lesotho licenses money lenders, whose licences are renewed every year, and credit-only "
             "microfinance institutions under its 2014 regulations. Confirm current requirements with the Central Bank."),
            ("Can I import my existing loans?",
             "Yes. Borrowers and running loans are imported in bulk with their current balances during onboarding."),
            ("How much does LendPoint cost in Lesotho?", _USD_PRICE_ANSWER),
        ],
    ),
    "sierra_leone": dict(
        name="Sierra Leone",
        url="sierra-leone",
        guide=("post:how-to-start-microfinance-sierra-leone", "How to start a microfinance business in Sierra Leone: Bank of Sierra Leone rules"),
        title="Loan Management System in Sierra Leone | LendPoint",
        description=("Loan management system for credit-only microfinance institutions in Sierra Leone: loans in leones, "
                     "Orange Money and Africell Money collection, SMS reminders and audit trails. From USD 39."),
        h1="Loan Management System for Microfinance in Sierra Leone",
        faqs=[
            ("Does LendPoint work in leones?",
             "Yes. Loans, schedules, receipts and reports run in SLE, with Sierra Leone mobile numbers (+232) and "
             "Freetown time."),
            ("Does LendPoint support Orange Money and Africell Money?",
             "Yes. During onboarding we connect your Orange Money or Africell Money collection account, so borrower "
             "repayments post to the right loan automatically."),
            ("Who regulates microfinance lenders in Sierra Leone?",
             "The Bank of Sierra Leone licenses and supervises credit-only microfinance institutions under the Other "
             "Financial Services Act, 2001 and its guidelines. Confirm current requirements with the Bank."),
            ("Does LendPoint help with monthly reporting?",
             "LendPoint keeps the figures your returns draw on, such as active borrowers, the loan book, arrears and "
             "repayments, with an audit trail and a general ledger, all exportable."),
            ("How much does LendPoint cost in Sierra Leone?", _USD_PRICE_ANSWER),
        ],
    ),
}
_COUNTRIES.update(_MORE_COUNTRIES)

for _key, _c in _COUNTRIES.items():
    INTL_PAGES[f"loan_management_{_key}"] = {
        "market": "africa",
        "location": True,
        "title": _c["title"],
        "description": _c["description"],
        "h1": _c["h1"],
        "breadcrumb": f"Lenders in {_c['name']}",
        "faqs": _c["faqs"],
        "related": ([_c["guide"]] if _c.get("guide") else []) + [
            ("home:loan_management_africa", "LendPoint for lenders across Africa"),
            ("home:loan_management_software", "Loan management software: features and how to choose"),
            ("home:loan_repayment_software", "Repayment schedules, reminders and penalties"),
            ("home:loan_tracking_software", "Collection sheets and loan tracking"),
        ],
    }

SOLUTION_PAGES.update(INTL_PAGES)
