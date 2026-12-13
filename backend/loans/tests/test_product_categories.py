"""
Item types under a loan product (loans.LoanProductCategory): one Electronics
loan with TV, Laptop, Tablet, Phone (and the lender's own, e.g. Woofer)
instead of a separate product per item. The applicant picks a type, and each
type asks for its own fields.
"""
import json

from loans.models import CustomField, LoanCollateral, LoanProductCategory
from loans.services.custom_fields import apply_template, definitions

from .test_custom_fields import _Fixture

PHONE = {"name": "Samsung A15", "valuation": "18000", "make_model": "Samsung A15", "serial_number": "IMEI-111"}


class ItemTypeTests(_Fixture):

    def setUp(self):
        super().setUp()
        from loans.models import LoanProduct
        self.electronics = LoanProduct.objects.create(
            name="Electronics Loan", interest_rate=self.logbook.interest_rate, loan_duration=6,
            installment_frequency=30, minimum_credit_score=0, loan_type=LoanProduct.LoanType.INSTALLMENT,
            max_amount=self.logbook.max_amount, min_amount=self.logbook.min_amount,
            legal_fee_rate=0, processing_fee=0)
        apply_template(self.electronics, "electronics")
        self.types = {c.name: c for c in self.electronics.categories.all()}

    def _client(self):
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        return Client(HTTP_X_TENANT=connection.schema_name, HTTP_HOST="localhost",
                      HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")

    def test_template_seeds_default_types_and_their_fields(self):
        self.assertEqual(list(self.types), ["TV", "Laptop", "Tablet", "Phone"])
        keys = lambda name: {f.key for f in definitions("collateral", self.electronics, "electronics",  # noqa: E731
                                                         self.types[name])}
        self.assertIn("tv_screen_size", keys("TV"))
        self.assertNotIn("laptop_ram", keys("TV"))
        self.assertIn("laptop_ram", keys("Laptop"))
        self.assertIn("phone_imei_2", keys("Phone"))
        # Fields for every type show on all of them.
        self.assertTrue({"supplier", "invoice_number"} <= keys("TV") & keys("Phone"))
        # Applying again adds nothing.
        before = (LoanProductCategory.objects.count(), CustomField.objects.count())
        apply_template(self.electronics, "electronics")
        self.assertEqual((LoanProductCategory.objects.count(), CustomField.objects.count()), before)

    def test_type_required_and_decides_the_fields(self):
        s, ok = self.apply(self.members[0], self.electronics, collateral=PHONE)
        self.assertFalse(ok)
        self.assertIn("TV, Laptop, Tablet, Phone", str(s.errors["product_category"]))

        # TV: screen size is required for a TV…
        s, ok = self.apply(self.members[0], self.electronics, product_category=self.types["TV"].pk,
                           collateral={**PHONE, "name": "Hisense 55"})
        self.assertFalse(ok)
        self.assertIn("custom_fields.tv_screen_size", s.errors["collateral"])

        # …but not for a phone, and a TV-only value sent with a phone is dropped.
        s, ok = self.apply(self.members[0], self.electronics, product_category=self.types["Phone"].pk,
                           collateral={**PHONE, "custom_fields": {"device_storage": "128 GB", "tv_screen_size": 55}})
        self.assertTrue(ok, s.errors)
        loan = s.save()
        self.assertEqual(loan.product_category, self.types["Phone"])
        self.assertEqual(LoanCollateral.objects.get(loan=loan).custom_fields, {"device_storage": "128 GB"})

    def test_type_from_another_product_refused(self):
        other = LoanProductCategory.objects.create(product=self.logbook, name="Saloon")
        s, ok = self.apply(self.members[0], self.electronics, product_category=other.pk, collateral=PHONE)
        self.assertFalse(ok)
        self.assertIn("isn't available", str(s.errors["product_category"]))

    def test_products_without_types_unchanged(self):
        s, ok = self.apply(self.members[2], self.school, custom_fields={
            "student_name": "Amani", "school_name": "Kisumu Boys", "admission_number": "KB/2231",
            "school_term": "Term 1"})
        self.assertTrue(ok, s.errors)
        self.assertIsNone(s.save().product_category)

    def test_api_add_custom_type_with_its_own_field_and_form(self):
        c = self._client()
        url = f"/api/v1/loans/loan-products/{self.electronics.pk}/categories/"
        r = c.post(url, json.dumps({"name": "Woofer"}), content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        woofer = next(t for t in r.json() if t["name"] == "Woofer")
        self.assertEqual(c.post(url, json.dumps({"name": "woofer"}), content_type="application/json").status_code, 400)

        r = c.post("/api/v1/loans/custom-fields/", json.dumps({
            "entity": "collateral", "label": "Wattage", "field_type": "number", "products": [self.electronics.pk],
            "categories": [woofer["id"]], "collateral_type": "electronics"}), content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)

        form = c.get(f"/api/v1/loans/loan-products/{self.electronics.pk}/form/").json()
        self.assertEqual([t["name"] for t in form["categories"]], ["TV", "Laptop", "Tablet", "Phone", "Woofer"])
        wattage = next(f for f in form["collateral"]["custom_fields"] if f["label"] == "Wattage")
        self.assertEqual(wattage["categories"], [woofer["id"]])
        supplier = next(f for f in form["collateral"]["custom_fields"] if f["key"] == "supplier")
        self.assertEqual(supplier["categories"], [])

        # Unused type: deleted with its own field. Used type: hidden.
        r = c.delete(f"/api/v1/loans/product-categories/{woofer['id']}/")
        self.assertFalse(r.json()["hidden"])
        self.assertFalse(CustomField.objects.filter(label="Wattage").exists())

        s, ok = self.apply(self.members[0], self.electronics, product_category=self.types["Phone"].pk,
                           collateral=PHONE)
        s.save()
        r = c.delete(f"/api/v1/loans/product-categories/{self.types['Phone'].pk}/")
        self.assertTrue(r.json()["hidden"])
        form = c.get(f"/api/v1/loans/loan-products/{self.electronics.pk}/form/").json()
        self.assertNotIn("Phone", [t["name"] for t in form["categories"]])

    def test_product_list_shows_item_types(self):
        rows = self._client().get("/api/v1/loans/loan-products/").json()
        rows = rows.get("results", rows) if isinstance(rows, dict) else rows
        row = next(p for p in rows if p["id"] == self.electronics.pk)
        self.assertEqual([t["name"] for t in row["item_types"]], ["TV", "Laptop", "Tablet", "Phone"])
