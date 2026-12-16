"""
Custom fields, product templates and collateral at application: a logbook
loan can't be applied for without the vehicle (registration, logbook,
chassis…), the same logbook can't secure two open loans, school-fees loans
carry the student and school, and Loandisk's custom columns map across.
"""
from decimal import Decimal as D
from types import SimpleNamespace

from insights.tests import _MigratedTenantTestCase
from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
from loans.models import CustomField, LoanApplication, LoanCollateral, LoanProduct
from loans.services.custom_fields import apply_template

VEHICLE = {
    "name": "Toyota Probox KDA 123T", "valuation": "650000", "registration_number": "KDA 123T",
    "logbook_number": "LB-0098765", "chassis_number": "NCP160-0012345", "make_model": "Toyota Probox",
    "year_of_manufacture": "2015", "colour": "White",
}


class _Fixture(_MigratedTenantTestCase):

    def setUp(self):
        from members.models import Member
        from tenant_accounts.models.tenant_user import TenantUser
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Cf", last_name="Admin", phone_number="+254700000060",
            email="cf.admin@example.com", password="TestPass123!")
        self.members = [Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Client", last_name=str(i),
                                                         phone_number=f"+25470000006{i + 1}"),
            credit_score=90, loan_limit=D("5000000"), is_activated=True) for i in range(3)]
        base = dict(interest_rate=D("5"), loan_duration=6, installment_frequency=30, minimum_credit_score=0,
                    loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=D("3000000"), min_amount=D("1000"),
                    legal_fee_rate=D("0"), processing_fee=D("0"))
        self.logbook = LoanProduct.objects.create(name="Logbook Loan", **base)
        self.school = LoanProduct.objects.create(name="School Fees Loan", **base)
        apply_template(self.logbook, "logbook")
        apply_template(self.school, "school_fees")

    def apply(self, member, product, **extra):
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_multiple_active_loans": True})
        s = AddLoanApplicationSerializer(data={"applicant": member.pk, "loan_product": product.pk,
                                               "principal_amount": "200000", **extra},
                                         context={"request": SimpleNamespace(user=self.admin.user)})
        return s, s.is_valid()


class TemplateTests(_Fixture):

    def test_logbook_template_sets_collateral_rule_and_fields(self):
        self.logbook.refresh_from_db()
        self.assertEqual((self.logbook.collateral_type, self.logbook.collateral_required), ("vehicle", True))
        keys = set(self.logbook.custom_fields.values_list("key", flat=True))
        self.assertIn("insurer", keys)
        # School fields aren't on the logbook product.
        self.assertNotIn("school_name", keys)

    def test_applying_twice_reuses_fields(self):
        before = CustomField.objects.count()
        apply_template(self.logbook, "logbook")
        self.assertEqual(CustomField.objects.count(), before)


