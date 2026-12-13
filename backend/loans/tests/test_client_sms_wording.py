"""Client-facing loan SMS: first installment date on disbursement, contact phone for guarantors."""
from datetime import date
from decimal import Decimal

from django.template.loader import render_to_string

from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.tasks.disbursement_notification import _first_installment
from loans.tests.test_accounting import _LoanFixture


class FirstInstallmentTests(_LoanFixture):

    def _loan_with(self, *dues):
        loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("7000"),
        )
        for n, (d, amt) in enumerate(dues, start=1):
            LoanRepaymentSchedule.objects.create(loan=loan, installment_number=n, due_date=d, amount_due=Decimal(amt))
        return loan

    def test_multi_installment_gives_first_date_with_weekday(self):
        loan = self._loan_with((date(2026, 12, 21), "2100"), (date(2026, 12, 14), "2100"), (date(2026, 12, 28), "2100"))
        self.assertEqual(_first_installment(loan), {"first_due_date": "Mon 14 Dec 2026", "first_installment": "2,100.0"})

    def test_single_installment_keeps_old_wording(self):
        loan = self._loan_with((date(2026, 12, 14), "8400"))
        self.assertEqual(_first_installment(loan), {})

    def test_sms_text(self):
        base = {"member_name": "Mariyam", "currency": "KES", "principal_amount": "7,000.0", "disbursed_amount": "7,000.0",
                "loan_ref": "LN26005", "total_repayment": "8,400.0", "due_date": "11 Jan 2027", "brand_signature": "by X Team"}
        multi = render_to_string("tenants/sms/loan_disbursement.txt",
                                 {**base, "first_due_date": "Mon 14 Dec 2026", "first_installment": "2,100.0"})
        self.assertIn("First installment of KES 2,100.0 is due on Mon 14 Dec 2026", multi)
        self.assertNotIn("11 Jan 2027", multi)
        single = render_to_string("tenants/sms/loan_disbursement.txt", base)
        self.assertIn("Due Date: 11 Jan 2027", single)


class GuarantorSmsTests(_LoanFixture):

    def test_contact_phone_shown_when_set(self):
        ctx = {"guarantor_name": "Samwel", "member_name": "Mariyam", "currency": "KES", "principal_amount": "7,000.0",
               "loan_ref": "LN26005", "brand_signature": "by X Team"}
        self.assertIn("please contact us on 0712345678. by X Team",
                      render_to_string("tenants/sms/loan_guarantor_notice.txt", {**ctx, "contact_phone": "0712345678"}))
        self.assertIn("please contact us. by X Team",
                      render_to_string("tenants/sms/loan_guarantor_notice.txt", {**ctx, "contact_phone": ""}))
