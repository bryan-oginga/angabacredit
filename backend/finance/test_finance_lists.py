"""
Finance list pages (Money In & Out, Disbursements, Repayments, ledger):
server-side paging, search / date / type filters and the Excel export.
"""
import io
from datetime import datetime, timedelta
from decimal import Decimal

import openpyxl
from django.urls import resolve
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from finance.models.general_ledger import GeneralLedger
from insights.tests import _MigratedTenantTestCase

GL = GeneralLedger


class FinanceListTests(_MigratedTenantTestCase):

    def setUp(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser

        self.admin = TenantUser.objects.create_business_admin(
            first_name="Fin", last_name="Admin", phone_number="+254700000290",
            email="fin.admin@example.com", password="TestPass123!",
        )
        self.jane = Member.objects.create(tenant_user=TenantUser.objects.create_member(
            first_name="Jane", last_name="Wanjiru", phone_number="+254700000291"))
        self.otis = Member.objects.create(tenant_user=TenantUser.objects.create_member(
            first_name="Otis", last_name="Kamau", phone_number="+254700000292"))

        base = timezone.make_aware(datetime(2026, 10, 1, 9, 0))
        # 25 repayments by Jane (one a day from Oct 1) + 5 disbursements to Otis.
        for i in range(25):
            self._entry(self.jane, GL.EntryType.CREDIT, GL.TransactionType.MANUAL_REPAYMENT,
                        "manual_repayment", f"JR{i:03d}", base + timedelta(days=i))
        for i in range(5):
            self._entry(self.otis, GL.EntryType.DEBIT, GL.TransactionType.DISBURSEMENT,
                        "manual", f"OD{i:03d}", base + timedelta(days=i, hours=1))

    def _entry(self, member, entry_type, tx_type, origin, ref, when):
        e = GL.objects.create(
            member=member, entry_type=entry_type, transaction_type=tx_type, amount=Decimal("100"),
            balance_before=0, balance_after=0, description="test", reference=ref,
            ledger_origin=origin, transaction_date=when,
        )
        GL.objects.filter(pk=e.pk).update(created_at=when)  # auto_now_add

    def _get(self, url):
        match = resolve(url.split("?")[0])
        req = APIRequestFactory().get(url)
        force_authenticate(req, user=self.admin.user)
        resp = match.func(req, *match.args, **match.kwargs)
        if hasattr(resp, "render"):
            resp.render()
        return resp

    # ── Money In & Out ────────────────────────────────────────────────

    def test_all_transactions_pages_match_full_list(self):
        full = self._get("/api/v1/finance/all-transactions/").data
        self.assertEqual(len(full), 30)
        paged, page = [], 1
        while True:
            data = self._get(f"/api/v1/finance/all-transactions/?page={page}").data
            self.assertEqual(data["count"], 30)
            paged += data["results"]
            if not data["next"]:
                break
            page += 1
        self.assertEqual(page, 2)
        self.assertEqual([r["id"] for r in paged], [r["id"] for r in full])
        self.assertEqual(self._get("/api/v1/finance/all-transactions/?page=3").status_code, 404)

    def test_all_transactions_filters(self):
        def count(q):
            return self._get(f"/api/v1/finance/all-transactions/?page=1&{q}").data["count"]

        self.assertEqual(count("purpose=DISBURSEMENT"), 5)
        self.assertEqual(count("purpose=REPAYMENT"), 25)
        self.assertEqual(count("search=jane+wanjiru"), 25)
        self.assertEqual(count("search=OD003"), 1)
        self.assertEqual(count("date_from=2026-10-01&date_to=2026-10-02"), 4)
        self.assertEqual(count("flow=C2B"), 0)
        self.assertEqual(count("status=FAILED"), 0)

    def test_all_transactions_excel(self):
        resp = self._get("/api/v1/finance/all-transactions/?export=xlsx&purpose=DISBURSEMENT")
        self.assertEqual(resp.status_code, 200)
        ws = openpyxl.load_workbook(io.BytesIO(resp.content)).active
        self.assertEqual(ws.max_row, 6)  # header + 5
        self.assertEqual(ws["B2"].value, "Otis Kamau")

    # ── Disbursements / Repayments / ledger ──────────────────────────

    def test_repayments_filters_and_page_size(self):
        data = self._get("/api/v1/finance/repayments/?page=1").data
        self.assertEqual((data["count"], len(data["results"])), (25, 20))
        data = self._get("/api/v1/finance/repayments/?page=1&page_size=100000").data
        self.assertEqual(len(data["results"]), 25)
        self.assertEqual(self._get("/api/v1/finance/repayments/?search=JR004").data["count"], 1)
        self.assertEqual(self._get("/api/v1/finance/repayments/?source=mpesa").data["count"], 0)
        self.assertEqual(self._get("/api/v1/finance/repayments/?date_to=2026-10-03").data["count"], 3)

    def test_disbursements_search_and_excel(self):
        self.assertEqual(self._get("/api/v1/finance/disbursements/?search=kamau").data["count"], 5)
        self.assertEqual(self._get("/api/v1/finance/disbursements/?search=wanjiru").data["count"], 0)
        resp = self._get("/api/v1/finance/disbursements/?export=xlsx")
        ws = openpyxl.load_workbook(io.BytesIO(resp.content)).active
        self.assertEqual(ws.max_row, 6)

    def test_ledger_direction_filter(self):
        self.assertEqual(self._get(f"/api/v1/finance/general-ledger/?member={self.jane.pk}&direction=in").data["count"], 25)
        self.assertEqual(self._get(f"/api/v1/finance/general-ledger/?member={self.jane.pk}&direction=out").data["count"], 0)
