# loans/tests/test_payment_matching.py
"""
Which loan a paybill payment goes to (repayment_allocation.open_loan_for_payment):
loan ref, national ID, membership number, a phone typed as the account in any
Kenyan format, or the payer's MSISDN — real or Safaricom's SHA-256 hash. Several
members fitting means no match; the payment is left for Reconciliation.
"""
import hashlib

from finance.services import reconciliation_service as recon
from loans.services.repayment_allocation import open_loan_for_payment, phone_from_reference
from loans.tests.test_reconciliation import _ReconFixture
from tenant_accounts.models.tenant_user import TenantUser


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class PhoneFromReferenceTests(_ReconFixture):

    def test_ugandan_formats(self):
        for ref in ("0772123456", "256772123456", "+256772123456", "0772 123 456", " +256 772 123456 "):
            self.assertEqual(phone_from_reference(ref), "772123456", ref)
        self.assertEqual(phone_from_reference("0701234567"), "701234567")
        self.assertEqual(phone_from_reference("256701234567"), "701234567")
        # Kenyan numbers are no longer read as phones.
        self.assertIsNone(phone_from_reference("254712345678"))

    def test_phone_with_a_letter_tag(self):
        for ref in ("0772123456LN", "0772123456ln", "0772123456 LN", "0772123456-LN", "256772123456LN"):
            self.assertEqual(phone_from_reference(ref), "772123456", ref)
        # Not phones: 9 digits with a tag, or letters in the middle.
        for ref in ("772123456LN", "0772LN123456", "LN0772123456X9"):
            self.assertIsNone(phone_from_reference(ref), ref)

    def test_not_phones(self):
        # A bare 9-digit number is not treated as a phone.
        for ref in ("772123456", "12345678", "LN26006", "PR0001", "07721234567", "0772-ABC-456", ""):
            self.assertIsNone(phone_from_reference(ref), ref)



class OpenLoanForPaymentTests(_ReconFixture):
    """self.member (+254700000091) has a loan; self.other (+254700000092, ID 12345678) doesn't."""

    def setUp(self):
        super().setUp()
        self.member.id_number = "30111222"
        self.member.save(update_fields=["id_number"])
        self.loan = self._disbursed_loan("10000")

    def _match(self, ref, msisdn=None):
        return open_loan_for_payment(ref, msisdn)

    def test_loan_ref(self):
        self.assertEqual(self._match(self.loan.application_ref.lower()), (self.loan, "loan_ref"))

    def test_id_number_ignores_spaces(self):
        self.assertEqual(self._match(" 30111 222 "), (self.loan, "id_number"))

    def test_id_number_with_a_tag(self):
        # Clients told to pay with "ID + LN" (the Loanspur convention), however it's typed.
        for ref in ("30111222LN", "30111222 ln", "30111222l.n", "30111222-"):
            self.assertEqual(self._match(ref), (self.loan, "id_number"), ref)

    def test_membership_number_any_case(self):
        self.assertTrue(self.member.membership_number)
        self.assertEqual(self._match(self.member.membership_number.lower()), (self.loan, "membership_number"))

    def test_phone_typed_as_account_any_format(self):
        for ref in ("0700000091", "256700000091", "+256700000091", "0700 000 091"):
            self.assertEqual(self._match(ref), (self.loan, "phone"), ref)

    def test_phone_with_letter_tag_matches(self):
        for ref in ("0700000091LN", "0700000091 ln"):
            self.assertEqual(self._match(ref), (self.loan, "phone"), ref)

    def test_phone_stored_in_local_format_still_matches(self):
        TenantUser.objects.filter(pk=self.member.tenant_user_id).update(phone_number="0700000091")
        self.assertEqual(self._match("+256700000091"), (self.loan, "phone"))

    def test_real_msisdn(self):
        for msisdn in ("256700000091", "+256700000091", "0700000091"):
            self.assertEqual(self._match("junk", msisdn), (self.loan, "msisdn"), msisdn)

    def test_hashed_msisdn(self):
        for form in ("256700000091", "+256700000091", "0700000091"):
            self.assertEqual(self._match("junk", _sha(form)), (self.loan, "msisdn_hash"), form)
        self.assertEqual(self._match("", _sha("256700000091").upper()), (self.loan, "msisdn_hash"))

    def test_hash_of_someone_else(self):
        self.assertEqual(self._match("junk", _sha("256799999999")), (None, None))

    def test_account_number_wins_over_payer(self):
        # Account names Grace (no open loan); paid from the borrower's phone → not guessed.
        self.assertEqual(self._match("12345678", _sha("256700000091")), (None, "id_number"))

    def test_member_without_open_loan(self):
        self.assertEqual(self._match("0700000092"), (None, "phone"))

    def test_shared_id_number_is_left_unmatched(self):
        self.other.id_number = "30111222"
        self.other.save(update_fields=["id_number"])
        self.assertEqual(self._match("30111222"), (None, "id_number"))

    def test_shared_phone_is_left_unmatched(self):
        TenantUser.objects.filter(pk=self.other.tenant_user_id).update(phone_number="+256700000091")
        self.assertEqual(self._match("0700000091"), (None, "phone"))
        self.assertEqual(self._match("junk", _sha("256700000091")), (None, "msisdn_hash"))

    def test_bare_nine_digits_is_not_a_phone(self):
        self.assertEqual(self._match("700000091"), (None, None))


class SuggestMembersTests(_ReconFixture):

    def test_hashed_payer_and_typed_phone_are_suggested(self):
        item = recon.record_unmatched_c2b(self._c2b("500", bill_ref="junk", phone=_sha("254700000092")))
        self.assertIn(self.other, [m for m, _ in recon.suggest_members(item)])

        item = recon.record_unmatched_c2b(self._c2b("500", bill_ref="0700000091", phone=_sha("254799999999")))
        self.assertIn(self.member, [m for m, _ in recon.suggest_members(item)])
