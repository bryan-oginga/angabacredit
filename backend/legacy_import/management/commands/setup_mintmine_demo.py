"""
Demo book for the Mint Mine Finance demo: clients and loans in every state on
their five products, made through the real flows (apply → approve → disburse
→ repay → penalties / settlement / write-off / check-off), backdated so there
is history to show. Nothing is sent to anyone (SMS tasks are switched off
while it runs).

    python manage.py setup_mintmine_demo --schema jomoaa

Runs setup_mintmine_products first. Safe to run once: it stops if the demo
clients already exist.
"""
from contextlib import ExitStack
from datetime import datetime, time, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from unittest import mock

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import schema_context
from django.utils import timezone

PHONE = "+2547001000{:02d}"

CLIENTS = [
    # first, last, gender, dob, business / employer, city, county, id
    ("Kevin", "Otieno", "male", "1986-04-12", "Otieno Hardware", "Kisumu", "Kisumu County", "28810021"),
    ("Mercy", "Akinyi", "female", "1990-09-03", "Akinyi Matatu Services", "Nairobi", "Nairobi County", "30122934"),
    ("Joseph", "Mutua", "male", "1978-01-22", "Mutua Farm Supplies", "Machakos", "Machakos County", "21455019"),
    ("Grace", "Njeri", "female", "1983-06-30", "Njeri Boutique", "Thika", "Kiambu County", "25661208"),
    ("Peter", "Kariuki", "male", "1980-11-15", "Kariuki Electricals", "Nyeri", "Nyeri County", "23009871"),
    ("Brian", "Kiptoo", "male", "1995-02-08", "Kiptoo Cyber", "Eldoret", "Uasin Gishu County", "33219004"),
    ("Lucy", "Wambui", "female", "1992-12-19", "Wambui Salon", "Nakuru", "Nakuru County", "31007652"),
    ("Daniel", "Ochieng", "male", "1987-07-25", "Kenya Power", "Nairobi", "Nairobi County", "27330918"),
    ("Faith", "Chebet", "female", "1991-03-14", "Kenya Power", "Nairobi", "Nairobi County", "29887123"),
    ("Samuel", "Kamau", "male", "1984-10-02", "Kamau Transporters", "Nairobi", "Nairobi County", "26114590"),
]


def vehicle(name, reg, logbook, chassis, make, year, colour, value):
    return {"name": name, "valuation": str(value), "registration_number": reg, "logbook_number": logbook,
            "chassis_number": chassis, "engine_number": f"ENG-{chassis[-5:]}", "make_model": make,
            "year_of_manufacture": str(year), "colour": colour, "custody": "held",
            "custom_fields": {"insurer": "Jubilee Insurance", "body_type": "Station wagon"}}


