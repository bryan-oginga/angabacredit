"""The /resources/ hub: every lending guide on the site, grouped by topic and
country, so readers (and search engines) can find related guides from one page.

Posts are listed by slug and shown with their live title; unpublished or
missing slugs are skipped. Published posts not placed in a section appear
under "More guides" automatically, so new posts are never left off.
"""

# (country, guide post slug or None, country page url name or None)
COUNTRIES = [
    ("Kenya", "how-to-start-micro-lending-business-kenya", "home:loan_management_kenya"),
    ("Uganda", "how-to-start-money-lending-business-uganda", "home:loan_management_uganda"),
    ("Tanzania", "how-to-start-money-lending-business-tanzania", "home:loan_management_tanzania"),
    ("Rwanda", "start-lending-business-rwanda-bnr-rules", "home:loan_management_rwanda"),
    ("Nigeria", "how-to-start-money-lending-business-nigeria", "home:loan_management_nigeria"),
    ("Ghana", "how-to-start-money-lending-business-ghana", "home:loan_management_ghana"),
    ("Zambia", "how-to-start-money-lending-business-zambia", "home:loan_management_zambia"),
    ("Malawi", "how-to-start-money-lending-business-malawi", "home:loan_management_malawi"),
    ("Botswana", "how-to-start-micro-lending-business-botswana", "home:loan_management_botswana"),
    ("South Africa", "how-to-start-micro-lending-business-south-africa", "home:loan_management_south_africa"),
    ("Namibia", "how-to-start-micro-lending-business-namibia", "home:loan_management_namibia"),
    ("Zimbabwe", "how-to-start-microfinance-zimbabwe", "home:loan_management_zimbabwe"),
    ("Lesotho", "how-to-start-money-lending-business-lesotho", "home:loan_management_lesotho"),
    ("Sierra Leone", "how-to-start-microfinance-sierra-leone", "home:loan_management_sierra_leone"),
    ("Ethiopia", "how-to-start-microfinance-ethiopia", "home:loan_management_ethiopia"),
    ("Cameroon", "how-to-start-microfinance-cameroon", "home:loan_management_cameroon"),
]

# Each item is "post:<slug>" or ("home:<url name>", "label").
SECTIONS = [
    {
        "heading": "Choosing loan management software",
        "intro": "What a loan management system does, how to compare systems, and what they cost.",
        "items": [
            "post:what-is-a-loan-management-system",
            "post:loan-management-system-vs-loan-origination-system",
            "post:how-to-choose-loan-management-software",
            "post:loan-management-software-kenya-features-checklist",
            "post:loan-management-software-cost-kenya",
            "post:best-loan-management-systems-in-kenya-2026-guide-why-lendpoint-leads-the-pack",
            "post:best-loan-management-software-africa",
            "post:best-microfinance-software-kenya",
            "post:micro-loan-software-kenya",
            "post:loan-management-system-in-kenya-complete-guide-for-saccos-mfis-2026",
            "post:migrate-loans-from-excel-to-loan-software",
            ("home:loan_management_software", "Loan management software: features and how to choose"),
        ],
    },
    {
        "heading": "Lending rules in Kenya",
        "intro": "CBK's 2026 rules for lenders that don't take deposits, plus SASRA, CRB and data protection.",
        "items": [
            "post:cbk-digital-credit-provider-licence-kenya",
            "post:cbk-licence-vs-registration-kenya",
            "post:loan-agreement-checklist-kenya",
            "post:kyc-checklist-lenders-kenya",
            "post:debt-collection-rules-lenders-kenya",
            "post:in-duplum-rule-kenya",
            "post:crb-reporting-lenders-kenya",
            "post:data-protection-act-lenders-kenya",
            "post:sasra-reporting-requirements-saccos-kenya",
            "post:check-off-loans-kenya",
        ],
    },
    {
        "heading": "Running your loan book",
        "intro": "Interest, arrears, collections and M-Pesa, with worked examples.",
        "items": [
            "post:flat-rate-vs-reducing-balance-interest-kenya",
            "post:loan-arrears-management-kenya-penalties-grace-periods",
            "post:portfolio-at-risk-par-explained",
            "post:loan-loss-provisioning-lenders-kenya",
            "post:how-to-reduce-loan-defaults",
            "post:collateral-vs-guarantor-lenders",
            "post:staff-loan-management-employers-kenya",
            "post:best-loan-management-system-in-kenya-scale-your-lending-business-with-lendpoint",
            "post:automate-mpesa-loan-repayments-kenya",
            "post:loan-collection-software-kenya",
            "post:lending-glossary-kenya",
            ("home:loan_repayment_software", "Loan repayment software: schedules, reminders and penalties"),
            ("home:loan_tracking_software", "Loan tracking software: collection sheets and live balances"),
        ],
    },
    {
        "heading": "Country rules in depth",
        "intro": "Follow-up guides on the rules and practices that matter most in each country.",
        "items": [
            "post:money-lenders-interest-rate-cap-uganda",
            "post:money-lending-licence-cost-uganda",
            "post:ghana-digital-credit-services-provider-licence",
            "post:best-loan-management-software-uganda",
            "post:zambia-banking-financial-services-act-2026-money-lenders",
            "post:ncr-registration-credit-provider-south-africa",
            "post:airtel-money-tnm-mpamba-loan-repayments-malawi",
        ],
    },
    {
        "heading": "Comparisons",
        "intro": "LendPoint compared with other systems Kenyan lenders consider, including where they are stronger.",
        "items": [
            "post:lendpoint-vs-loantabs",
            "post:lendpoint-vs-loansoft",
            "post:lendpoint-vs-fibo360",
            "post:lendpoint-vs-presta",
            "post:lendpoint-vs-tunza",
            "post:loandisk-alternative-kenya",
        ],
    },
]
