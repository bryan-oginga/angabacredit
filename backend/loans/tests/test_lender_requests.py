# loans/tests/test_lender_requests.py
"""
Features asked for by lenders: staff-sent M-Pesa prompts, uploading a file of
payments (MTN MoMo statement / template), the CBK reports and the downloadable
System Audit & Compliance Report.
"""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIRequestFactory, force_authenticate

from finance.models.general_ledger import GeneralLedger
from finance.models.mpesa_stk_transaction import MpesaSTKTransaction
from loans.models.loan_audit_log import LoanAuditLog
from loans.tests.test_reconciliation import _ReconFixture
from settings.utils import tenant_localdate

D = Decimal
STK = "integrations.services.mpesa_stk_service.MpesaSTKService.initiate_stk_push"


class _ApiMixin:
    factory = APIRequestFactory()

    def _call(self, view_cls, method, path, data=None, fmt=None, **kwargs):
        request = getattr(self.factory, method)(path, data or {}, format=fmt)
        force_authenticate(request, user=self.admin.user)
        return view_cls.as_view()(request, **kwargs)

    def _other_loan(self, principal):
        """A loan for the second member (one open loan per member)."""
        member, self.member = self.member, self.other
        try:
            return self._disbursed_loan(principal)
        finally:
            self.member = member


# ── Staff STK push ────────────────────────────────────────────────────────────

class StaffSTKPushTests(_ApiMixin, _ReconFixture):

    def _push(self, loan, **data):
        from loans.api.views.staff_stk_push import StaffSTKPushView
        return self._call(StaffSTKPushView, "post", f"/x/{loan.pk}/", data, fmt="json", pk=loan.pk)

    def _fake_tx(self, loan, phone, amount):
        return MpesaSTKTransaction.objects.create(
            loan_application=loan, member=loan.applicant, phone_number=phone, amount=amount,
            repayment_type="partial", status=MpesaSTKTransaction.TransactionStatus.PROCESSING,
        )

    def test_sends_to_registered_phone_and_audits(self):
        loan = self._disbursed_loan("10000")
        with mock.patch(STK) as push:
            push.side_effect = lambda **kw: self._fake_tx(loan, kw["phone_number"], kw["amount"])
            res = self._push(loan, amount="1500")
        self.assertEqual(res.status_code, 202, res.data)
        self.assertEqual(push.call_args.kwargs["phone_number"], "+254700000091")
        self.assertEqual(push.call_args.kwargs["amount"], D("1500"))
        log = LoanAuditLog.objects.get(loan=loan, event_type=LoanAuditLog.EventType.STK_PUSH_SENT)
        self.assertFalse(log.metadata["other_number"])
        # Nothing hits the ledger until M-Pesa confirms.
        self.assertFalse(GeneralLedger.objects.filter(loan_application=loan, entry_type="CREDIT").exists())

    def test_other_number_is_flagged(self):
        loan = self._disbursed_loan("10000")
        with mock.patch(STK) as push:
            push.side_effect = lambda **kw: self._fake_tx(loan, kw["phone_number"], kw["amount"])
            res = self._push(loan, amount="500", phone="0711222333")
        self.assertEqual(res.status_code, 202, res.data)
        # A local number reads with the workspace's dial code: Uganda's by default.
        self.assertEqual(push.call_args.kwargs["phone_number"], "+256711222333")
        self.assertTrue(LoanAuditLog.objects.get(loan=loan, event_type="stk_push_sent").metadata["other_number"])

    def test_rejects_bad_requests(self):
        loan = self._disbursed_loan("10000")
        with mock.patch(STK) as push:
            self.assertEqual(self._push(loan, amount="99999999").status_code, 400)   # above balance
            self.assertEqual(self._push(loan, amount="100.50").status_code, 400)     # cents
            self.assertEqual(self._push(loan, amount="100", phone="12").status_code, 400)
            push.assert_not_called()

    def test_status_endpoint(self):
        from loans.api.views.staff_stk_push import StaffSTKStatusView
        loan = self._disbursed_loan("10000")
        tx = self._fake_tx(loan, "+254700000091", D("100"))
        res = self._call(StaffSTKStatusView, "get", "/x/", id=tx.pk)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["status"], "processing")


# ── Payment upload ────────────────────────────────────────────────────────────

