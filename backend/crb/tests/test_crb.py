"""
CRB checks (crb app).

A check needs the client's consent and an ID number; a report is saved with
its score and listing, written to the loan's audit trail and sets the
client's CRB status; a recent report is reused instead of paying again; a
bureau failure is recorded, not raised. Each bureau's answer is read into the
same shape (Metropol's own tests are in test_metropol).
"""
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate

from crb.models import CRBConnection, CreditCheck
from crb.providers.base import CreditReport, ProviderError
from crb.providers.creditinfo import CreditinfoProvider
from crb.providers.transunion import TransUnionProvider
from crb.providers.base import xml_to_dict
from crb.services import checks as svc
from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.tests.test_accounting import _LoanFixture

FETCH = "crb.providers.metropol.MetropolProvider.fetch_report"


class _CRBFixture(_LoanFixture):

    def setUp(self):
        super().setUp()
        self.member.id_number = "30111222"
        self.member.save(update_fields=["id_number"])
        self.conn = CRBConnection(provider="metropol", is_default=True)
        self.conn.credentials = {"public_key": "PUB", "private_key": "PRIV", "environment": "sandbox"}
        self.conn.save()
        self.loan = LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("20000"),
        )

    @staticmethod
    def _report(**kw):
        base = dict(score=612, grade="B", open_accounts=3, non_performing_accounts=1,
                    total_arrears=Decimal("4500.00"), reference="MTR-1")
        base.update(kw)
        return CreditReport(**base).finalise()


