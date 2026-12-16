"""
HR: counting leave days, balances (pro-rating, carry-over), the request →
approve flow, unpaid leave on the payroll, and who may do what.
"""
from datetime import date
from decimal import Decimal

from rest_framework.test import APIRequestFactory, force_authenticate

from payroll.tests import _PayrollFixture

D = Decimal


class _HRFixture(_PayrollFixture):

    def setUp(self):
        super().setUp()
        from hrm import services as svc
        from hrm.models import LeaveType
        svc.load_default_leave_types()
        self.annual = LeaveType.objects.get(name="Annual leave")
        self.unpaid = LeaveType.objects.get(name="Unpaid leave")
        self.factory = APIRequestFactory()

    def _call(self, view, user, method="get", data=None, **kwargs):
        request = getattr(self.factory, method)("/x/", data or {}, format="json")
        force_authenticate(request, user=user)
        return view.as_view()(request, **kwargs)


class LeaveDayTests(_HRFixture):

    def test_weekends_and_holidays_are_not_leave_days(self):
        from hrm import services as svc
        from hrm.models import HRSettings, PublicHoliday
        # Mon 2 Mar – Fri 13 Mar 2026: 10 weekdays; 8 Mar (Women's day) is a Sunday anyway.
        self.assertEqual(svc.working_days(date(2026, 3, 2), date(2026, 3, 13)), 10)
        PublicHoliday.objects.create(date=date(2026, 3, 10), name="Test holiday")
        self.assertEqual(svc.working_days(date(2026, 3, 2), date(2026, 3, 13)), 9)
        s = HRSettings.get()
        s.saturday_is_workday = True
        s.save()
        self.assertEqual(svc.working_days(date(2026, 3, 2), date(2026, 3, 13)), 10)  # + Sat 7th
        self.assertEqual(svc.leave_days(date(2026, 3, 2), date(2026, 3, 2), half_day=True), D("0.5"))
        with self.assertRaises(svc.LeaveError):
            svc.leave_days(date(2026, 3, 2), date(2026, 3, 3), half_day=True)

    def test_first_year_is_pro_rated_and_unused_days_carry_over_to_the_cap(self):
        from hrm import services as svc
        self.emp.date_joined = date(2025, 7, 1)     # half of 2025
        self.emp.save()
        self.assertEqual(svc.entitlement(self.emp, self.annual, 2025), D("10.5"))
        self.assertEqual(svc.entitlement(self.emp, self.annual, 2024), D("0"))
        b = svc.balance(self.emp, self.annual, 2026)
        self.assertEqual((b.entitled, b.carried), (D("21"), D("5")))   # 10.5 unused, cap 5
        self.assertEqual(b.remaining, D("26"))


class LeaveFlowTests(_HRFixture):

    def test_request_approve_cancel_and_balance_limits(self):
        from hrm import services as svc
        req = svc.request_leave(self.emp, self.annual, date(2026, 3, 2), date(2026, 3, 13), by=self.admin.user)
        self.assertEqual((req.status, req.days), ("pending", D("10")))
        b = svc.balance(self.emp, self.annual, 2026)
        self.assertEqual((b.pending, b.available), (D("10"), D("16")))   # 21 + 5 carried from 2025

        with self.assertRaisesMessage(svc.LeaveError, "overlaps"):
            svc.request_leave(self.emp, self.annual, date(2026, 3, 13), date(2026, 3, 16))
        with self.assertRaisesMessage(svc.LeaveError, "16"):
            svc.request_leave(self.emp, self.annual, date(2026, 4, 1), date(2026, 4, 30))   # 22 days

        svc.decide(req, approve=True, by=self.admin.user)
        req.refresh_from_db()
        self.assertEqual(req.status, "approved")
        with self.assertRaises(svc.LeaveError):
            svc.decide(req, approve=False)
        # Started already: can't be cancelled; a future one can.
        with self.assertRaisesMessage(svc.LeaveError, "already started"):
            svc.cancel(req, today=date(2026, 3, 5))
        svc.cancel(req, today=date(2026, 2, 20))
        self.assertEqual(svc.balance(self.emp, self.annual, 2026).taken, D("0"))

    def test_unpaid_leave_comes_off_basic_pay(self):
        from hrm import services as svc
        from payroll.services.payroll_service import PayrollService
        svc.request_leave(self.emp, self.unpaid, date(2026, 3, 9), date(2026, 3, 13), by=self.admin.user,
                          approve=True)                                       # 5 days, unlimited type
        run = PayrollService.create(self.period, self.admin.user)
        slip = run.payslips.get()
        self.assertEqual(slip.basic_pay, D("41935.48"))                       # 50,000 × 26 / 31
        self.assertEqual(slip.days_worked, 26)
        self.assertTrue(any("unpaid leave" in w for w in slip.warnings))