MTN_STATEMENT = """Statement for:,Test Lender
Period:,01-11-2026 - 05-11-2026

Id,External Transaction Id,Date,Status,Type,Provider Category,Note,From,From Name,To,To Name,Amount,Currency,Fee,Balance
5000000001,,{d} 10:00:00,SUCCESSFUL,PAYMENT,,{ref},FRI:256700000091/MSISDN,ACC BORROWER,FRI:256700000001/MSISDN,Test Lender,"1,000.00",UGX,0,5000
5000000002,,{d} 11:00:00,SUCCESSFUL,PAYMENT,,12345678,FRI:256700000092/MSISDN,GRACE,FRI:256700000001/MSISDN,Test Lender,500.00,UGX,0,5500
5000000003,,{d} 12:00:00,SUCCESSFUL,TRANSFER,,,FRI:256700000001/MSISDN,Test Lender,FRI:256700000555/MSISDN,SUPPLIER,-2000.00,UGX,0,3500
5000000004,,{d} 13:00:00,FAILED,PAYMENT,,{ref},FRI:256700000091/MSISDN,ACC BORROWER,FRI:256700000001/MSISDN,Test Lender,700.00,UGX,0,3500
5000000005,,{d} 14:00:00,SUCCESSFUL,PAYMENT,,NOBODY99,,,FRI:256700000001/MSISDN,Test Lender,300.00,UGX,0,3800
"""


class PaymentUploadTests(_ApiMixin, _ReconFixture):

    def _upload(self, text, dry_run):
        from loans.api.views.payment_upload import PaymentUploadView
        f = SimpleUploadedFile("statement.csv", text.encode(), content_type="text/csv")
        return self._call(PaymentUploadView, "post", "/x/",
                          {"file": f, "dry_run": "true" if dry_run else "false"}, fmt="multipart")

    def _statement(self, loan):
        return MTN_STATEMENT.format(d=tenant_localdate().isoformat(), ref=loan.application_ref)

    def test_mtn_momo_statement_preview_post_and_reupload(self):
        loan = self._disbursed_loan("10000")
        other_loan = self._other_loan("5000")
        text = self._statement(loan)

        preview = self._upload(text, dry_run=True)
        self.assertEqual(preview.status_code, 200, preview.data)
        rows = {r["row"]: r for r in preview.data["rows"]}
        s = preview.data["summary"]
        self.assertEqual((s["valid"], s["skipped"], s["errors"]), (2, 2, 1), preview.data["rows"])
        self.assertEqual(D(s["amount"]), D("1500"))
        by_status = sorted((r["loan_number"], r["status"]) for r in rows.values())
        self.assertIn((loan.application_ref, "valid"), by_status)
        self.assertIn((other_loan.application_ref, "valid"), by_status)          # matched by ID number
        self.assertFalse(GeneralLedger.objects.filter(ledger_origin="manual_repayment").exists())

        posted = self._upload(text, dry_run=False)
        self.assertEqual(posted.data["summary"]["imported"], 2, posted.data["rows"])
        self.assertEqual(self._paid(loan), D("1000"))
        self.assertEqual(self._paid(other_loan), D("500"))
        self.assertTrue(GeneralLedger.objects.filter(loan_application=loan, reference="5000000001").exists())

        again = self._upload(text, dry_run=False)
        self.assertEqual(again.data["summary"]["imported"], 0)
        self.assertEqual(self._paid(loan), D("1000"))                               # not double-counted

    def test_template_download(self):
        from loans.api.views.payment_upload import PaymentUploadTemplateView
        res = self._call(PaymentUploadTemplateView, "get", "/x/")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.content.startswith(b"PK"))                              # xlsx zip


# ── CBK reports + compliance report ──────────────────────────────────────────

def _cbk_on():
    from settings.models.governance_settings import GovernanceSettings
    gov, _ = GovernanceSettings.objects.get_or_create(id=1)
    gov.cbk_reports_enabled = True
    gov.save(update_fields=["cbk_reports_enabled"])