class ApplicationTests(_Fixture):

    def test_logbook_loan_needs_its_vehicle(self):
        s, ok = self.apply(self.members[0], self.logbook)
        self.assertFalse(ok)
        self.assertIn("collateral", s.errors)

        partial = {k: v for k, v in VEHICLE.items() if k != "logbook_number"}
        s, ok = self.apply(self.members[0], self.logbook, collateral=partial)
        self.assertFalse(ok)
        self.assertIn("logbook_number", s.errors["collateral"])

    def test_logbook_loan_with_vehicle_creates_collateral(self):
        s, ok = self.apply(self.members[0], self.logbook,
                           collateral={**VEHICLE, "custom_fields": {"insurer": "Jubilee", "body_type": "Station wagon"}})
        self.assertTrue(ok, s.errors)
        loan = s.save()
        c = LoanCollateral.objects.get(loan=loan)
        self.assertEqual((c.type, c.registration_number, c.logbook_number, c.chassis_number, c.valuation),
                         ("vehicle", "KDA 123T", "LB-0098765", "NCP160-0012345", D("650000.00")))
        self.assertEqual(c.custom_fields, {"insurer": "Jubilee", "body_type": "Station wagon"})

    def test_same_logbook_cannot_secure_two_open_loans(self):
        s, ok = self.apply(self.members[0], self.logbook, collateral=VEHICLE)
        first = s.save()
        # Same registration, typed differently.
        s, ok = self.apply(self.members[1], self.logbook,
                           collateral={**VEHICLE, "registration_number": "kda123t", "logbook_number": "LB-1",
                                       "chassis_number": "OTHER"})
        self.assertFalse(ok)
        self.assertIn(first.application_ref, str(s.errors["collateral"]["registration_number"]))
        # Once the first loan is closed the vehicle is free again.
        LoanApplication.objects.filter(pk=first.pk).update(loan_status="Closed")
        s, ok = self.apply(self.members[1], self.logbook, collateral=VEHICLE)
        self.assertTrue(ok, s.errors)

    def test_school_fees_fields(self):
        s, ok = self.apply(self.members[2], self.school, custom_fields={"student_name": "Amani"})
        self.assertFalse(ok)
        self.assertIn("school_name", s.errors["custom_fields"])

        s, ok = self.apply(self.members[2], self.school, custom_fields={
            "student_name": "Amani", "school_name": "Kisumu Boys", "admission_number": "KB/2231",
            "school_term": "Term 4"})
        self.assertFalse(ok)
        self.assertIn("one of", str(s.errors["custom_fields"]["school_term"]))

        s, ok = self.apply(self.members[2], self.school, custom_fields={
            "student_name": "Amani", "school_name": "Kisumu Boys", "admission_number": "KB/2231",
            "school_term": "Term 1", "school_year": "2027", "not_a_field": "dropped"})
        self.assertTrue(ok, s.errors)
        loan = s.save()
        self.assertEqual(loan.custom_fields["school_year"], 2027)
        self.assertNotIn("not_a_field", loan.custom_fields)