class RunCheckTests(_CRBFixture):

    def test_consent_required(self):
        with mock.patch(FETCH) as fetch:
            with self.assertRaises(ValidationError):
                svc.run_check(member=self.member, by=self.admin, consent=False)
            fetch.assert_not_called()
        self.assertFalse(CreditCheck.objects.exists())

    def test_id_number_required(self):
        self.member.id_number = ""
        self.member.save(update_fields=["id_number"])
        with self.assertRaises(ValidationError):
            svc.run_check(member=self.member, by=self.admin, consent=True)

    def test_no_bureau_connected(self):
        self.conn.delete()
        with self.assertRaises(ValidationError):
            svc.run_check(member=self.member, by=self.admin, consent=True)

    def test_report_saved_on_loan_file(self):
        with mock.patch(FETCH, return_value=self._report()) as fetch:
            check, reused = svc.run_check(member=self.member, by=self.admin, consent=True, loan=self.loan)
        self.assertFalse(reused)
        subject = fetch.call_args[0][0]
        self.assertEqual(subject.identity_number, "30111222")
        self.assertEqual(subject.loan_amount, Decimal("20000.00"))
        self.assertEqual(check.status, CreditCheck.Status.SUCCESS)
        self.assertEqual((check.score, check.grade, check.listing), (612, "B", "negative"))
        self.assertTrue(check.consent_confirmed)
        self.assertIn("score 612", check.summary)
        self.member.refresh_from_db()
        self.assertEqual(self.member.CRB_status, "Negative")
        log = LoanAuditLog.objects.get(loan=self.loan, event_type=LoanAuditLog.EventType.CRB_CHECK)
        self.assertEqual(log.metadata["credit_check_id"], check.pk)

    def test_recent_report_reused_unless_forced(self):
        with mock.patch(FETCH, return_value=self._report(non_performing_accounts=0)) as fetch:
            first, _ = svc.run_check(member=self.member, by=self.admin, consent=True)
            again, reused = svc.run_check(member=self.member, by=self.admin, consent=True, loan=self.loan)
            self.assertEqual(fetch.call_count, 1)
            self.assertTrue(reused)
            self.assertEqual(again.pk, first.pk)
            again.refresh_from_db()
            self.assertEqual(again.loan_id, self.loan.pk)       # attached to the loan it was reused for
            fresh, reused = svc.run_check(member=self.member, by=self.admin, consent=True, force=True)
            self.assertEqual(fetch.call_count, 2)
            self.assertFalse(reused)
        self.member.refresh_from_db()
        self.assertEqual(self.member.CRB_status, "Positive")

    def test_bureau_failure_recorded_not_raised(self):
        with mock.patch(FETCH, side_effect=ProviderError("Metropol refused the API keys.")):
            check, _ = svc.run_check(member=self.member, by=self.admin, consent=True, loan=self.loan)
        self.assertEqual(check.status, CreditCheck.Status.FAILED)
        self.assertIn("refused", check.error)
        self.assertFalse(LoanAuditLog.objects.filter(event_type=LoanAuditLog.EventType.CRB_CHECK).exists())
        # a failed check is never reused
        with mock.patch(FETCH, return_value=self._report()) as fetch:
            svc.run_check(member=self.member, by=self.admin, consent=True)
            fetch.assert_called_once()

    def test_not_found_is_a_result(self):
        with mock.patch(FETCH, return_value=CreditReport(found=False)):
            check, _ = svc.run_check(member=self.member, by=self.admin, consent=True)
        self.assertEqual(check.status, CreditCheck.Status.NOT_FOUND)
        self.assertIn("no credit record", check.summary)

    def test_loan_of_another_client_refused(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        other = Member.objects.create(tenant_user=TenantUser.objects.create_member(
            first_name="Other", last_name="Client", phone_number="+254700000099"))
        with self.assertRaises(ValidationError):
            svc.run_check(member=other, by=self.admin, consent=True, loan=self.loan, identity_number="1")

    def test_manual_record(self):
        check = svc.record_manual(member=self.member, by=self.admin, provider="transunion", consent=True,
                                  loan=self.loan, score=700, listing="positive", note="From the TU portal")
        self.assertEqual(check.source, CreditCheck.Source.MANUAL)
        self.assertEqual(check.status, CreditCheck.Status.SUCCESS)
        self.assertIn("recorded from the bureau's portal", check.summary)
        self.assertTrue(LoanAuditLog.objects.filter(loan=self.loan, event_type="crb_check").exists())


class ProviderTests(_CRBFixture):

    def test_transunion_parse(self):
        xml = """<S:Envelope xmlns:S="http://schemas.xmlsoap.org/soap/envelope/"><S:Body>
          <ns2:getProduct103Response xmlns:ns2="http://ws.crbws.transunion.ke.co/"><return>
            <responseCode>200</responseCode><scoreOutput><positiveScore>645</positiveScore><grade>BB</grade></scoreOutput>
            <summary><npaAccounts>0</npaAccounts><openAccounts>4</openAccounts></summary><crn>TU99</crn>
          </return></ns2:getProduct103Response></S:Body></S:Envelope>"""
        r = TransUnionProvider.parse(xml_to_dict(xml))
        self.assertEqual((r.score, r.grade, r.open_accounts, r.listing, r.reference), (645, "BB", 4, "positive", "TU99"))
        nf = TransUnionProvider.parse(xml_to_dict(
            "<Envelope><Body><r><responseCode>102</responseCode></r></Body></Envelope>"))
        self.assertFalse(nf.found)

    def test_creditinfo_parse(self):
        xml = """<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>
          <GetCustomReportResponse xmlns="http://creditinfo.com/CB5"><GetCustomReportResult>
            <CIP><Record><Score>571</Score><Grade>C2</Grade></Record></CIP>
            <ContractSummary><NumberOfOpenContracts>2</NumberOfOpenContracts>
            <NonPerformingContracts>1</NonPerformingContracts><TotalPastDueAmount>1,200.50</TotalPastDueAmount>
            </ContractSummary></GetCustomReportResult></GetCustomReportResponse></s:Body></s:Envelope>"""
        r = CreditinfoProvider.parse(xml_to_dict(xml))
        self.assertEqual((r.score, r.grade, r.open_accounts, r.listing), (571, "C2", 2, "negative"))
        self.assertEqual(r.total_arrears, Decimal("1200.50"))


class ApiTests(_CRBFixture):
    factory = APIRequestFactory()

    def _post(self, view, data, user):
        request = self.factory.post("/x/", data, format="json")
        force_authenticate(request, user=user.user)
        return view.as_view()(request)

    def test_officer_needs_crb_permission(self):
        from crb.api.views import CheckListView
        from settings.models.tenant_features import TenantFeatures
        from tenant_accounts.models.tenant_user import TenantUser
        tf = TenantFeatures.for_tenant()        # single-branch lender: officers aren't branch-scoped
        tf.features = {**tf.features, "multi_branch": False, "officer_assignment": False}
        tf.save()
        officer = TenantUser.objects.create_loan_officer(
            first_name="Lo", last_name="Officer", phone_number="+254700000095", password="TestPass123!")
        officer.permissions = {"loans": ["view", "add"]}
        officer.save(update_fields=["permissions"])
        with mock.patch(FETCH, return_value=self._report()):
            res = self._post(CheckListView, {"member": self.member.pk, "consent": True}, officer)
            self.assertEqual(res.status_code, 403)
            officer.permissions = {"loans": ["view", "add", "crb_check"]}
            officer.save(update_fields=["permissions"])
            res = self._post(CheckListView, {"member": self.member.pk, "consent": True}, officer)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["score"], 612)

    def test_connection_secrets_masked(self):
        from crb.api.serializers import CRBConnectionSerializer
        data = CRBConnectionSerializer(self.conn).data
        self.assertEqual(data["credentials"]["public_key"], "PUB")
        self.assertNotEqual(data["credentials"]["private_key"], "PRIV")
        ser = CRBConnectionSerializer(self.conn, data={"credentials": {"public_key": "PUB2", "private_key": "",
                                                                      "environment": "live"}}, partial=True)
        self.assertTrue(ser.is_valid(), ser.errors)
        ser.save()
        self.conn.refresh_from_db()
        self.assertEqual(self.conn.credentials["private_key"], "PRIV")    # blank secret keeps the saved one
        self.assertEqual(self.conn.credentials["environment"], "live")

