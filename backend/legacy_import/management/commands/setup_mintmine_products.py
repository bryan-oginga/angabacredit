"""
Set up Mint Mine Finance's five loan products (demo and onboarding) in a tenant:
logbook, title deed, payslip (check-off), school fees and electronics, with
their fees, fee placement, penalty rules, collateral
rule and custom fields. Safe to re-run: products are
matched by name and updated; their penalty rules are replaced.

    python manage.py setup_mintmine_products --schema jomoaa

Terms follow what Mint Mine runs on Loandisk where we know it (logbook,
school fees, electronics — from their trial account) and common Kenyan
practice for the other two. Every figure is editable afterwards under Loan
Products.
"""
from decimal import Decimal as D

from django.core.management.base import BaseCommand
from django.db import transaction
from django_tenants.utils import schema_context

PRODUCTS = [
    {
        "name": "Logbook Loan",
        "template": "logbook",
        "description": "Secured on the borrower's vehicle logbook. Reducing balance, monthly installments; "
                       "processing fee due on the release date; the vehicle is recorded as collateral.",
        "interest_method": "reducing_equal_installment", "interest_rate_period": "month",
        "interest_rate": D("5"), "min_interest_rate": D("3"), "max_interest_rate": D("8"),
        "repayment_cycle": "monthly", "term_unit": "months", "loan_duration": 6, "min_term": 1, "max_term": 24,
        "min_amount": D("50000"), "max_amount": D("3000000"),
        "processing_fee_rate": D("2"), "deduct_processing_fee": False, "fee_placement": "release_date",
        "penalties": [dict(name="Late penalty 5% (3-day grace)", kind="late", basis="installment_pi",
                           rate=D("5"), grace_days=3, frequency="once")],
    },
    {
        "name": "Title Deed Loan",
        "template": "title_deed",
        "description": "Secured on a land title deed held at the branch. Reducing balance, monthly.",
        "interest_method": "reducing_equal_installment", "interest_rate_period": "month",
        "interest_rate": D("4"), "min_interest_rate": D("3"), "max_interest_rate": D("6"),
        "repayment_cycle": "monthly", "term_unit": "months", "loan_duration": 12, "min_term": 3, "max_term": 36,
        "min_amount": D("100000"), "max_amount": D("10000000"),
        "processing_fee_rate": D("3"), "deduct_processing_fee": True, "fee_placement": "spread",
        "penalties": [dict(name="Late penalty 5% (5-day grace)", kind="late", basis="installment_pi",
                           rate=D("5"), grace_days=5, frequency="once"),
                      dict(name="After maturity 2% a month", kind="after_maturity", basis="overdue_pi",
                           rate=D("2"), grace_days=0, frequency="monthly", max_times=6)],
    },
    {
        "name": "Payslip Loan",
        "template": "payslip",
        "description": "For salaried borrowers, repaid by employer check-off. Reducing balance, monthly.",
        "interest_method": "reducing_equal_installment", "interest_rate_period": "month",
        "interest_rate": D("3.5"), "min_interest_rate": D("2.5"), "max_interest_rate": D("5"),
        "repayment_cycle": "monthly", "term_unit": "months", "loan_duration": 12, "min_term": 1, "max_term": 36,
        "min_amount": D("10000"), "max_amount": D("1000000"),
        "processing_fee_rate": D("2"), "deduct_processing_fee": True, "fee_placement": "spread",
        # Grace long enough for the employer's pay day and remittance to land.
        "penalties": [dict(name="Late penalty 2% (12-day grace)", kind="late", basis="installment_pi",
                           rate=D("2"), grace_days=12, frequency="once")],
    },
    {
        "name": "School Fees Loan",
        "template": "school_fees",
        "description": "Short loan for school fees. Flat rate, monthly; processing fee spread over the installments.",
        "interest_method": "flat", "interest_rate_period": "month",
        "interest_rate": D("4"), "min_interest_rate": D("3"), "max_interest_rate": D("5"),
        "repayment_cycle": "monthly", "term_unit": "months", "loan_duration": 3, "min_term": 1, "max_term": 12,
        "min_amount": D("10000"), "max_amount": D("500000"),
        "processing_fee_rate": D("1.5"), "deduct_processing_fee": False, "fee_placement": "spread",
        "penalties": [dict(name="Late fee KES 500 per installment", kind="late", basis="fixed",
                           amount=D("500"), grace_days=3, frequency="once")],
    },
    {
        "name": "Electronics Loan",
        "template": "electronics",
        "description": "Phones, TVs and appliances. Flat rate, weekly installments; the item is recorded as collateral.",
        "interest_method": "flat", "interest_rate_period": "week",
        "interest_rate": D("1"), "min_interest_rate": D("0.5"), "max_interest_rate": D("2"),
        "repayment_cycle": "weekly", "term_unit": "weeks", "loan_duration": 12, "min_term": 4, "max_term": 52,
        "min_amount": D("5000"), "max_amount": D("300000"),
        "processing_fee_rate": None, "deduct_processing_fee": True, "fee_placement": "spread",
        "penalties": [dict(name="After maturity 1% (once)", kind="after_maturity", basis="overdue_pi",
                           rate=D("1"), grace_days=0, frequency="once")],
    },
]


class Command(BaseCommand):
    help = "Create / update Mint Mine Finance's loan products and their penalty rules in one tenant."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)

    def handle(self, *args, **opts):
        with schema_context(opts["schema"]):
            from loans.models import LoanProduct, PenaltyRule
            from settings.models.financial_settings import FinancialSettings
            with transaction.atomic():
                # Fee switches are the lender's call (Settings → Financial): the
                # products' processing fee only applies once they turn it on.
                fs = FinancialSettings.objects.first()
                if fs is None or not fs.processing_fee_enabled:
                    self.stdout.write("  note: processing fees are off (Settings → Financial), so the "
                                      "products' processing fee won't be charged until the lender turns them on")
                for spec in PRODUCTS:
                    spec = dict(spec)
                    penalties = spec.pop("penalties")
                    template = spec.pop("template")
                    defaults = {
                        **spec,
                        "loan_type": LoanProduct.LoanType.INSTALLMENT,
                        "installment_frequency": 7 if spec["repayment_cycle"] == "weekly" else 30,
                        "minimum_credit_score": 0,
                        "legal_fee_rate": D("0"),
                        "processing_fee": D("0"),
                        "deduct_legal_fee": True,
                        "deduct_interest": False,
                        "disbursement_type": LoanProduct.DisbursementType.NET,
                        "is_active": True,
                    }
                    product = LoanProduct.objects.filter(name__iexact=spec["name"]).first()
                    created = product is None
                    product = product or LoanProduct()
                    for k, v in defaults.items():
                        setattr(product, k, v)
                    product.save()
                    PenaltyRule.objects.filter(product=product).delete()
                    for p in penalties:
                        PenaltyRule.objects.create(product=product, **p)
                    # Collateral rule + the product's own fields (school, employer, logbook…).
                    from loans.services.custom_fields import apply_template
                    fields = apply_template(product, template)
                    self.stdout.write(f"  {'created' if created else 'updated'} {product.name}: "
                                      f"{product.installments} installments, {len(penalties)} penalty rule(s), "
                                      f"collateral: {product.collateral_type or 'none'}, {len(fields)} custom field(s)")
        self.stdout.write(self.style.SUCCESS(f"Mint Mine products ready in {opts['schema']}."))
