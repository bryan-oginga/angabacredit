"""Guarantors on the staff application form, editing an application, and the collateral cap."""
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from loans.api.serializers.add_loan_serializer import AddLoanApplicationSerializer
from loans.api.serializers.loan_detail_serializer import LoanGuarantorSerializer
from loans.models import CollateralType, LoanApplication, LoanCollateral
from loans.services.approval_service import LoanApprovalService
from loans.tests.test_accounting import _LoanFixture
from settings.models.governance_settings import GovernanceSettings


def png():
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, "PNG")
    return SimpleUploadedFile("face.png", buf.getvalue(), content_type="image/png")


class GuarantorTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        self.member.is_activated = True
        self.member.save(update_fields=["is_activated"])
        self.friend = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(
                first_name="Good", last_name="Friend", phone_number="+254700000092"),
            id_number="30111222", credit_score=50)
        import tempfile
        from django.test import override_settings
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        o = override_settings(MEDIA_ROOT=media.name)
        o.enable()
        self.addCleanup(o.disable)

    def _require(self, *keys):
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        gov.required_guarantor_fields = list(keys)
        gov.save()

    def _ser(self, loan=None, staff=True, **extra):
        data = {"applicant": self.member.pk, "loan_product": self.product.pk, "principal_amount": "5000", **extra}
        request = SimpleNamespace(tenant_user=self.admin, user=self.admin.user if hasattr(self.admin, "user") else None)
        ctx = {"request": request, "staff_form": staff}
        return AddLoanApplicationSerializer(loan, data=data, partial=loan is not None, context=ctx)

    def _save(self, ser):
        self.assertTrue(ser.is_valid(), ser.errors)
        return ser.save()

    def test_optional_by_default(self):
        self.assertEqual(self._save(self._ser()).guarantors.count(), 0)

    def test_every_loan_needs_one(self):
        self._require("guarantor")
        s = self._ser()
        self.assertFalse(s.is_valid())
        self.assertIn("guarantor", s.errors)
        self.assertTrue(self._ser(staff=False).is_valid())      # portal / partner API

    def test_required_details(self):
        self._require("full_name", "alt_phone", "id_document", "photo")
        s = self._ser(guarantor={"full_name": "Jane", "phone_number": "0700111222"})
        self.assertFalse(s.is_valid())
        for label in ("First and last name", "Second phone", "Copy of the ID", "Photo"):
            self.assertIn(label, str(s.errors["guarantor"]))
        s = self._ser()                                         # none added: nothing to check
        self.assertTrue(s.is_valid(), s.errors)

    def test_existing_client(self):
        self._require("full_name", "phone_number", "national_id")
        loan = self._save(self._ser(guarantor_member=self.friend.pk))
        g = loan.guarantors.get()
        self.assertEqual((g.member, g.full_name, g.phone_number, g.national_id),
                         (self.friend, "Good Friend", "+254700000092", "30111222"))
        self.assertFalse(self._ser(guarantor_member=self.member.pk).is_valid())     # own loan
        self.assertFalse(self._ser(guarantor_member=999999).is_valid())

    def test_guarantor_with_a_loan_of_their_own(self):
        from members.api.serializers.gaurantor_serializer import GuarantorWriteSerializer
        self.friend.loan_limit = Decimal("100000")
        self.friend.save(update_fields=["loan_limit"])
        LoanApplication.objects.create(applicant=self.friend, loan_product=self.product,
                                       principal_amount=Decimal("2000"))        # pending counts
        self.assertTrue(self._ser(guarantor_member=self.friend.pk).is_valid())  # rule off: allowed
        self._require("no_open_loan")
        s = self._ser(guarantor_member=self.friend.pk)
        self.assertFalse(s.is_valid())
        self.assertIn("Good Friend has a loan of their own", str(s.errors["guarantor"]))
        for typed in ({"full_name": "G F", "national_id": "30111222"}, {"full_name": "G F", "phone_number": "0700000092"}):
            self.assertFalse(self._ser(guarantor=typed).is_valid(), typed)       # matched by ID / phone
        self.assertTrue(self._ser(guarantor={"full_name": "Not Client", "national_id": "99"}).is_valid())
        g = GuarantorWriteSerializer(data={"full_name": "G F", "id_number": "30111222"}, context={"member": self.member})
        self.assertFalse(g.is_valid())                                           # client profile guarantor
        self.friend.loans.update(loan_status="Closed")
        self.assertTrue(self._ser(guarantor_member=self.friend.pk).is_valid())  # closed: allowed again

    def test_edit_changes_and_clears_the_term(self):
        p = self.product
        p.repayment_cycle, p.term_unit, p.loan_duration = "daily", "days", 240
        p.interest_rate_period, p.interest_method, p.min_term, p.max_term = "month", "flat", 5, 240
        p.save()
        loan = self._save(self._ser(term_override=120))
        loan = self._save(self._ser(loan))                      # not sent: kept
        self.assertEqual((loan.term_override, loan.terms_product().installments), (120, 120))
        loan = self._save(self._ser(loan, term_override=90, cycle_override=""))
        self.assertEqual((loan.term_override, loan.terms_product().installments), (90, 90))
        self.assertIn("term_override", self._bad(self._ser(loan, term_override=300)))
        loan = self._save(self._ser(loan, term_override=None, cycle_override=""))
        loan.refresh_from_db()
        self.assertEqual((loan.term_override, loan.terms_product().installments), (None, 240))

    def test_edit_form_gets_the_loans_own_term(self):
        from unittest.mock import patch
        from rest_framework.test import APIRequestFactory, force_authenticate
        from loans.api.views.loan_update_delete import LoanApplicationUpdateDeleteView as View
        loan = self._save(self._ser())
        LoanApplication.objects.filter(pk=loan.pk).update(term_override=60)
        request = APIRequestFactory().get("/")
        force_authenticate(request, user=self.admin.user)
        with patch.object(View, "get_permissions", lambda self: []):
            data = View.as_view()(request, pk=loan.pk).data
        self.assertEqual((data["term_override"], data["cycle_override"]), (60, ""))

    def test_edit_keeps_and_changes_the_charges(self):
        self.product.charges = [
            {"name": "NTSA", "type": "fixed", "value": "1", "recovery": "installment", "frequency": "once"}]
        self.product.save()
        ntsa = {"source": "product", "name": "NTSA", "value": "19", "override": True}
        battery = {"name": "Battery", "type": "fixed", "value": "1400", "deduct": False}

        def charges(loan):
            loan.refresh_from_db()
            return {f["name"]: f["amount"] for f in loan.extra_fees}
        loan = self._save(self._ser(extra_fees=[battery, ntsa]))
        loan = self._save(self._ser(loan, principal_amount="6000"))     # not sent: kept
        self.assertEqual(charges(loan), {"Battery": "1400.00", "NTSA": "19.00"})
        loan = self._save(self._ser(loan, extra_fees=loan.extra_fees))  # sent back as loaded
        self.assertEqual(charges(loan), {"Battery": "1400.00", "NTSA": "19.00"})
        loan = self._save(self._ser(loan, extra_fees=[{**ntsa, "value": "25"}]))
        self.assertEqual(charges(loan), {"NTSA": "25.00"})

    def _bad(self, ser):
        self.assertFalse(ser.is_valid())
        return ser.errors

    def test_edit_keeps_what_it_does_not_send(self):
        loan = self._save(self._ser(guarantor={"full_name": "Jane Doe", "phone_number": "0700111222",
                                               "national_id": "111"}, interest_rate="15",
                                    payee={"name": "School", "channel": "other"}))
        loan = self._save(self._ser(loan, principal_amount="6000"))
        loan.refresh_from_db()
        self.assertEqual((loan.principal_amount, loan.interest_rate, loan.payee_name),
                         (Decimal("6000"), Decimal("15"), "School"))
        self.assertEqual(loan.guarantors.get().full_name, "Jane Doe")

    def test_edit_changes_the_guarantor(self):
        who = {"full_name": "Jane Doe", "phone_number": "0700111222", "national_id": "111"}
        loan = self._save(self._ser(guarantor=who, guarantor_photo=png()))
        first = loan.guarantors.get()
        self.assertTrue(first.photo)
        self._require("photo")
        self._save(self._ser(loan, guarantor={**who, "alt_phone": "0711"}))         # photo on file counts
        g = loan.guarantors.get()
        self.assertEqual((g.pk, g.alt_phone, bool(g.photo)), (first.pk, "0711", True))
        # Somebody else: the old photo isn't theirs.
        self.assertFalse(self._ser(loan, guarantor={"full_name": "Other Man", "national_id": "222"}).is_valid())
        self._require()
        self._save(self._ser(loan, guarantor_member=self.friend.pk))
        g = loan.guarantors.get()
        self.assertEqual((g.member, bool(g.photo)), (self.friend, False))
        self.assertIsNone(LoanGuarantorSerializer(g).data["photo_url"])
        self._save(self._ser(loan, guarantor=None))
        self.assertEqual(loan.guarantors.count(), 0)

    def test_collateral_cap(self):
        self.product.collateral_type, self.product.collateral_cap = "vehicle", True
        self.product.save()
        CollateralType.objects.update_or_create(key="vehicle", defaults={"label": "Vehicle", "lending_pct": 60})
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal("5000"))
        with self.assertRaisesMessage(ValidationError, "capped by its collateral"):
            LoanApprovalService.approve(loan, approved_by=self.admin)
        item = LoanCollateral.objects.create(loan=loan, type="vehicle", name="Probox", valuation=Decimal("8000"))
        with self.assertRaisesMessage(ValidationError, "4,800"):
            LoanApprovalService.approve(loan, approved_by=self.admin)
        item.valuation = Decimal("10000")
        item.save()
        LoanApprovalService.approve(loan, approved_by=self.admin)
        self.assertEqual(loan.loan_status, LoanApplication.LoanStatus.APPROVED)
