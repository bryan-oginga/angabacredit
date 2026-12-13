"""
Employer check-off: deduction schedules, remittances (bank and M-Pesa) split
across borrowers, the monthly reconciliation, and the one-third rule.
"""
from datetime import date, datetime
from decimal import Decimal as D
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.utils import timezone

from insights.tests import _MigratedTenantTestCase
from loans.models import LoanApplication, LoanProduct, LoanRepaymentSchedule
from loans.services import checkoff as svc

NOV = date(2026, 11, 1)


class _Fixture(_MigratedTenantTestCase):

    def setUp(self):
        from members.models import Employer, Member
        from tenant_accounts.models.tenant_user import TenantUser
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Chk", last_name="Admin", phone_number="+254700000050",
            email="chk.admin@example.com", password="TestPass123!")
        self.employer = Employer.objects.create(name="Kenya Power", code="EMP-KPLC")
        self.other = Employer.objects.create(name="Other Ltd", code="EMP-OTH")
        self.members = []
        for i, (first, emp) in enumerate([("Achieng", self.employer), ("Kiprono", self.employer),
                                          ("Wanjiku", self.other)]):
            m = Member.objects.create(
                tenant_user=TenantUser.objects.create_member(first_name=first, last_name="Test",
                                                             phone_number=f"+25470000005{i + 1}"),
                credit_score=90, loan_limit=D("2000000"), is_activated=True, employer=emp,
                payroll_number=f"P-{i + 1:03d}")
            self.members.append(m)
        self.product = LoanProduct.objects.create(
            name="Payslip Loan", interest_rate=D("3.5"), loan_duration=12, installment_frequency=30,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=D("1000000"), min_amount=D("1000"),
            minimum_credit_score=0, legal_fee_rate=D("0"), processing_fee=D("0"), checkoff=True,
            repayment_cycle="monthly", term_unit="months", interest_method="reducing_equal_installment",
            interest_rate_period="month")

    def loan(self, member, rows, ref):
        released = timezone.make_aware(datetime(2026, 9, 25, 12))
        loan = LoanApplication(application_ref=ref, applicant=member, loan_product=self.product,
                               principal_amount=D("30000"), interest_rate=D("3.5"), loan_status="Active",
                               approval_date=released, disbursement_date=released,
                               outstanding_balance=sum(a for _, a in rows))
        loan.save(skip_conflict_check=True)
        for n, (due, amount) in enumerate(rows, start=1):
            LoanRepaymentSchedule.objects.create(loan=loan, installment_number=n, due_date=due, amount_due=amount,
                                                 principal_due=amount - D("1000"), interest_due=D("1000"), fee_due=D("0"))
        return loan


