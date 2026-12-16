"""
Shareholders: the split adds up to the cent, the register (issue, transfer,
buyback, undo), a dividend from declaration to payout by frequency with the
books balancing, and the shareholder's own login.
"""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from loans.tests.test_accounting import _LoanFixture
from shareholders.services import split

D = Decimal


class SplitTests(SimpleTestCase):

    def test_parts_add_up_exactly(self):
        parts = split(D("1000000"), {1: 1, 2: 1, 3: 1})
        self.assertEqual(sum(parts.values()), D("1000000.00"))
        self.assertEqual(sorted(parts.values()), [D("333333.33"), D("333333.33"), D("333333.34")])
        self.assertEqual(split(D("100"), {}), {})
        self.assertEqual(split(D("900"), {1: 600, 2: 300}), {1: D("600.00"), 2: D("300.00")})


class _ShareFixture(_LoanFixture):

    def setUp(self):
        super().setUp()
        from shareholders.models import Shareholder, ShareSettings
        self.factory = APIRequestFactory()
        # The tests below issue thousands of shares, one at a time in places: lift Angaba's limits.
        ShareSettings.objects.update_or_create(pk=1, defaults={"authorised_shares": None, "min_purchase": 0})

        def holder(name, freq, phone):
            return Shareholder.objects.create(
                holder_no=Shareholder.next_number(), name=name, joined_on=date(2026, 1, 1), payout_frequency=freq,
                next_payout_date=date(2026, 4, 3), payment_method="mobile_money", mobile_money_phone=phone,
                phone=phone, email=f"{name.lower()}@example.com")
        self.amy = holder("Amy", "weekly", "+256700000201")
        self.ben = holder("Ben", "annually", "+256700000202")

    def _call(self, view, user, method="get", data=None, **kwargs):
        request = getattr(self.factory, method)("/x/", data or {}, format="json")
        force_authenticate(request, user=user)
        return view.as_view()(request, **kwargs)

    def _books_on(self):
        from finance.models.accounting import LedgerSettings
        from finance.services import accounting_service as acc
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def _balance(self, code):
        from django.db.models import Sum
        from finance.models.accounting import JournalLine
        agg = JournalLine.objects.filter(account__code=code).aggregate(d=Sum("debit"), c=Sum("credit"))
        return (agg["d"] or 0) - (agg["c"] or 0)


class RegisterTests(_ShareFixture):

    def test_issue_transfer_buyback_and_undo(self):
        from shareholders import services as svc
        self._books_on()
        svc.issue(self.amy, shares=600, price=D("1000"), day=date(2026, 1, 1), method="bank")
        svc.issue(self.ben, shares=400, price=D("1000"), day=date(2026, 1, 1), method="cash")
        self.assertEqual(self._balance("3030"), D("-1000000.00"))            # Cr share capital
        self.assertEqual(self._balance("1030") + self._balance("1010"), D("1000000.00"))

        out, _ = svc.transfer(self.amy, self.ben, shares=100, day=date(2026, 2, 1), price=D("1200"))
        self.assertEqual((self.amy.shares_on(None), self.ben.shares_on(None)), (500, 500))
        self.assertEqual(self.amy.shares_on(date(2026, 1, 31)), 600)
        self.assertEqual(self._balance("3030"), D("-1000000.00"))            # owners' deal: books untouched

        with self.assertRaisesMessage(svc.ShareError, "holds 500"):
            svc.buyback(self.amy, shares=501, price=D("1000"), day=date(2026, 3, 1))
        svc.buyback(self.amy, shares=100, price=D("1000"), day=date(2026, 3, 1), method="bank")
        self.assertEqual(self._balance("3030"), D("-900000.00"))

        # Ben's received shares can't be undone once he's passed them on.
        svc.transfer(self.ben, self.amy, shares=450, day=date(2026, 3, 2))
        with self.assertRaisesMessage(svc.ShareError, "since sold"):
            svc.undo(out)


class ShareStructureTests(_ShareFixture):

    def test_defaults_minimum_purchase_and_total(self):
        from shareholders import services as svc
        from shareholders.api.serializers import ShareSettingsSerializer
        from shareholders.models import ShareSettings
        ShareSettings.objects.all().delete()
        s = ShareSettings.get()
        self.assertEqual((s.authorised_shares, s.min_purchase, s.par_value), (100, 5, D("210000.00")))

        with self.assertRaisesMessage(svc.ShareError, "minimum purchase is 5"):
            svc.issue(self.amy, shares=4, price=s.par_value, day=date(2026, 1, 1))
        svc.issue(self.amy, shares=60, price=s.par_value, day=date(2026, 1, 1))
        with self.assertRaisesMessage(svc.ShareError, "past its 100 authorised shares"):
            svc.issue(self.ben, shares=41, price=s.par_value, day=date(2026, 1, 1))
        t = svc.issue(self.ben, shares=40, price=s.par_value, day=date(2026, 1, 1))
        self.assertEqual(t.amount, D("8400000.00"))

        # The total can't drop below what's issued; the minimum can't exceed the total.
        self.assertFalse(ShareSettingsSerializer(s, data={"authorised_shares": 99}, partial=True).is_valid())
        self.assertFalse(ShareSettingsSerializer(s, data={"min_purchase": 101}, partial=True).is_valid())
        ser = ShareSettingsSerializer(s, data={"authorised_shares": 200, "min_purchase": 10, "par_value": "250000"},
                                      partial=True)
        self.assertTrue(ser.is_valid(), ser.errors)
        ser.save()
        with self.assertRaisesMessage(svc.ShareError, "minimum purchase is 10"):
            svc.issue(self.ben, shares=5, price=D("250000"), day=date(2026, 2, 1))