class CBKSwitchTests(_ApiMixin, _ReconFixture):

    def test_off_by_default_and_blocks_the_reports(self):
        from loans.api.views.portfolio_reports import PortfolioReportView
        from loans.services.loan_classification import cbk_reports_enabled
        self.assertFalse(cbk_reports_enabled())
        res = self._call(PortfolioReportView, "get", "/x/", report="cbk-classification")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self._call(PortfolioReportView, "get", "/x/", report="par").status_code, 200)
        _cbk_on()
        self.assertEqual(self._call(PortfolioReportView, "get", "/x/", report="cbk-classification").status_code, 200)

    def test_starter_plan_has_no_cbk_reports_even_when_switched_on(self):
        from loans.api.views.portfolio_reports import PortfolioReportView
        from loans.services.loan_classification import cbk_reports_enabled
        from settings.models.tenant_features import TenantFeatures
        _cbk_on()
        tf = TenantFeatures.for_tenant()
        tf.features = {**tf.features, "cbk_reporting": False}
        tf.save()
        self.assertFalse(cbk_reports_enabled())
        res = self._call(PortfolioReportView, "get", "/x/", report="cbk-classification")
        self.assertEqual(res.status_code, 403)


class CBKReportTests(_ApiMixin, _ReconFixture):

    def setUp(self):
        super().setUp()
        _cbk_on()

    def _report(self, key, **params):
        from loans.api.views.portfolio_reports import PortfolioReportView
        return self._call(PortfolioReportView, "get", "/x/", params, report=key)

    def test_classification_register_and_summary(self):
        current = self._disbursed_loan("10000")
        late = self._other_loan("20000")
        first = late.repayment_schedule.order_by("due_date").first()
        type(first).objects.filter(pk=first.pk).update(due_date=tenant_localdate() - timedelta(days=100))

        res = self._report("cbk-classification")
        self.assertEqual(res.status_code, 200, getattr(res, "data", None))
        rows = {r["classification"]: r for r in res.data["rows"]}
        self.assertEqual(rows["Normal"]["loans"], 1)
        self.assertEqual(rows["Substandard"]["loans"], 1)
        self.assertEqual(rows["Substandard"]["provision"],
                         (rows["Substandard"]["outstanding"] * D("0.20")).quantize(D("0.01")))

        reg = self._report("cbk-loan-register")
        classes = {r["application_ref"]: r["classification"] for r in reg.data["rows"]}
        self.assertEqual(classes, {current.application_ref: "Normal", late.application_ref: "Substandard"})

        # Columns picked by the user: chosen order, unknown keys ignored.
        picked = self._report("cbk-loan-register", columns="classification,application_ref,nope")
        self.assertEqual([c["key"] for c in picked.data["columns"]], ["classification", "application_ref"])

        summary = self._report("cbk-summary")
        metrics = {r["metric"]: r for r in summary.data["rows"]}
        self.assertEqual(metrics["Loans disbursed"]["count"], 2)
        self.assertEqual(metrics["Non-performing loans"]["count"], 1)

        for key in ("cbk-classification", "cbk-loan-register", "cbk-summary"):
            self.assertEqual(self._report(key, format="excel").status_code, 200, key)

    def test_compliance_report_pdf(self):
        from tenantaudit.api.views.compliance_report_view import ComplianceReportView
        loan = self._disbursed_loan("10000")
        self._repay(loan, "1000")
        self.admin.first_name = "R&D <Admin>"          # must be escaped in the PDF markup
        self.admin.save(update_fields=["first_name"])
        res = self._call(ComplianceReportView, "get", "/x/")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.content.startswith(b"%PDF"))


