"""
Partner API onboarding: a lender's website uploads KYC files and loan
documents, adds collateral, and sends M-Pesa prompts.
"""
import shutil
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings

from loans.models.loan_document import LoanDocument
from partner_api.tests.test_partner_api import BASE, _PartnerFixture

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class PartnerOnboardingTests(_PartnerFixture):

    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)

    def upload(self, path, name="id.png", content=PNG, **fields):
        return Client().post(
            f"{BASE}{path}", data={"file": SimpleUploadedFile(name, content), **fields},
            HTTP_AUTHORIZATION=f"Api-Key {self.raw}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )

    def test_kyc_slot_upload_fills_the_client_record(self):
        r = self.upload(f"/members/{self.member.pk}/documents/", kind="id_front")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["kyc"]["id_front"])
        self.member.refresh_from_db()
        self.assertTrue(self.member.id_document_front)

        r = self.upload(f"/members/{self.member.pk}/documents/", kind="passport_photo", name="me.pdf")
        self.assertEqual(r.status_code, 400)          # photos must be images

    def test_category_upload_adds_a_document(self):
        r = self.upload(f"/members/{self.member.pk}/documents/", kind="payslip", name="slip.pdf", title="Oct payslip")
        self.assertEqual(r.status_code, 201, r.content)
        doc = LoanDocument.objects.get()
        self.assertEqual((doc.category, doc.imported_from, doc.loan_id), ("payslip", "API", None))
        r = self.upload(f"/members/{self.member.pk}/documents/", kind="nonsense")
        self.assertEqual(r.status_code, 400)
        r = self.upload(f"/members/{self.member.pk}/documents/", kind="payslip", name="run.exe")
        self.assertEqual(r.status_code, 400)

    def test_collateral_and_its_scan(self):
        loan = self.disbursed_loan()
        r = self.call("post", f"/loans/{loan.pk}/collateral/", {"name": "Samsung TV", "type": "other",
                                                                 "custody": "released"})
        self.assertEqual(r.status_code, 400)          # custody is staff's call
        r = self.call("post", f"/loans/{loan.pk}/collateral/", {"name": "Samsung TV", "type": "other",
                                                                 "serial_number": "SN-1",
                                                                 "valuation": "450000"})
        self.assertEqual(r.status_code, 201, r.content)
        cid = r.json()["id"]

        r = self.upload(f"/loans/{loan.pk}/documents/", name="logbook.pdf", category="logbook", collateral=cid)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["collateral"], cid)
        self.assertNotIn("download_url", r.json())
        self.assertEqual(len(self.call("get", f"/loans/{loan.pk}/documents/").json()), 1)

    def pending_loan(self):
        from decimal import Decimal
        from loans.models.loan_application import LoanApplication
        return LoanApplication.objects.create(applicant=self.member, loan_product=self.product,
                                              principal_amount=Decimal("10000"))

    def test_collateral_with_its_photos_in_one_call(self):
        loan = self.pending_loan()
        r = Client().post(
            f"{BASE}/loans/{loan.pk}/collateral/",
            data={"name": "Samsung TV", "type": "other", "serial_number": "SN-9", "valuation": "45000",
                  "photo": [SimpleUploadedFile("front.png", PNG), SimpleUploadedFile("back.png", PNG)],
                  "logbook": SimpleUploadedFile("logbook.pdf", b"%PDF-1.4")},
            HTTP_AUTHORIZATION=f"Api-Key {self.raw}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual(sorted(d["category"] for d in body["documents"]), ["logbook", "photo", "photo"])
        self.assertTrue(all(d["collateral"] == body["id"] for d in body["documents"]))

        # one more photo onto that item, then correct a detail while Pending
        r = self.upload(f"/loans/{loan.pk}/collateral/{body['id']}/documents/", name="side.png")
        self.assertEqual((r.status_code, r.json()["category"]), (201, "photo"))
        r = self.call("patch", f"/loans/{loan.pk}/collateral/{body['id']}/", {"colour": "Silver"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["colour"], len(r.json()["documents"])), ("Silver", 4))
        r = self.call("patch", f"/loans/{loan.pk}/collateral/{body['id']}/", {"custody": "released"})
        self.assertEqual(r.status_code, 400)          # custody is still staff's call

    def test_collateral_rejects_unknown_file_parts(self):
        loan = self.pending_loan()
        r = Client().post(
            f"{BASE}/loans/{loan.pk}/collateral/",
            data={"name": "TV", "type": "electronics", "selfie": SimpleUploadedFile("x.png", PNG)},
            HTTP_AUTHORIZATION=f"Api-Key {self.raw}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(r.status_code, 400)
        self.assertFalse(loan.collateral.exists())

    def test_collateral_edits_stop_after_approval(self):
        loan = self.disbursed_loan()
        r = self.call("post", f"/loans/{loan.pk}/collateral/", {"name": "Fridge", "type": "other",
                                                                 "serial_number": "SN-2", "valuation": "30000"})
        self.assertEqual(r.status_code, 201, r.content)
        r = self.call("patch", f"/loans/{loan.pk}/collateral/{r.json()['id']}/", {"colour": "White"})
        self.assertEqual(r.status_code, 400)

    def test_guarantor_with_their_id(self):
        loan = self.pending_loan()
        r = Client().post(
            f"{BASE}/loans/{loan.pk}/guarantors/",
            data={"full_name": "John Guarantor", "phone_number": "+254700000999", "national_id": "12345678",
                  "guaranteed_amount": "5000", "id_document": SimpleUploadedFile("gid.png", PNG)},
            HTTP_AUTHORIZATION=f"Api-Key {self.raw}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual((body["full_name"], body["guaranteed_amount"]), ("John Guarantor", "5000.00"))
        self.assertEqual(body["files"], {"id_document": True, "secondary_document": False, "other_document": False})

        r = Client().patch(
            f"{BASE}/loans/{loan.pk}/guarantors/{body['id']}/",
            data={"business_name": "Mama Mboga"}, content_type="application/json",
            HTTP_AUTHORIZATION=f"Api-Key {self.raw}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(self.call("get", f"/loans/{loan.pk}/guarantors/").json()), 1)

        r = self.call("post", f"/loans/{loan.pk}/guarantors/", {"email": "x@example.com"})
        self.assertEqual(r.status_code, 400)          # needs a name, phone or ID number

    def test_scopes_apply(self):
        from partner_api.models import ApiKey
        _, raw = ApiKey.generate(name="Read only", scopes=["members:read"], created_by=self.admin)
        r = Client().post(
            f"{BASE}/members/{self.member.pk}/documents/",
            data={"file": SimpleUploadedFile("id.png", PNG), "kind": "id_front"},
            HTTP_AUTHORIZATION=f"Api-Key {raw}", HTTP_X_TENANT=self.schema,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(r.status_code, 403)

    def test_stk_push(self):
        loan = self.disbursed_loan()
        r = self.call("post", f"/loans/{loan.pk}/stk-push/", {"amount": "500.50"})
        self.assertEqual(r.status_code, 400)          # whole shillings only
        with mock.patch("integrations.services.mpesa_stk_service.MpesaSTKService.initiate_stk_push",
                        side_effect=ValueError("no paybill")):
            r = self.call("post", f"/loans/{loan.pk}/stk-push/", {"amount": "500"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("M-Pesa isn't set up", r.json()["detail"])