class DividendTests(_ShareFixture):

    def test_declare_pay_by_frequency_with_books(self):
        from shareholders import services as svc
        from shareholders.models import DividendDeclaration
        self._books_on()
        svc.issue(self.amy, shares=750, price=D("1000"), day=date(2026, 1, 1))
        svc.issue(self.ben, shares=250, price=D("1000"), day=date(2026, 1, 1))
        svc.issue(self.ben, shares=1000, price=D("1000"), day=date(2026, 4, 1))   # after the record date

        d = DividendDeclaration.objects.create(title="Q1", period_start=date(2026, 1, 1), period_end=date(2026, 3, 31),
                                               record_date=date(2026, 3, 31), total_amount=D("1000000"))
        svc.approve(d, by=self.admin.user)
        amounts = {a.shareholder_id: a.amount for a in d.allocations.all()}
        self.assertEqual(amounts, {self.amy.pk: D("750000.00"), self.ben.pk: D("250000.00")})
        self.assertEqual(self._balance("3040"), D("1000000.00"))
        self.assertEqual(self._balance("2400"), D("-1000000.00"))

        # Both are due on 3 Apr; on 2 Apr nobody is.
        with self.assertRaises(svc.ShareError):
            svc.prepare_payout(date(2026, 4, 2))
        p = svc.prepare_payout(date(2026, 4, 3))
        self.assertEqual(p.total_amount, D("1000000.00"))
        # Someone on a draft isn't put on a second one.
        self.assertEqual(svc.due(date(2026, 4, 3)), [])

        svc.mark_paid(p, method="mobile_money", pay_date=date(2026, 4, 3), by=self.admin.user)
        self.amy.refresh_from_db()
        self.ben.refresh_from_db()
        self.assertEqual((self.amy.next_payout_date, self.ben.next_payout_date), (date(2026, 4, 10), date(2027, 4, 3)))
        self.assertEqual((self.amy.owed(), self.ben.owed()), (D("0"), D("0")))
        self.assertEqual(self._balance("2400"), D("0"))
        self.assertEqual(self._balance("1020"), D("-1000000.00"))

        with self.assertRaisesMessage(svc.ShareError, "already been paid"):
            svc.cancel_declaration(d)

        # A second dividend: the weekly owner is due next week, the annual one not until next year.
        d2 = DividendDeclaration.objects.create(title="April", period_start=date(2026, 4, 1),
                                                period_end=date(2026, 4, 30), record_date=date(2026, 4, 30),
                                                total_amount=D("200000"))
        svc.approve(d2)
        due = {h.pk: owed for h, owed in svc.due(date(2026, 5, 1))}
        self.assertEqual(due, {self.amy.pk: D("75000.00")})                  # 750 of 2,000 shares
        self.assertEqual(self.ben.owed(), D("125000.00"))


class PortalTests(_ShareFixture):

    def test_shareholder_login_sees_only_their_own(self):
        from shareholders import services as svc
        from shareholders.api.views import HolderListView, MeView
        from tenant_accounts.models.tenant_user import TenantUser
        svc.issue(self.amy, shares=10, price=D("1000"), day=date(2026, 1, 1))
        with mock.patch.object(svc, "_send_login", return_value={"login_url": "x", "email_sent": True}) as send:
            sent = svc.give_portal_access(self.amy)
        self.assertIn("login_url", sent)
        self.assertEqual(send.call_args.args[0].email, "amy@example.com")   # sent to the new login
        self.amy.refresh_from_db()
        tu = TenantUser.objects.get(pk=self.amy.user_id)
        self.assertEqual((tu.role, tu.permissions), ("investor", {}))

        me = self._call(MeView, tu.user)
        self.assertEqual(me.status_code, 200, me.data)
        self.assertEqual(me.data["statement"]["shares"], 10)
        self.assertEqual(self._call(HolderListView, tu.user).status_code, 403)
        self.assertEqual(self._call(MeView, self.admin.user).status_code, 403)

        svc.revoke_portal_access(self.amy)
        tu.user.refresh_from_db()
        self.assertFalse(tu.user.is_active)