class CheckoffTests(_Fixture):

    def setUp(self):
        super().setUp()
        # Achieng: October unpaid (5,000 arrears) + November 10,000. Kiprono: November 10,000.
        self.a = self.loan(self.members[0], [(date(2026, 10, 25), D("5000")), (date(2026, 11, 25), D("10000")),
                                             (date(2026, 12, 25), D("10000"))], "CHK001")
        self.b = self.loan(self.members[1], [(date(2026, 11, 25), D("10000")), (date(2026, 12, 25), D("10000"))],
                           "CHK002")
        self.c = self.loan(self.members[2], [(date(2026, 11, 25), D("8000"))], "CHK003")   # other employer

    def test_deduction_schedule(self):
        s = svc.deduction_schedule(self.employer, NOV)
        self.assertEqual([(l["loan_ref"], l["arrears"], l["this_month"], l["expected"]) for l in s["lines"]],
                         [("CHK001", "5000.00", "10000.00", "15000.00"), ("CHK002", "0.00", "10000.00", "10000.00")])
        self.assertEqual(s["total_expected"], "25000.00")

    def test_bank_remittance_split_and_reconciliation(self):
        r = svc.record_remittance(self.employer, NOV, "22000", date(2026, 11, 28), "bank", "FT123")
        p = svc.proposal(r)
        self.assertEqual([l["suggested"] for l in p["lines"]], ["15000.00", "7000.00"])
        svc.allocate(r, [{"loan": l["loan_id"], "amount": l["suggested"]} for l in p["lines"]])
        self.a.refresh_from_db(); self.b.refresh_from_db()
        self.assertEqual(self.a.outstanding_balance, D("10000.00"))
        self.assertEqual(self.b.outstanding_balance, D("13000.00"))
        rec = svc.reconciliation(self.employer, NOV)
        self.assertEqual((rec["received"], rec["allocated"], rec["unallocated"], rec["short_total"]),
                         ("22000.00", "22000.00", "0.00", "3000.00"))
        self.assertEqual({l["loan_ref"]: l["short"] for l in rec["lines"]}, {"CHK001": "0.00", "CHK002": "3000.00"})
        from finance.models.general_ledger import GeneralLedger
        self.assertIn("Check-off Kenya Power Nov 2026 via BANK",
                      GeneralLedger.objects.get(loan_application=self.b).description)

    def test_refuses_too_much_and_other_employers_loans(self):
        r = svc.record_remittance(self.employer, NOV, "5000", date(2026, 11, 28), "cash")
        with self.assertRaises(ValidationError):
            svc.allocate(r, [{"loan": self.a.pk, "amount": "6000"}])
        with self.assertRaises(ValidationError):
            svc.allocate(r, [{"loan": self.c.pk, "amount": "1000"}])
        with self.assertRaises(ValidationError):
            svc.record_remittance(self.employer, NOV, "5000", date(2026, 11, 28), "mpesa")

    def test_mpesa_remittance_from_the_paybill(self):
        from finance.models.reconciliation import SuspenseItem
        item = SuspenseItem.objects.create(source="mpesa", amount=D("20000"), received_at=timezone.now(),
                                           receipt="QKT1234ABC", account_reference="emp-kplc ")
        self.assertEqual([(i.pk, e.code) for i, e in svc.incoming_payments()], [(item.pk, "EMP-KPLC")])
        r = svc.receive_payment(item, self.employer, NOV)
        item.refresh_from_db()
        self.assertEqual((item.status, r.channel, r.reference), ("allocated", "mpesa", "QKT1234ABC"))
        self.assertEqual(svc.incoming_payments(), [])
        svc.allocate(r, [{"loan": self.a.pk, "amount": "15000"}, {"loan": self.b.pk, "amount": "5000"}])
        self.assertEqual(svc.unallocated(r), D("0.00"))

    def test_bank_remittance_from_a_connected_account(self):
        from finance.models.reconciliation import SuspenseItem
        item = SuspenseItem.objects.create(source="bank", amount=D("8000"), received_at=timezone.now(),
                                           receipt="FT2611ABC", account_reference="EMP-KPLC")
        self.assertEqual([(i.pk, e.code) for i, e in svc.incoming_payments()], [(item.pk, "EMP-KPLC")])
        r = svc.receive_payment(item, self.employer, NOV)
        self.assertEqual((r.channel, r.suspense_item_id, r.reference), ("bank", item.pk, "FT2611ABC"))
        svc.allocate(r, [{"loan": self.a.pk, "amount": "8000"}])
        self.assertEqual(svc.unallocated(r), D("0.00"))


class ApplicationTests(_Fixture):

    def apply(self, member, **extra):
        from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        s = AddLoanApplicationSerializer(data={"applicant": member.pk, "loan_product": self.product.pk,
                                               "principal_amount": "200000", **extra},
                                         context={"request": SimpleNamespace(user=self.admin.user)})
        return s, s.is_valid()

    def test_one_third_rule(self):
        # 200,000 over 12 months at 3.5% → ~20,700 a month; net 25,000 − gross 60,000 / 3 leaves 5,000.
        pay = {"custom_fields": {"gross_pay": "60000", "net_pay": "25000"}}
        from loans.models import CustomField
        for key in ("gross_pay", "net_pay"):
            CustomField.objects.create(entity="loan", key=key, label=key, field_type="money")
        self.product.affordability_check = "block"
        self.product.save()
        s, ok = self.apply(self.members[0], **pay)
        self.assertFalse(ok)
        self.assertIn("leaves 5,000.00", str(s.errors["affordability"]))
        # Business admin can approve loans → may override; the loan is flagged.
        s, ok = self.apply(self.members[0], affordability_override=True, **pay)
        self.assertTrue(ok, s.errors)
        loan = s.save()
        self.assertTrue(loan.needs_review)
        self.assertTrue(loan.audit_logs.filter(description__startswith="Affordability").exists())

        self.product.affordability_check = "warn"
        self.product.save()
        s, ok = self.apply(self.members[1], **pay)
        self.assertTrue(ok, s.errors)
        self.assertTrue(s.save().needs_review)

        # Affordable: 60,000 net leaves 40,000.
        s, ok = self.apply(self.members[1], custom_fields={"gross_pay": "60000", "net_pay": "60000"})
        self.assertTrue(ok, s.errors)
        self.assertFalse(s.save().needs_review)

    def test_checkoff_needs_an_employer(self):
        self.members[0].employer = None
        self.members[0].save()
        s, ok = self.apply(self.members[0])
        self.assertFalse(ok)
        self.assertIn("employer", str(s.errors["applicant"]))
