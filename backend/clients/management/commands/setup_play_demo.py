"""
Seed the Google Play reviewer demo inside an existing demo institution.

    python manage.py setup_play_demo --schema demo --password 'Some-Pass-123'

Create the institution first through the admin portal's normal Onboard
Client flow (that provisions its schema). This command then, inside that
schema only:

  - switches the LendPoint mobile app ON for it (Client.mobile_app_enabled)
  - a staff login (business admin) with the login code OFF — reviewers
    can't receive OTPs
  - a loan product that meets Google Play's personal-loan rules: monthly
    instalments over 6 months (repayment well past 60 days), interest
    quoted PER MONTH so the app shows the rate with its period
  - "Demo Client" with one running loan on that product and one repayment
  - "Deletion Test" client and "Deletion Staff" admin for reviewers to try
    Delete account on
  - MOBILE + WEB access channels on both clients

Re-running also RESTORES accounts a reviewer deleted (deletion deactivates
the login, the TenantUser and the member's channels but keeps the records),
so after each review: run it again.

No SMS/email goes out: the loan's disbursement/guarantor notices are held
back and the repayment is recorded with notify=False. Safe to re-run: it
reuses what exists and resets the passwords to --password.
"""
import secrets
from decimal import Decimal
from unittest import mock

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import schema_context

STAFF_PHONE = "+254700000901"
CLIENT_PHONE = "+254700000902"
SPARE_PHONE = "+254700000903"
SPARE_STAFF_PHONE = "+254700000904"
PRODUCT_NAME = "Business Loan (Demo)"