class ApiTests(_Fixture):

    def _client(self):
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        return Client(HTTP_X_TENANT=connection.schema_name, HTTP_HOST="localhost",
                      HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")

    def test_form_spec_and_editing_values(self):
        import json
        c = self._client()
        spec = c.get(f"/api/v1/loans/loan-products/{self.logbook.pk}/form/").json()
        self.assertEqual(spec["collateral_type"], "vehicle")
        self.assertIn("logbook_number", [f["field"] for f in spec["collateral"]["fields"]])

        s, ok = self.apply(self.members[2], self.school, custom_fields={
            "student_name": "Amani", "school_name": "Kisumu Boys", "admission_number": "KB/2231", "school_term": "Term 1"})
        loan = s.save()
        url = f"/api/v1/loans/loan-applications/{loan.pk}/custom-fields/"
        r = c.patch(url, json.dumps({"custom_fields": {"school_name": ""}}), content_type="application/json")
        self.assertEqual(r.status_code, 400)                                 # required
        r = c.patch(url, json.dumps({"custom_fields": {"class_grade": "Form 2", "school_year": "2027"}}),
                    content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        r = c.patch(url, json.dumps({"custom_fields": {"school_year": ""}}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["custom_fields"]["class_grade"], "Form 2")
        self.assertNotIn("school_year", r.json()["custom_fields"])
        self.assertTrue(loan.audit_logs.filter(description__startswith="Loan details changed").exists())

        detail = c.get(f"/api/v1/loans/loan-applications/{loan.pk}/").json()
        self.assertIn("student_name", [d["key"] for d in detail["custom_field_definitions"]])

    def test_add_field_for_one_product(self):
        import json
        c = self._client()
        r = c.post("/api/v1/loans/custom-fields/", json.dumps({
            "entity": "loan", "label": "Guarantor employer", "field_type": "text", "products": [self.logbook.pk]}),
            content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["key"], "guarantor_employer")
        on_school = c.get(f"/api/v1/loans/custom-fields/?entity=loan&product={self.school.pk}").json()
        self.assertNotIn("guarantor_employer", [f["key"] for f in on_school])


class LoandiskColumnTests(_Fixture):

    def test_custom_columns_become_fields(self):
        from legacy_import.loandisk.migrate import custom_columns
        # "School Name" matches the template's School field (key school_name); a new label makes a field.
        values = custom_columns({"School Name(Loans Custom)": "Alliance", "Sponsor(Loans Custom)": "Church",
                                 "KRA PIN(Borrowers Custom)": "A1", "Principal Amount": "1000"}, "loan")
        self.assertEqual(values, {"school_name": "Alliance", "sponsor": "Church"})
        self.assertEqual(CustomField.objects.get(entity="loan", key="sponsor").imported_from, "loandisk")
        custom_columns({"Sponsor(Loans Custom)": "Mosque"}, "loan")
        self.assertEqual(CustomField.objects.filter(entity="loan", label__iexact="Sponsor").count(), 1)


class PayeeTests(_Fixture):
    """School-fees / supplier loans paid to a third party, not the borrower."""

    SCHOOL = {"student_name": "Amani", "school_name": "Kisumu Boys", "admission_number": "KB/2231",
              "school_term": "Term 1"}

    def test_payee_is_checked_and_stored(self):
        s, ok = self.apply(self.members[2], self.school, custom_fields=self.SCHOOL,
                           payee={"name": "Kisumu Boys", "channel": "paybill", "account": "12345x"})
        self.assertFalse(ok)
        self.assertIn("paybill", str(s.errors["payee"]))
        s, ok = self.apply(self.members[2], self.school, custom_fields=self.SCHOOL,
                           payee={"name": "Kisumu Boys", "channel": "paybill", "account": "522 533",
                                  "reference": "KB/2231"})
        self.assertTrue(ok, s.errors)
        loan = s.save()
        self.assertEqual((loan.payee_type, loan.payee_account, loan.payee_reference),
                         ("third_party", "522533", "KB/2231"))
        self.assertEqual(loan.payee_label(), "Kisumu Boys (M-Pesa paybill 522533, acc KB/2231)")

    def test_mobile_money_payee_and_kind(self):
        s, ok = self.apply(self.members[2], self.school, custom_fields=self.SCHOOL,
                           payee={"kind": "individual", "name": "Jane Akello", "channel": "mtn", "account": "12345"})
        self.assertFalse(ok)
        self.assertIn("mobile money", str(s.errors["payee"]))
        s, ok = self.apply(self.members[2], self.school, custom_fields=self.SCHOOL,
                           payee={"kind": "individual", "name": "Jane Akello", "channel": "mtn",
                                  "account": "0772 123 456"})
        self.assertTrue(ok, s.errors)
        loan = s.save()
        self.assertEqual((loan.payee_type, loan.payee_kind, loan.payee_account),
                         ("third_party", "individual", "256772123456"))
        self.assertEqual(loan.payee_label(), "Jane Akello (MTN Mobile Money 256772123456)")

    def test_product_limits_who_can_be_paid(self):
        self.school.payee_options = ["supplier"]
        self.school.save(update_fields=["payee_options"])
        s, ok = self.apply(self.members[2], self.school, custom_fields=self.SCHOOL)
        self.assertFalse(ok)
        self.assertIn("not the borrower", str(s.errors["payee"]))
        s, ok = self.apply(self.members[2], self.school, custom_fields=self.SCHOOL,
                           payee={"kind": "individual", "name": "Jane", "channel": "cash"})
        self.assertFalse(ok)
        self.assertIn("another person", str(s.errors["payee"]))
        s, ok = self.apply(self.members[2], self.school, custom_fields=self.SCHOOL,
                           payee={"kind": "supplier", "name": "Kisumu Boys", "channel": "cash"})
        self.assertTrue(ok, s.errors)
        self.assertEqual(s.save().payee_kind, "supplier")

    def test_third_party_loans_cannot_go_by_b2c_and_record_the_reference(self):
        from django.core.exceptions import ValidationError
        from loans.services.approval_service import LoanApprovalService
        from loans.services.disbursement_service import LoanDisbursementService
        s, ok = self.apply(self.members[2], self.school, custom_fields=self.SCHOOL,
                           payee={"name": "Kisumu Boys", "channel": "bank", "account": "0110293847",
                                  "bank": "KCB Kisumu"})
        loan = s.save()
        LoanApprovalService.approve(loan, approved_by=self.admin)
        loan.refresh_from_db()
        with self.assertRaises(ValidationError):
            LoanDisbursementService.disburse(loan, enqueue=True, disbursed_by=self.admin)
        loan = LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin,
                                                payment_reference="FT26300ABC")
        self.assertEqual((loan.loan_status, loan.disbursement_reference), ("Active", "FT26300ABC"))
        from finance.models.general_ledger import GeneralLedger
        entry = GeneralLedger.objects.get(loan_application=loan, transaction_type="DISBURSEMENT")
        self.assertIn("paid to Kisumu Boys", entry.description)