class HRApiTests(_HRFixture):

    def test_staff_request_their_own_leave_and_approvers_decide(self):
        from hrm.api.views import LeaveActionView, LeaveListView, MyHRView, MyLeaveView
        from tenant_accounts.models.tenant_user import TenantUser

        officer = TenantUser.objects.create_loan_officer(
            first_name="Olu", last_name="Officer", phone_number="+254700000097", email="olu@example.com",
            password="TestPass123!")
        self.assertEqual(self._call(MyHRView, officer.user).data, {"on_payroll": False})
        self.emp.staff = officer
        self.emp.save()

        res = self._call(MyLeaveView, officer.user, "post", {
            "leave_type": self.annual.pk, "start_date": "2026-03-02", "end_date": "2026-03-04", "reason": "Rest"})
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["days"], "3.0")
        mine = self._call(MyHRView, officer.user).data
        self.assertEqual(len(mine["requests"]), 1)

        # A loan officer can't see everyone's leave or approve it…
        self.assertEqual(self._call(LeaveListView, officer.user).status_code, 403)
        self.assertEqual(self._call(LeaveActionView, officer.user, "post", pk=res.data["id"],
                                    action="approve").status_code, 403)
        # …an admin can; rejecting needs a reason.
        rej = self._call(LeaveActionView, self.admin.user, "post", pk=res.data["id"], action="reject")
        self.assertEqual(rej.status_code, 400)
        ok = self._call(LeaveActionView, self.admin.user, "post", {"note": "Fine"}, pk=res.data["id"],
                        action="approve")
        self.assertEqual(ok.data["status"], "approved")

    def test_departments_list_is_read_by_any_staff_and_edited_in_settings(self):
        from hrm.api.views import DepartmentsView, SettingsView
        from tenant_accounts.models.tenant_user import TenantUser

        officer = TenantUser.objects.create_loan_officer(
            first_name="Dee", last_name="Dept", phone_number="+254700000096", email="dee@example.com",
            password="TestPass123!")
        res = self._call(DepartmentsView, officer.user)
        self.assertEqual(res.status_code, 200)
        self.assertIn("Recovery", res.data["departments"])
        self.assertIn("Collections", res.data["departments"])

        self.assertEqual(self._call(SettingsView, officer.user, "put", {"departments": ["X"]}).status_code, 403)
        bad = self._call(SettingsView, self.admin.user, "put", {"departments": ["  ", ""]})
        self.assertEqual(bad.status_code, 400)
        ok = self._call(SettingsView, self.admin.user, "put",
                        {"departments": [" Recovery ", "recovery", "Legal"]})
        self.assertEqual(ok.data["departments"], ["Recovery", "Legal"])
        self.assertEqual(self._call(DepartmentsView, officer.user).data["departments"], ["Recovery", "Legal"])

    def test_review_completes_only_when_every_item_is_rated(self):
        from hrm.api.views import ReviewCompleteView, ReviewDetailView, ReviewListView
        res = self._call(ReviewListView, self.admin.user, "post", {
            "title": "2026 review", "period_start": "2026-01-01", "period_end": "2026-06-30"}, pk=self.emp.pk)
        self.assertEqual(res.status_code, 201, res.data)
        rid, scores = res.data["id"], res.data["scores"]
        self.assertEqual(len(scores), 6)
        self.assertEqual(self._call(ReviewCompleteView, self.admin.user, "post", pk=rid).status_code, 400)
        rated = [{**s, "rating": 4 if i else 5} for i, s in enumerate(scores)]
        upd = self._call(ReviewDetailView, self.admin.user, "patch", {"scores": rated}, pk=rid)
        self.assertEqual(upd.data["overall_rating"], "4.2")
        done = self._call(ReviewCompleteView, self.admin.user, "post", pk=rid)
        self.assertEqual(done.data["status"], "completed")
        self.assertEqual(self._call(ReviewDetailView, self.admin.user, "patch", {"goals": "x"}, pk=rid).status_code, 400)
