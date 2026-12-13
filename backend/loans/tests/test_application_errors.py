"""A refused loan application says why, and a crash gives a reference instead of an HTML page."""
import json
from unittest.mock import patch

from members.models import Member

from .test_product_categories import PHONE, ItemTypeTests as _ItemTypes

URL = "/api/v1/loans/loan-applications/add/"


class ApplicationErrorTests(_ItemTypes):

    def _post(self, **extra):
        c = self._client()
        c.raise_request_exception = False
        return c.post(URL, json.dumps({
            "applicant": self.members[0].pk, "loan_product": self.electronics.pk, "principal_amount": "10000",
            "product_category": self.types["Phone"].pk, "collateral": [PHONE], **extra}), content_type="application/json")

    def test_rule_checked_on_save_is_shown(self):
        Member.objects.filter(pk=self.members[0].pk).update(loan_limit=0)
        r = self._post()
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn("exceeds the member's loan limit", r.json()["readable"])

    def test_existing_client_as_guarantor(self):
        # Crashed for every lender: the view never set request.tenant_user (Basiima, 8 Dec 2026).
        r = self._post(guarantor={"alt_phone": ""}, guarantor_member=self.members[1].pk)
        self.assertEqual(r.status_code, 201, r.content)
        from loans.models import LoanGuarantor
        self.assertEqual(LoanGuarantor.objects.get(loan_application_id=r.json()["data"]["id"]).member, self.members[1])

    def test_crash_gives_a_reference_not_the_exception(self):
        for target in ("loans.api.serializers.add_loan_serializer.AddLoanApplicationSerializer.validate",
                       "loans.api.serializers.add_loan_serializer.AddLoanApplicationSerializer.create"):
            with patch(target, side_effect=RuntimeError("secret detail")):
                r = self._post()
            self.assertEqual(r.status_code, 500)
            self.assertIn(r.json()["error_ref"], r.json()["message"])
            self.assertNotIn("secret detail", r.content.decode())