class Command(BaseCommand):
    help = "Load a demo loan book for Mint Mine Finance (five products, every loan state)."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)

    def handle(self, *args, **opts):
        call_command("setup_mintmine_products", schema=opts["schema"], stdout=self.stdout)
        with schema_context(opts["schema"]), ExitStack() as stack:
            for path in ("loans.tasks.disbursement_notification.send_disbursement_sms_task",
                         "loans.tasks.guarantor_notification.send_guarantor_notice_task",
                         "loans.tasks.repayment_notification.send_repayment_confirmation_task",
                         "loans.tasks.loan_completion_notification.send_loan_completion_notification_task"):
                stack.enter_context(mock.patch(f"{path}.delay"))
            self.build()

    # ── helpers ──────────────────────────────────────────────────────────────

    def build(self):
        from loans.models import LoanProduct
        from members.models import Member
        from settings.utils import tenant_localdate
        from tenant_accounts.models import TenantUser

        if Member.objects.filter(tenant_user__phone_number=PHONE.format(1)).exists():
            raise CommandError("The demo clients already exist in this organisation — nothing done.")
        self.admin = TenantUser.objects.filter(role="business_admin", is_active=True).first()
        if self.admin is None:
            raise CommandError("This organisation has no business admin to act as.")
        self.today = tenant_localdate()
        self.products = {p.name: p for p in LoanProduct.objects.filter(name__in=[
            "Logbook Loan", "Title Deed Loan", "Payslip Loan", "School Fees Loan", "Electronics Loan"])}
        self.members = [self.client(i, *c) for i, c in enumerate(CLIENTS, start=1)]
        self.loans()
        from loans.services.penalty_rules import apply_penalty_rules
        charged = apply_penalty_rules(self.today, notify=False)
        self.stdout.write(f"  penalties charged by the product rules: {charged}")
        self.stdout.write(self.style.SUCCESS("Demo book ready."))

    def client(self, i, first, last, gender, dob, business, city, county, id_number):
        from datetime import date
        from members.models import Member
        from tenant_accounts.models import TenantUser
        tu = TenantUser.objects.create_member(first_name=first, last_name=last, phone_number=PHONE.format(i),
                                              email=f"{first.lower()}.{last.lower()}@demo.example")
        return Member.objects.create(
            tenant_user=tu, credit_score=80, loan_limit=D("5000000"), is_activated=True, id_number=id_number,
            gender=gender, date_of_birth=date.fromisoformat(dob), business_name=business, city=city, county=county,
            title="Mr" if gender == "male" else "Ms", kra_pin_number=f"A00{id_number[:7]}Z",
        )

    def apply(self, member, product, principal, **extra):
        from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
        s = AddLoanApplicationSerializer(data={"applicant": member.pk, "loan_product": self.products[product].pk,
                                               "principal_amount": str(principal), **extra},
                                         context={"request": SimpleNamespace(user=self.admin.user)})
        if not s.is_valid():
            raise CommandError(f"{member.full_name} / {product}: {s.errors}")
        return s.save()

    def release(self, loan, days_ago, reference=""):
        from loans.models import LoanApplication
        from loans.services.approval_service import LoanApprovalService
        from loans.services.disbursement_service import LoanDisbursementService
        on = self.today - timedelta(days=days_ago)
        LoanApprovalService.approve(loan, approved_by=self.admin)
        loan.refresh_from_db()
        LoanDisbursementService.disburse(loan, enqueue=False, disbursement_date=on.isoformat(),
                                         disbursed_by=self.admin, payment_reference=reference)
        LoanApplication.objects.filter(pk=loan.pk).update(
            application_date=timezone.make_aware(datetime.combine(on - timedelta(days=2), time(10))))
        loan.refresh_from_db()
        return loan

    def pay(self, loan, amount, on, method="MPESA"):
        from finance.models.general_ledger import GeneralLedger
        from finance.services.general_ledger_service import GeneralLedgerService
        from loans.services.repayment_schedule_service import LoanScheduleService
        LoanScheduleService.allocate_payment(loan=loan, amount=D(amount), payment_date=on)
        GeneralLedgerService.record_repayment(
            member=loan.applicant, loan=loan, amount=D(amount),
            description=f"Repayment via {method}", ledger_origin="manual_repayment",
            transaction_type=GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            transaction_date=timezone.make_aware(datetime.combine(on, time(11))),
            reference=f"DEMO{loan.pk}{on:%m%d}", notify=False,
        )
        loan.refresh_from_db()

    def pay_due(self, loan, installments=None):
        """Pay every row already due (fee rows included), each on its due date — or only the
        first `installments` installments of them."""
        paid = 0
        for row in list(loan.repayment_schedule.filter(is_paid=False, due_date__lte=self.today).order_by("due_date")):
            if installments is not None and row.row_type == "installment":
                if paid >= installments:
                    break
                paid += 1
            self.pay(loan, row.total_due - row.amount_paid, row.due_date)

    def note(self, loan, text, **kw):
        from loans.models import LoanNote
        LoanNote.objects.create(member=loan.applicant, loan=loan, text=text, author=self.admin,
                                author_name=f"{self.admin.first_name} {self.admin.last_name}", **kw)

    def done(self, loan, label):
        loan.refresh_from_db()
        self.stdout.write(f"  {loan.application_ref:<10} {loan.loan_product.name:<17} {loan.applicant.full_name:<16} "
                          f"{label:<34} status {loan.loan_status}, balance {loan.outstanding_balance:,.2f}")

    # ── the book ─────────────────────────────────────────────────────────────

    def loans(self):
        from members.models import Employer
        from loans.services import checkoff, settlement_service
        from loans.services.write_off_service import write_off
        kevin, mercy, joseph, grace, peter, brian, lucy, daniel, faith, samuel = self.members

        # Logbook — paying on time.
        loan = self.apply(kevin, "Logbook Loan", 300000, collateral=vehicle(
            "Toyota Probox KCU 412P", "KCU 412P", "LB-2214501", "NCP160-7712340", "Toyota Probox", 2016, "White", 750000))
        self.release(loan, 95)
        self.pay_due(loan)
        self.note(loan, "Called to confirm the next installment date. Logbook held in the branch safe.",
                  contact_method="call")
        self.done(loan, "logbook, paying on time")

        # Logbook — in arrears (penalties come from the product rule).
        loan = self.apply(mercy, "Logbook Loan", 150000, collateral=vehicle(
            "Nissan Note KDB 903M", "KDB 903M", "LB-3381022", "E12-0098811", "Nissan Note", 2014, "Silver", 420000))
        self.release(loan, 125)
        self.pay_due(loan, installments=1)
        self.note(loan, "Home visit — client says business slowed; promised to clear arrears.",
                  contact_method="home_visit", promise_date=self.today + timedelta(days=5), promise_amount=D("30000"))
        self.done(loan, "logbook, in arrears")

        # Title deed — active.
        loan = self.apply(joseph, "Title Deed Loan", 1200000,
                          collateral={"name": "Plot Machakos/Mua/1182", "valuation": "4500000",
                                      "serial_number": "MKS/MUA/1182", "location": "Mua Hills, Machakos",
                                      "custody": "held",
                                      "custom_fields": {"lr_number": "MKS/MUA/1182", "county": "Machakos",
                                                        "acreage": "0.5", "registered_owner": "Joseph Mutua"}})
        self.release(loan, 65)
        self.pay_due(loan)
        self.done(loan, "title deed, active")

        # School fees — fully paid, money went to the school.
        school = {"student_name": "Wanjiru Njeri", "school_name": "Alliance Girls High School",
                  "admission_number": "AGH/2024/118", "class_grade": "Form 3", "school_term": "Term 1",
                  "school_year": str(self.today.year), "school_paybill": "522533", "school_account_ref": "AGH2024118"}
        loan = self.apply(grace, "School Fees Loan", 60000, custom_fields=school,
                          payee={"name": "Alliance Girls High School", "channel": "paybill", "account": "522533",
                                 "reference": "AGH2024118"})
        self.release(loan, 100, reference="QKA9DEMO11")
        self.pay_due(loan)
        self.done(loan, "school fees, fully paid")

        # School fees — active, paid to the school.
        school = {**school, "student_name": "Kevin Kariuki", "school_name": "Kagumo High School",
                  "admission_number": "KHS/7731", "class_grade": "Form 2", "school_paybill": "247247",
                  "school_account_ref": "KHS7731"}
        loan = self.apply(peter, "School Fees Loan", 45000, custom_fields=school,
                          payee={"name": "Kagumo High School", "channel": "paybill", "account": "247247",
                                 "reference": "KHS7731"})
        self.release(loan, 20, reference="QKB4DEMO22")
        self.done(loan, "school fees, paid to the school")

        # Electronics — written off.
        loan = self.apply(brian, "Electronics Loan", 30000, collateral={
            "name": "Samsung Galaxy A54", "valuation": "38000", "make_model": "Samsung Galaxy A54",
            "serial_number": "IMEI 356789104455662", "custody": "with_borrower",
            "custom_fields": {"supplier": "Phone Hub Eldoret", "invoice_number": "PH-55210"}})
        self.release(loan, 160)
        self.pay_due(loan, installments=2)
        write_off(loan, reason="Client unreachable for 60 days; phone not recovered.", on=self.today - timedelta(days=30))
        self.done(loan, "electronics, written off")

        # Electronics — settled early (pro-rata).
        loan = self.apply(lucy, "Electronics Loan", 40000, collateral={
            "name": "Hisense 55\" TV", "valuation": "52000", "make_model": "Hisense 55A6",
            "serial_number": "HS55A6-118823", "custody": "with_borrower",
            "custom_fields": {"supplier": "Hotpoint Nakuru", "invoice_number": "HP-88102"}})
        self.release(loan, 50)
        self.pay_due(loan)
        settle_on = self.today - timedelta(days=10)
        s = settlement_service.apply(loan, settle_on, "prorata", "prorata", performed_by="demo")
        self.pay(loan, s.amount, settle_on)
        self.done(loan, f"electronics, settled early ({s.amount:,.0f})")

        # Payslip — check-off through Kenya Power.
        employer, _ = Employer.objects.get_or_create(code="EMP-KPLC", defaults={
            "name": "Kenya Power", "contact_name": "Payroll Office", "contact_phone": "+254703070707", "pay_day": 25})
        payslip_loans = []
        for member, principal, payroll, gross, net in ((daniel, 120000, "KP-10442", 95000, 68000),
                                                       (faith, 80000, "KP-11873", 72000, 51000)):
            member.employer, member.payroll_number = employer, payroll
            member.save(update_fields=["employer", "payroll_number"])
            loan = self.apply(member, "Payslip Loan", principal, custom_fields={
                "employer": "Kenya Power", "payroll_number": payroll, "gross_pay": str(gross), "net_pay": str(net),
                "hr_contact": "Payroll Office"})
            self.release(loan, 70)
            payslip_loans.append(loan)
        # Last month's remittance came in a little short.
        last_month = (self.today.replace(day=1) - timedelta(days=1)).replace(day=1)
        expected = D(checkoff.deduction_schedule(employer, last_month)["total_expected"])
        if expected > 0:
            r = checkoff.record_remittance(employer, last_month, expected - D("2500"), last_month.replace(day=28),
                                           "bank", "KCB-FT-77120", by="demo")
            p = checkoff.proposal(r)
            checkoff.allocate(r, [{"loan": l["loan_id"], "amount": l["suggested"]} for l in p["lines"]
                                  if D(l["suggested"]) > 0], by="demo")
        for loan in payslip_loans:
            self.done(loan, "payslip, check-off (Kenya Power)")

        # Logbook — application waiting for approval.
        loan = self.apply(samuel, "Logbook Loan", 500000, collateral=vehicle(
            "Isuzu NPR KCX 118T", "KCX 118T", "LB-5520017", "NPR85-3301772", "Isuzu NPR", 2018, "White", 2100000))
        self.done(loan, "logbook, awaiting approval")