class LoanClassificationSettingsTests(_ApiMixin, _ReconFixture):

    def setUp(self):
        super().setUp()
        _cbk_on()

    def test_cbk_defaults_match_the_guideline(self):
        from loans.services.loan_classification import classify, get_bands
        bands = get_bands()
        self.assertEqual([(b.label, b.from_days, b.rate) for b in bands], [
            ("Normal", 0, D("1")), ("Watch", 30, D("3")), ("Substandard", 91, D("20")),
            ("Doubtful", 181, D("100")), ("Loss", 361, D("100")),
        ])
        self.assertEqual(classify(29, bands).label, "Normal")
        self.assertEqual(classify(30, bands).label, "Watch")
        self.assertEqual(classify(90, bands).label, "Watch")
        self.assertEqual(classify(91, bands).label, "Substandard")
        self.assertEqual(classify(400, bands).label, "Loss")

    def test_custom_bands_drive_the_reports(self):
        from loans.api.views.portfolio_reports import PortfolioReportView
        from settings.api.serializers.organization_serializer import GovernanceSettingsSerializer
        from settings.models.governance_settings import GovernanceSettings
        gov, _ = GovernanceSettings.objects.get_or_create(id=1)

        bad = GovernanceSettingsSerializer(gov, data={"loan_classification": [
            {"label": "A", "from_days": 5, "provision_pct": 1}, {"label": "B", "from_days": 3, "provision_pct": 1},
        ]}, partial=True)
        self.assertFalse(bad.is_valid())

        ok = GovernanceSettingsSerializer(gov, data={"loan_classification": [
            {"label": "Performing", "from_days": 0, "provision_pct": "2"},
            {"label": "Non-performing", "from_days": 60, "provision_pct": "50", "non_performing": True},
        ]}, partial=True)
        self.assertTrue(ok.is_valid(), ok.errors)
        ok.save()

        late = self._disbursed_loan("10000")
        first = late.repayment_schedule.order_by("due_date").first()
        type(first).objects.filter(pk=first.pk).update(due_date=tenant_localdate() - timedelta(days=70))
        res = self._call(PortfolioReportView, "get", "/x/", report="cbk-classification")
        rows = {r["classification"]: r for r in res.data["rows"]}
        self.assertEqual(list(rows), ["Performing", "Non-performing"])
        self.assertEqual(rows["Non-performing"]["loans"], 1)
        self.assertEqual(rows["Non-performing"]["rate"], D("50.00"))
        self.assertEqual(res.data["summary"]["cards"][1]["value"], rows["Non-performing"]["outstanding"])


# ── Additional charges on one loan ────────────────────────────────────────────

class ExtraFeesTests(_ApiMixin, _ReconFixture):

    def _loan_with(self, fees, principal="10000"):
        from loans.models.loan_application import LoanApplication
        from loans.services.approval_service import LoanApprovalService
        from loans.services.disbursement_service import LoanDisbursementService
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=D(principal), extra_fees=fees)
        LoanApprovalService.approve(loan, approved_by=self.admin)
        LoanDisbursementService.disburse(loan, enqueue=False, disbursed_by=self.admin)
        loan.refresh_from_db()
        return loan

    def test_repaid_and_deducted_charges(self):
        plain = self._other_loan("10000")
        loan = self._loan_with([
            {"name": "Insurance", "type": "percent", "value": "2", "deduct": False},   # 200, repaid
            {"name": "Valuation", "type": "fixed", "value": "1000", "deduct": True},   # 1000, off the payout
        ])
        amounts = {f["name"]: (D(f["amount"]), f["deduct"]) for f in loan.extra_fees}
        self.assertEqual(amounts, {"Insurance": (D("200.00"), False), "Valuation": (D("1000.00"), True)})
        self.assertEqual(loan.total_repayment, plain.total_repayment + D("200"))
        self.assertEqual(loan.disbursement_amount, plain.disbursement_amount - D("1000"))
        scheduled = sum((r.amount_due for r in loan.repayment_schedule.all()), D("0"))
        self.assertEqual(scheduled, loan.total_repayment)
        self.assertEqual(loan.outstanding_balance, loan.total_repayment)

    def test_full_payout_products_add_every_charge_to_repayment(self):
        self.product.disbursement_type = "full"
        self.product.save(update_fields=["disbursement_type"])
        loan = self._loan_with([{"name": "CRB check", "type": "fixed", "value": "150", "deduct": True}])
        self.assertFalse(loan.extra_fees[0]["deduct"])
        self.assertEqual(loan.disbursement_amount, D("10000.00"))

    def test_validation(self):
        from loans.services.extra_fees import validate_extra_fees
        for bad in ([{"name": "", "value": "10"}], [{"name": "X", "value": "0"}],
                    [{"name": "X", "type": "percent", "value": "150"}], "nope"):
            with self.assertRaises(ValueError):
                validate_extra_fees(bad)
        self.assertEqual(validate_extra_fees([{"name": " Ins ", "value": "5"}])[0],
                         {"name": "Ins", "type": "fixed", "value": "5.00", "deduct": False})

    def test_preview_includes_charges(self):
        from loans.api.views.loan_calculator import LoanCalculationPreviewView
        res = self._call(LoanCalculationPreviewView, "post", "/x/", {
            "loan_product": self.product.pk, "principal_amount": "10000",
            "extra_fees": [{"name": "Insurance", "type": "fixed", "value": "300"}],
        }, fmt="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["extra_fees"][0]["amount"], "300.00")
