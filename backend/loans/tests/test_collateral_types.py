"""
Collateral types: the built-in list plus the lender's own, each with its fields
(built-in per type + custom fields), driving the client's collateral register
(members.MemberCollateral — values, status, details, photos) and loan collateral.
"""
import io
import json
from decimal import Decimal as D

from django.core.files.uploadedfile import SimpleUploadedFile

from insights.tests import _MigratedTenantTestCase
from loans.models import CollateralType, CustomField, LoanProduct


def _png(name="p.png"):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "green").save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


class _Fixture(_MigratedTenantTestCase):

    def setUp(self):
        from members.models import Member
        from tenant_accounts.models.tenant_user import TenantUser
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Ct", last_name="Admin", phone_number="+254700000160",
            email="ct.admin@example.com", password="TestPass123!")
        self.member = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Client", last_name="One",
                                                         phone_number="+254700000161"),
            credit_score=90, loan_limit=D("500000"), is_activated=True)

    def client_(self):
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        return Client(HTTP_X_TENANT=connection.schema_name, HTTP_HOST="localhost",
                      HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")

    def post(self, c, url, data):
        return c.post(url, json.dumps(data), content_type="application/json")

    def patch(self, c, url, data):
        return c.patch(url, json.dumps(data), content_type="application/json")


class CollateralTypeTests(_Fixture):

    def test_builtin_types_listed_with_their_fields(self):
        data = self.client_().get("/api/v1/loans/collateral-types/").json()
        keys = [t["key"] for t in data["types"]]
        self.assertEqual(keys[:6], ["vehicle", "land", "electronics", "household", "business", "other"])
        vehicle = data["types"][0]
        self.assertIn("logbook_number", [f["field"] for f in vehicle["fields"]])
        land = next(t for t in data["types"] if t["key"] == "land")
        self.assertEqual(land["serial_label"], "Title no.")
        self.assertIn("forced_sale_value", [f["field"] for f in data["standard_fields"]])
        self.assertIn("repossessed", [k for k, _ in data["statuses"]])

    def test_add_custom_type_with_its_own_field(self):
        c = self.client_()
        r = self.post(c, "/api/v1/loans/collateral-types/", {"label": "Livestock"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["key"], "livestock")
        self.assertEqual(self.post(c, "/api/v1/loans/collateral-types/", {"label": "livestock"}).status_code, 400)

        r = self.post(c, "/api/v1/loans/custom-fields/", {
            "entity": "collateral", "label": "Ear tag no.", "collateral_type": "livestock"})
        self.assertEqual(r.status_code, 201, r.content)
        r = self.post(c, "/api/v1/loans/custom-fields/", {
            "entity": "collateral", "label": "Bad", "collateral_type": "nope"})
        self.assertEqual(r.status_code, 400)

        data = c.get("/api/v1/loans/collateral-types/").json()
        livestock = next(t for t in data["types"] if t["key"] == "livestock")
        field = next(f for f in data["custom_fields"] if f["key"] == "ear_tag_no")
        self.assertIn(field["id"], livestock["custom_field_ids"])
        vehicle = next(t for t in data["types"] if t["key"] == "vehicle")
        self.assertNotIn(field["id"], vehicle["custom_field_ids"])

        # Products can be secured on it.
        product = LoanProduct.objects.create(
            name="Livestock Loan", interest_rate=D("5"), loan_duration=6, installment_frequency=30,
            minimum_credit_score=0, loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=D("300000"),
            min_amount=D("1000"), legal_fee_rate=D("0"), processing_fee=D("0"))
        r = self.patch(c, f"/api/v1/loans/loan-products/{product.pk}/update/", {"collateral_type": "livestock"})
        self.assertEqual(r.status_code, 200, r.content)
        r = self.patch(c, f"/api/v1/loans/loan-products/{product.pk}/update/", {"collateral_type": "spaceship"})
        self.assertEqual(r.status_code, 400)

    def test_hide_and_delete(self):
        c = self.client_()
        other = CollateralType.objects.get(key="other")
        self.assertEqual(self.patch(c, f"/api/v1/loans/collateral-types/{other.pk}/", {"is_active": False}).status_code, 400)
        household = CollateralType.objects.get(key="household")
        self.assertEqual(c.delete(f"/api/v1/loans/collateral-types/{household.pk}/").status_code, 400)
        r = self.patch(c, f"/api/v1/loans/collateral-types/{household.pk}/", {"is_active": False})
        self.assertEqual(r.status_code, 200, r.content)
        keys = [t["key"] for t in c.get("/api/v1/loans/collateral-types/").json()["types"]]
        self.assertNotIn("household", keys)

        t = self.post(c, "/api/v1/loans/collateral-types/", {"label": "Shares"}).json()
        self.post(c, "/api/v1/loans/custom-fields/", {"entity": "collateral", "label": "CDS account", "collateral_type": t["key"]})
        r = c.delete(f"/api/v1/loans/collateral-types/{t['id']}/")
        self.assertEqual(r.status_code, 204, r.content)
        self.assertFalse(CustomField.objects.filter(collateral_type=t["key"]).exists())


class MemberCollateralTests(_Fixture):

    def test_item_with_values_status_details_custom_fields_and_photos(self):
        c = self.client_()
        self.post(c, "/api/v1/loans/custom-fields/", {
            "entity": "collateral", "label": "Screen size", "field_type": "number",
            "collateral_type": "electronics", "required": True})
        url = f"/api/v1/members/{self.member.pk}/collateral-items/"

        r = self.post(c, url, {"type": "electronics", "name": "Samsung TV", "custom_fields": {"screen_size": "abc"}})
        self.assertEqual(r.status_code, 400)
        self.assertIn("custom_fields.screen_size", r.json())

        r = self.post(c, url, {
            "type": "electronics", "name": "Samsung TV", "serial_number": "SN123",
            "value_new": "80000", "value_second_hand": "45000", "forced_sale_value": "13500",
            "status": "with_borrower", "details": {"make_model": "Samsung QLED", "logbook_number": "ignored"},
            # Required on loans; at registration nothing beyond the name is.
            "custom_fields": {},
        })
        self.assertEqual(r.status_code, 201, r.content)
        item = r.json()
        self.assertEqual(item["type_label"], "Electronics")
        self.assertEqual(item["details"], {"make_model": "Samsung QLED"})
        self.assertEqual(D(item["forced_sale_value"]), D("13500"))

        r = c.post(f"/api/v1/members/{self.member.pk}/collaterals/", {"item": item["id"], "photos": [_png()]})
        self.assertEqual(r.status_code, 201, r.content)
        r = self.patch(c, f"/api/v1/members/collateral-items/{item['id']}/",
                       {"status": "repossessed", "custom_fields": {"screen_size": "55"}})
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(body["status"], "repossessed")
        self.assertEqual(body["custom_fields"], {"screen_size": 55})
        self.assertEqual(body["details"], {"make_model": "Samsung QLED"})   # kept on a partial edit
        self.assertEqual(len(body["photos"]), 1)

        self.assertEqual(self.post(c, url, {"type": "nope", "name": "X"}).status_code, 400)
        self.assertEqual(self.post(c, url, {"type": "other", "name": "  "}).status_code, 400)

        r = c.delete(f"/api/v1/members/collateral-items/{item['id']}/")
        self.assertEqual(r.status_code, 204)
        self.assertFalse(self.member.collateral_photos.exists())

    def test_old_style_upload_makes_an_item(self):
        c = self.client_()
        r = c.post(f"/api/v1/members/{self.member.pk}/collaterals/",
                   {"category": "title_deed", "caption": "Plot 12", "photos": [_png()]})
        self.assertEqual(r.status_code, 201, r.content)
        item = self.member.collateral_items.get()
        self.assertEqual((item.type, item.name), ("land", "Plot 12"))
        self.assertEqual(item.photos.count(), 1)


class LoanCollateralTests(_Fixture):

    def test_loan_collateral_takes_custom_type_and_values(self):
        from loans.models import LoanApplication
        from loans.api.views.loan_records import LoanCollateralSerializer
        CollateralType.objects.create(key="motorbike", label="Motorbike")
        product = LoanProduct.objects.create(
            name="Any", interest_rate=D("5"), loan_duration=6, installment_frequency=30, minimum_credit_score=0,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=D("300000"), min_amount=D("1000"),
            legal_fee_rate=D("0"), processing_fee=D("0"))
        loan = LoanApplication.objects.create(applicant=self.member, loan_product=product, principal_amount=D("10000"))
        s = LoanCollateralSerializer(data={"type": "motorbike", "name": "Boxer", "value_new": "150000",
                                           "valuation": "90000", "forced_sale_value": "27000"})
        self.assertTrue(s.is_valid(), s.errors)
        item = s.save(loan=loan)
        self.assertEqual(item.get_type_display(), "Motorbike")
        self.assertEqual(LoanCollateralSerializer(item).data["type_label"], "Motorbike")
        self.assertFalse(LoanCollateralSerializer(data={"type": "rocket", "name": "X"}).is_valid())
