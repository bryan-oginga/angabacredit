"""
/portal/loans/apply/ — a client applies for a loan from the web portal.
Refused for mobile-app tokens (the Play listing has no loan applications).
"""
from decimal import Decimal

from portal.test_mobile_app import PASSWORD, _MobileFixture


class MemberLoanApplyTests(_MobileFixture):

    def setUp(self):
        super().setUp()
        from members.models.member_access_channel import AccessChannel, MemberAccessChannel
        MemberAccessChannel.objects.update_or_create(
            member=self.member, channel=AccessChannel.WEB, defaults={"is_enabled": True},
        )

    def _web_token(self):
        from django.db import connection
        response = self._public_post("/api/v1/auth/identity-login/",
                                     {"identifier": "0700000301", "password": PASSWORD, "channel": "WEB"})
        connection.set_tenant(self.tenant)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["access"]

    def test_lists_products_capped_at_the_loan_limit(self):
        self.member.loan_limit = Decimal("50000.00")
        self.member.save(update_fields=["loan_limit"])
        response = self._call("get", "/api/v1/portal/loans/apply/", self._web_token())
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertTrue(body["can_apply"])
        product = next(p for p in body["products"] if p["id"] == self.product.id)
        self.assertEqual(Decimal(str(product["max_amount"])), Decimal("50000.00"))
        self.assertTrue(product["eligible"])

    def test_collateral_products_are_not_offered(self):
        self.product.collateral_type = "vehicle"
        self.product.collateral_required = True
        self.product.save()
        body = self._call("get", "/api/v1/portal/loans/apply/", self._web_token()).json()
        self.assertFalse(any(p["id"] == self.product.id for p in body["products"]))

    def test_apply_creates_a_pending_loan_for_the_signed_in_client(self):
        from loans.models.loan_application import LoanApplication
        response = self._call("post", "/api/v1/portal/loans/apply/", self._web_token(), {
            "loan_product": self.product.id, "principal_amount": "5000",
            # Ignored: the client can't set their own rate or apply for someone else.
            "interest_rate": "0", "applicant": 999,
        })
        self.assertEqual(response.status_code, 201, response.content)
        loan = LoanApplication.objects.get(pk=response.json()["id"])
        self.assertEqual(loan.applicant_id, self.member.pk)
        self.assertEqual(loan.loan_status, "Pending")
        self.assertEqual(loan.interest_rate, self.product.interest_rate)

    def test_second_application_while_one_is_pending_is_refused(self):
        token = self._web_token()
        payload = {"loan_product": self.product.id, "principal_amount": "5000"}
        self.assertEqual(self._call("post", "/api/v1/portal/loans/apply/", token, payload).status_code, 201)
        response = self._call("post", "/api/v1/portal/loans/apply/", token, payload)
        self.assertEqual(response.status_code, 400)
        self.assertIn("pending", response.json()["detail"].lower())

    def test_over_the_limit_is_refused(self):
        response = self._call("post", "/api/v1/portal/loans/apply/", self._web_token(), {
            "loan_product": self.product.id, "principal_amount": "150000",
        })
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.json()["detail"])

    def test_governance_switch_closes_online_applications(self):
        from loans.models.loan_application import LoanApplication
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(id=1, defaults={"allow_online_loan_applications": False})
        token = self._web_token()
        body = self._call("get", "/api/v1/portal/loans/apply/", token).json()
        self.assertFalse(body["applications_open"])
        self.assertEqual(body["products"], [])
        response = self._call("post", "/api/v1/portal/loans/apply/", token,
                              {"loan_product": self.product.id, "principal_amount": "5000"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(LoanApplication.objects.filter(applicant=self.member).exists())

    def test_unknown_product_is_refused(self):
        response = self._call("post", "/api/v1/portal/loans/apply/", self._web_token(),
                              {"loan_product": "abc", "principal_amount": "5000"})
        self.assertEqual(response.status_code, 400)

    def test_mobile_app_token_is_refused(self):
        from loans.models.loan_application import LoanApplication
        token = self._member_token()
        self.assertEqual(self._call("get", "/api/v1/portal/loans/apply/", token).status_code, 403)
        response = self._call("post", "/api/v1/portal/loans/apply/", token,
                              {"loan_product": self.product.id, "principal_amount": "5000"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(LoanApplication.objects.filter(applicant=self.member).exists())