class Command(BaseCommand):
    help = "Seed the Google Play reviewer demo (staff, clients, a compliant running loan) in a demo institution."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True, help="Schema of the demo institution (e.g. demo).")
        parser.add_argument("--password", help="Password for all three demo logins (generated if omitted).")

    def handle(self, *args, schema, password=None, **opts):
        from clients.models import Client

        client = Client.objects.filter(schema_name=schema).first()
        if client is None:
            raise CommandError(f"No institution with schema '{schema}'. Onboard it in the admin portal first.")
        password = password or f"Demo-{secrets.token_urlsafe(8)}"

        Client.objects.filter(pk=client.pk).update(mobile_app_enabled=True)

        with schema_context(schema):
            staff = self._staff(password)
            self._staff(password, phone=SPARE_STAFF_PHONE, first="Deletion", last="Staff",
                        email="demo.deletion.staff@lendpoint.africa")
            product = self._product()
            demo = self._member("Demo", "Client", CLIENT_PHONE, password)
            self._member("Deletion", "Test", SPARE_PHONE, password)
            loan = self._running_loan(demo, product, staff)

        self.stdout.write(self.style.SUCCESS(f"Play demo ready in '{schema}' ({client.organization_name})."))
        self.stdout.write(f"  Mobile app enabled: yes")
        self.stdout.write(f"  Staff (login code off): {STAFF_PHONE}  /  {staff.user.email}")
        self.stdout.write(f"  Demo client:            {CLIENT_PHONE}  — loan {loan.application_ref}, "
                          f"KES {loan.principal_amount:,.0f} over 6 months, {product.interest_rate}% per month")
        self.stdout.write(f"  Deletion-test client:   {SPARE_PHONE}")
        self.stdout.write(f"  Deletion-test staff:    {SPARE_STAFF_PHONE}")
        self.stdout.write(f"  Password (all three):   {password}")

    # ── pieces ───────────────────────────────────────────────────────────

    def _staff(self, password, phone=STAFF_PHONE, first="Demo", last="Staff", email="demo.staff@lendpoint.africa"):
        from tenant_accounts.models.tenant_user import TenantUser

        staff = TenantUser.objects.filter(phone_number=phone).first()
        if staff is None:
            staff = TenantUser.objects.create_business_admin(
                first_name=first, last_name=last, phone_number=phone, email=email, password=password,
            )
        staff.otp_login_enabled = False
        staff.is_active = True  # deletion sets it False
        staff.save(update_fields=["otp_login_enabled", "is_active"])
        staff.user.set_password(password)
        staff.user.is_active = True
        staff.user.save(update_fields=["password", "is_active"])
        return staff

    def _product(self):
        from loans.models.loan_product import LoanProduct

        product, _ = LoanProduct.objects.update_or_create(
            name=PRODUCT_NAME,
            defaults=dict(
                loan_type=LoanProduct.LoanType.INSTALLMENT,
                interest_rate=Decimal("3.50"),
                interest_rate_period=LoanProduct.RatePeriod.MONTH,
                interest_method=LoanProduct.InterestMethod.FLAT,
                repayment_cycle=LoanProduct.RepaymentCycle.MONTHLY,
                term_unit=LoanProduct.TermUnit.MONTHS,
                loan_duration=6,
                min_amount=Decimal("1000"), max_amount=Decimal("100000"),
                minimum_credit_score=0,
                processing_fee=Decimal("0.00"), legal_fee_rate=Decimal("0.00"),
            ),
        )
        return product

    def _member(self, first, last, phone, password):
        from members.models.member import Member
        from members.models.member_access_channel import AccessChannel, MemberAccessChannel
        from tenant_accounts.models.tenant_user import TenantUser

        tu = TenantUser.objects.filter(phone_number=phone).first()
        if tu is None:
            tu = TenantUser.objects.create_member(first_name=first, last_name=last, phone_number=phone)
        tu.user.set_password(password)
        tu.user.is_active = True
        tu.user.save(update_fields=["password", "is_active"])
        if not tu.is_active:  # deletion sets it False
            tu.is_active = True
            tu.save(update_fields=["is_active"])
        # Each review starts fresh: no app PIN and no trusted phone, so the
        # reviewer signs in with the password and is offered a PIN (reviewers
        # can't receive the SMS code on these demo numbers).
        from accounts.models import TrustedDevice
        from members.services.member_pin_service import PinService
        PinService.reset(tu)
        TrustedDevice.revoke_all_for(tu.user)

        member = Member.objects.filter(tenant_user=tu).first()
        if member is None:
            member = Member.objects.create(tenant_user=tu, credit_score=80, loan_limit=Decimal("100000.00"))
        if not member.is_activated or member.deactivated_at:
            member.is_activated = True
            member.deactivated_at = None
            member.save(update_fields=["is_activated", "deactivated_at"])
        for channel in (AccessChannel.MOBILE, AccessChannel.WEB):
            MemberAccessChannel.objects.update_or_create(member=member, channel=channel, defaults={"is_enabled": True})
        return member

    def _running_loan(self, member, product, staff):
        from finance.services.general_ledger_service import GeneralLedgerService
        from loans.models.loan_application import LoanApplication
        from loans.services.approval_service import LoanApprovalService
        from loans.services.disbursement_service import LoanDisbursementService
        from loans.services.repayment_schedule_service import LoanScheduleService

        existing = LoanApplication.objects.filter(
            applicant=member, loan_product=product,
            loan_status__in=[LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE],
        ).first()
        if existing:
            return existing

        # Hold back the borrower notices — demo phone numbers may be real people's.
        with mock.patch("loans.tasks.disbursement_notification.send_disbursement_sms_task.delay"), \
             mock.patch("loans.tasks.guarantor_notification.send_guarantor_notice_task.delay"), \
             transaction.atomic():
            loan = LoanApplication.objects.create(applicant=member, loan_product=product,
                                                  principal_amount=Decimal("20000"))
            LoanApprovalService.approve(loan, approved_by=staff)
            LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=staff)
            loan.refresh_from_db()

            first = loan.repayment_schedule.order_by("due_date").first()
            if first is not None:
                amount = first.amount_due
                LoanScheduleService.allocate_payment(loan=loan, amount=amount)
                GeneralLedgerService.record_repayment(
                    member=member, loan=loan, amount=amount,
                    description=f"Repayment — loan {loan.application_ref} (demo)",
                    ledger_origin="manual_repayment", transaction_type="MANUAL_REPAYMENT",
                    reference=f"DEMO-{loan.application_ref}", notify=False,
                )
            loan.refresh_from_db()
        return loan
