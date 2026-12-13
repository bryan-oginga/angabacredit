"""
Do not lend, first-loan default alert, API activation with no message, Collateral Register,
account-manager filter on loans.
"""
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from loans.models.loan_application import LoanApplication
from decimal import Decimal
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_collateral import LoanCollateral
from partner_api.tests.test_partner_api import _PartnerFixture


class DoNotLendTests(_PartnerFixture):

    def _block(self, on=True, reason="Defaulted twice"):
        return self.staff_call("post", f"/api/v1/members/{self.member.pk}/do-not-lend/", self.admin,
                               {"on": on, "reason": reason})

    def test_reason_required(self):
        r = self._block(reason="")
        self.assertEqual(r.status_code, 400)
        self.member.refresh_from_db()
        self.assertFalse(self.member.do_not_lend)

    def test_blocks_api_and_staff_loans_and_can_be_lifted(self):
        self.assertEqual(self._block().status_code, 200)
        r = self.call("post", "/loans/", {"member_id": self.member.pk, "product_id": self.product.pk,
                                          "principal_amount": "5000"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Do not lend", str(r.json()))
        r = self.staff_call("post", "/api/v1/loans/loan-applications/add/", self.admin, {
            "applicant": self.member.pk, "loan_product": self.product.pk, "principal_amount": "5000"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(LoanApplication.objects.filter(applicant=self.member).exists())

        self.assertEqual(self._block(on=False).status_code, 200)
        r = self.call("post", "/loans/", {"member_id": self.member.pk, "product_id": self.product.pk,
                                          "principal_amount": "5000"})
        self.assertEqual(r.status_code, 201, r.content)

    def test_record_kept_and_flag_shown(self):
        self._block()
        r = self.call("get", f"/members/{self.member.pk}/")
        self.assertTrue(r.json()["do_not_lend"])


class ApiActivationTests(_PartnerFixture):

    def setUp(self):
        super().setUp()
        self.member.is_activated = False
        self.member.is_kyc_verified = False
        self.member.save(update_fields=["is_activated", "is_kyc_verified"])

    def test_needs_kyc_confirmation(self):
        r = self.call("post", f"/members/{self.member.pk}/activate/", {})
        self.assertEqual(r.status_code, 400)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_activated)

    def test_activates_without_any_message(self):
        with mock.patch("members.tasks.activation_notification.send_activation_notifications.apply_async") as task, \
             mock.patch("notifications.services.dispatcher.NotificationDispatcher.trigger") as trigger:
            r = self.call("post", f"/members/{self.member.pk}/activate/", {"kyc_verified": True})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["is_activated"])
        task.assert_not_called()
        trigger.assert_not_called()

    # ── The organisation's switches: an "off" check never blocks ──
    def _fee(self, enabled, amount="750"):
        from decimal import Decimal
        from settings.models.financial_settings import FinancialSettings
        FinancialSettings.objects.update_or_create(pk=1, defaults={
            "registration_fee_enabled": enabled, "membership_registration_fee": Decimal(amount)})

    def _kyc_required(self, on):
        from settings.models.governance_settings import GovernanceSettings
        GovernanceSettings.objects.update_or_create(pk=1, defaults={"kyc_required_for_activation": on})

    def test_fee_switched_off_never_blocks(self):
        self._fee(False)                        # an amount is set, but the switch is off
        r = self.call("post", f"/members/{self.member.pk}/activate/", {"kyc_verified": True})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["is_activated"])

    def test_fee_switched_on_with_zero_amount_doesnt_block(self):
        self._fee(True, "0")
        r = self.call("post", f"/members/{self.member.pk}/activate/", {"kyc_verified": True})
        self.assertEqual(r.status_code, 200, r.content)

    def test_fee_due_needs_confirmation(self):
        self._fee(True)
        r = self.call("post", f"/members/{self.member.pk}/activate/", {"kyc_verified": True})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["code"], "REGISTRATION_FEE_UNPAID")
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_kyc_verified)   # nothing kept from a refused call

        r = self.call("post", f"/members/{self.member.pk}/activate/",
                      {"kyc_verified": True, "registration_fee_paid": True})
        self.assertEqual(r.status_code, 200, r.content)
        self.member.refresh_from_db()
        self.assertTrue(self.member.registration_fee_paid)

    def test_kyc_switched_off_activates_without_confirmation(self):
        self._kyc_required(False)
        r = self.call("post", f"/members/{self.member.pk}/activate/", {})
        self.assertEqual(r.status_code, 200, r.content)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_activated)
        self.assertFalse(self.member.is_kyc_verified)

    def test_kyc_refusal_has_a_code(self):
        r = self.call("post", f"/members/{self.member.pk}/activate/", {})
        self.assertEqual(r.json()["code"], "KYC_NOT_VERIFIED")

    def test_staff_activation_follows_the_same_switches(self):
        self._fee(False)
        self._kyc_required(False)
        with mock.patch("members.tasks.activation_notification.send_activation_notifications.apply_async"):
            r = self.staff_call("patch", f"/api/v1/members/{self.member.pk}/activate/", self.admin, {})
        self.assertEqual(r.status_code, 200, r.content)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_activated)

    def test_staff_activation_blocked_by_a_fee_that_is_on(self):
        self._fee(True)
        r = self.staff_call("patch", f"/api/v1/members/{self.member.pk}/activate/", self.admin, {})
        self.assertEqual(r.status_code, 400)
        codes = [b["code"] for b in r.json()["blockers"]]
        self.assertEqual(codes, ["REGISTRATION_FEE_UNPAID", "KYC_NOT_VERIFIED"])

    def test_activation_needs_write_scope(self):
        from partner_api.models import ApiKey
        _, raw = ApiKey.generate(name="Read only", scopes=["members:read"], created_by=self.admin)
        r = self.call("post", f"/members/{self.member.pk}/activate/", {"kyc_verified": True}, raw_key=raw)
        self.assertEqual(r.status_code, 403)


class FirstTermAlertTests(_PartnerFixture):

    def setUp(self):
        super().setUp()
        self.member.registered_by = self.officer
        self.member.account_manager = self.admin
        self.member.save(update_fields=["registered_by", "account_manager"])

    def test_first_loan_overdue_alerts_onboarder_and_manager_once(self):
        from loans.services.first_term_alert import alert
        loan = self.disbursed_loan()
        with mock.patch("notifications.services.push_service.push_notification") as push:
            self.assertEqual(alert(loan, "overdue"), 2)
            self.assertEqual(alert(loan, "overdue"), 0)        # once per loan
        self.assertEqual({c.kwargs["user_id"] for c in push.call_args_list},
                         {self.officer.user_id, self.admin.user_id})
        self.assertTrue(LoanAuditLog.objects.filter(loan=loan, metadata__first_term_alert="overdue").exists())

    def test_second_loan_and_old_loans_do_not_alert(self):
        from loans.services.first_term_alert import alert
        first = self.disbursed_loan()
        LoanApplication.objects.filter(pk=first.pk).update(disbursement_date=timezone.now() - timedelta(days=200),
                                                           loan_status=LoanApplication.LoanStatus.CLOSED)
        second = self.disbursed_loan()
        first.refresh_from_db()
        with mock.patch("notifications.services.push_service.push_notification") as push:
            self.assertEqual(alert(second, "overdue"), 0)      # not the first loan
            self.assertEqual(alert(first, "overdue"), 0)       # past the first 90 days
        push.assert_not_called()


class RegisterAndFilterTests(_PartnerFixture):

    def test_collateral_register_lists_and_filters(self):
        loan = self.disbursed_loan()
        LoanCollateral.objects.create(loan=loan, type="electronics", name="HP laptop", serial_number="SN123",
                                      custody="held")
        LoanCollateral.objects.create(loan=loan, type="vehicle", name="Probox", registration_number="KDA 1",
                                      custody="with_borrower")
        url = "/api/v1/loans/collateral-register/"
        r = self.staff_call("get", url, self.admin)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["count"], 2)
        self.assertEqual(self.staff_call("get", url + "?search=SN123", self.admin).json()["count"], 1)
        rows = self.staff_call("get", url + "?custody=with_borrower", self.admin).json()["results"]
        self.assertEqual([x["identifier"] for x in rows], ["KDA 1"])
        self.assertEqual(rows[0]["member_phone"], "+254700000302")
        r = self.staff_call("get", url + "?export=xlsx", self.admin)
        self.assertEqual(r.status_code, 200)

    def test_loan_list_account_manager_filter_and_phone(self):
        self.disbursed_loan()
        self.member.account_manager = self.officer
        self.member.save(update_fields=["account_manager"])
        url = "/api/v1/loans/loan-applications/"
        rows = self.staff_call("get", url + f"?account_manager={self.officer.pk}", self.admin).json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["applicant"]["phone"], "+254700000302")
        self.assertEqual(rows[0]["account_manager"]["id"], self.officer.pk)
        self.assertEqual(self.staff_call("get", url + "?account_manager=none", self.admin).json(), [])


class StrictApprovalTests(_PartnerFixture):

    def test_admin_goes_straight_through_unless_no_self_approval(self):
        from loans.services.action_approval import needs_approval
        from settings.models.governance_settings import GovernanceSettings
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        gov.approval_required_actions = ["write_off"]
        gov.approvers_need_second_person = False
        gov.save()
        self.assertFalse(needs_approval("write_off", self.admin))
        self.assertTrue(needs_approval("write_off", self.officer))
        gov.approvers_need_second_person = True
        gov.save()
        # The only approver: nobody else could approve it, so it isn't held.
        self.assertFalse(needs_approval("write_off", self.admin))
        self.assertTrue(needs_approval("write_off", self.officer))
        from tenant_accounts.models import TenantUser
        TenantUser.objects.create_business_admin(
            first_name="Second", last_name="Admin", phone_number="+254700000309",
            email="second.admin@example.com", password="TestPass123!",
        )
        self.assertTrue(needs_approval("write_off", self.admin))
        self.assertFalse(needs_approval("waive_penalty", self.admin))     # not ticked


class CollateralFiguresAndWebhookTests(_PartnerFixture):

    def test_type_percentages_give_forced_sale_and_lending_limit(self):
        from loans.models import CollateralType
        CollateralType.ensure_builtin()
        CollateralType.objects.filter(key="electronics").update(forced_sale_pct=30, lending_pct=60)
        loan = self.disbursed_loan()
        LoanCollateral.objects.create(loan=loan, type="electronics", name="Laptop", valuation=20000)
        LoanCollateral.objects.create(loan=loan, type="electronics", name="Phone", valuation=10000,
                                      forced_sale_value=4000)
        rows = self.staff_call("get", f"/api/v1/loans/loan-applications/{loan.pk}/collateral/", self.admin).json()
        rows = rows.get("results", rows) if isinstance(rows, dict) else rows
        by = {r["name"]: r["figures"] for r in rows}
        self.assertEqual(by["Laptop"]["forced_sale_estimate"], "6000.00")
        self.assertTrue(by["Laptop"]["forced_sale_is_estimate"])
        self.assertEqual(by["Laptop"]["lending_limit"], "12000.00")
        self.assertEqual(by["Phone"]["forced_sale_estimate"], "4000.00")     # entered value wins
        self.assertFalse(by["Phone"]["forced_sale_is_estimate"])

    def test_custody_changes_emit_collateral_events(self):
        loan = self.disbursed_loan()
        with mock.patch("partner_api.signals.emit") as emit:
            item = LoanCollateral.objects.create(loan=loan, type="other", name="TV", custody="held")
            item.custody = "repossessed"
            item.save()
            item.custody = "sold"
            item.save()
            item.name = "TV 2"
            item.save()
        self.assertEqual([c.args[0] for c in emit.call_args_list],
                         ["collateral.added", "collateral.repossessed", "collateral.sold"])


class DisplayStatusTests(_PartnerFixture):

    def test_due_today_and_overdue(self):
        from settings.utils import tenant_localdate
        today = tenant_localdate()
        loan = self.disbursed_loan()

        def move(days, flagged=False):
            LoanApplication.objects.filter(pk=loan.pk).update(due_date=today + timedelta(days=days),
                                                              is_overdue=flagged)
            LoanRepaymentSchedule.objects.filter(loan=loan).update(due_date=today + timedelta(days=days))
            loan.refresh_from_db()
            return loan.display_status(today)

        self.assertEqual(move(0), "Due_Today")
        self.assertEqual(move(-4), "Overdue")                         # unpaid instalment before today
        self.assertEqual(move(3), "Active")
        self.assertEqual(move(3, flagged=True), "Active")             # a stale flag alone isn't overdue
        move(-4)
        row = self.staff_call("get", "/api/v1/loans/loan-applications/", self.admin).json()[0]
        self.assertEqual(row["display_status"], "Overdue")

class DayCountingAndPeriodTests(_PartnerFixture):

    def _gov(self, **kw):
        from settings.models.governance_settings import GovernanceSettings
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        for k, v in kw.items():
            setattr(gov, k, v)
        gov.save()

    def test_days_past_due_and_grace_follow_count_due_date(self):
        from datetime import date
        from loans.services.maturity_service import action_date
        from settings.utils import days_past_due
        loan = self.disbursed_loan()
        LoanApplication.objects.filter(pk=loan.pk).update(due_date=date(2026, 11, 26))
        self.product.maturity_grace_days = 7
        self.product.save(update_fields=["maturity_grace_days"])
        loan.refresh_from_db()
        self._gov(count_due_date=False)
        self.assertEqual(days_past_due(date(2026, 11, 26), date(2026, 12, 2)), 6)
        self.assertEqual(action_date(loan), date(2026, 12, 4))
        self._gov(count_due_date=True)
        self.assertEqual(days_past_due(date(2026, 11, 26), date(2026, 12, 2)), 7)
        self.assertEqual(days_past_due(date(2026, 12, 2), date(2026, 12, 2)), 0)    # due today
        self.assertEqual(action_date(loan), date(2026, 12, 3))

    def test_product_rolls_every_n_days(self):
        from datetime import date
        from loans.services.cycle_service import next_due
        loan = self.disbursed_loan()
        self.product.cycle_days = 15
        self.product.save(update_fields=["cycle_days"])
        loan.refresh_from_db()
        self.assertEqual(next_due(loan, date(2026, 12, 2)), date(2026, 12, 17))
        loan.cycle_days = 10                                   # the loan's own setting wins
        self.assertEqual(next_due(loan, date(2026, 12, 2)), date(2026, 12, 12))


class DailyPenaltyAndOverdueTests(_PartnerFixture):

    def _cycle_loan(self, due):
        loan = self.disbursed_loan()
        self.product.maturity_action = "cycle"
        self.product.maturity_grace_days = 7
        self.product.maturity_penalty_basis = "principal"
        self.product.maturity_penalty_value = Decimal("1")
        self.product.maturity_penalty_daily = True
        self.product.save()
        LoanApplication.objects.filter(pk=loan.pk).update(due_date=due)
        loan.refresh_from_db()
        return loan

    def test_daily_penalty_charged_once_a_day_after_grace_until_paid(self):
        from datetime import date
        from loans.services.cycle_service import daily_penalty
        loan = self._cycle_loan(date(2026, 11, 20))
        rows = list(loan.repayment_schedule.order_by("due_date"))
        LoanRepaymentSchedule.objects.filter(pk__in=[r.pk for r in rows]).update(due_date=date(2026, 11, 20))
        self.assertIsNone(daily_penalty(loan, date(2026, 11, 27)))           # still in grace
        self.assertEqual(daily_penalty(loan, date(2026, 11, 28)), "daily penalty")
        self.assertIsNone(daily_penalty(loan, date(2026, 11, 28)))           # once a day
        self.assertEqual(daily_penalty(loan, date(2026, 11, 29)), "daily penalty")
        pens = [r.penalty_amount for r in loan.repayment_schedule.filter(penalty_amount__gt=0)]
        self.assertEqual(sum(pens), Decimal("200.00"))                       # 1% of 10,000 twice

    def test_stale_overdue_flag_does_not_show_overdue(self):
        from settings.utils import tenant_localdate
        loan = self.disbursed_loan()
        today = tenant_localdate()
        LoanApplication.objects.filter(pk=loan.pk).update(is_overdue=True, due_date=today + timedelta(days=7))
        LoanRepaymentSchedule.objects.filter(loan=loan).update(due_date=today + timedelta(days=7))
        loan.refresh_from_db()
        self.assertEqual(loan.display_status(today), "Active")


class OpeningBalanceTests(_PartnerFixture):

    def test_migrated_loan_gets_receivable_once(self):
        from django.core.management import call_command
        from finance.models.accounting import JournalEntry, LedgerSettings
        from finance.services import accounting_service as acc
        loan = self.disbursed_loan()                     # accounting off: no receivable posted
        LoanApplication.objects.filter(pk=loan.pk).update(imported_from="loandisk")
        LedgerSettings.objects.update_or_create(pk=1, defaults={"enabled": True})
        acc.seed_chart_of_accounts()
        call_command("post_opening_balances", schema=self.schema, dry_run=False)
        self.assertEqual(acc._account_balance(acc.PRINCIPAL, loan=loan), Decimal("10000.00"))
        call_command("post_opening_balances", schema=self.schema, dry_run=False)   # idempotent
        self.assertEqual(JournalEntry.objects.filter(source_type="opening_balance").count(), 1)


class LoanExtensionTests(_PartnerFixture):

    def test_vivian_15_days_at_15_to_30_days_at_30(self):
        from datetime import date, datetime
        from django.utils import timezone as tz
        loan = self.disbursed_loan(principal="9000")
        # Make it a one-payment 15-day loan at 15% released 18 Nov.
        rows = list(loan.repayment_schedule.order_by("installment_number"))
        LoanRepaymentSchedule.objects.filter(pk__in=[r.pk for r in rows[1:]]).delete()
        LoanRepaymentSchedule.objects.filter(pk=rows[0].pk).update(
            due_date=date(2026, 12, 3), principal_due=Decimal("9000"), interest_due=Decimal("1350"),
            fee_due=Decimal("0"), amount_due=Decimal("10350"), amount_paid=Decimal("0"), is_paid=False)
        LoanApplication.objects.filter(pk=loan.pk).update(
            disbursement_date=tz.make_aware(datetime(2026, 11, 18, 9, 0)), due_date=date(2026, 12, 3),
            interest_rate=Decimal("15"))
        url = f"/api/v1/loans/loan-applications/{loan.pk}/extend/"
        p = self.staff_call("get", url + "?days=30&rate=30", self.admin).json()
        self.assertEqual((p["due_date"], p["interest"], p["total"]), ("2026-12-18", "2700.00", "11700.00"))
        r = self.staff_call("post", url, self.admin, {"days": 30, "rate": 30})
        self.assertEqual(r.status_code, 200, r.content)
        loan.refresh_from_db()
        self.assertEqual((loan.due_date, loan.outstanding_balance, loan.interest_rate),
                         (date(2026, 12, 18), Decimal("11700.00"), Decimal("30.00")))
        r = self.staff_call("post", url, self.admin, {"days": 20, "rate": 20})    # can't shorten
        self.assertEqual(r.status_code, 400)


class DashboardLayoutTests(_PartnerFixture):

    def test_defaults_and_only_admin_changes_it(self):
        url = "/api/v1/analytics/dashboard-layout/"
        self.assertEqual(self.staff_call("get", url, self.officer).json(),
                         {"book_cards": False, "portfolio_cards": False, "recent_transactions": True})
        self.assertEqual(self.staff_call("patch", url, self.officer, {"portfolio_cards": True}).status_code, 403)
        r = self.staff_call("patch", url, self.admin, {"portfolio_cards": True, "recent_transactions": False})
        self.assertEqual(r.json(), {"book_cards": False, "portfolio_cards": True, "recent_transactions": False})
        self.assertTrue(self.staff_call("patch", url, self.admin, {"book_cards": True}).json()["book_cards"])
        self.assertEqual(self.staff_call("get", url, self.officer).json()["portfolio_cards"], True)
        self.assertEqual(self.staff_call("patch", url, self.admin, {"portfolio_cards": "yes"}).status_code, 400)


class LoanGraceOverrideTests(_PartnerFixture):

    def test_zero_grace_rolls_on_the_due_date(self):
        from datetime import date
        from loans.services.maturity_service import action_date, grace_days
        from settings.models.governance_settings import GovernanceSettings
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        gov.count_due_date = True
        gov.save()
        loan = self.disbursed_loan()
        self.product.maturity_grace_days = 7
        self.product.save(update_fields=["maturity_grace_days"])
        LoanApplication.objects.filter(pk=loan.pk).update(due_date=date(2026, 12, 28))
        loan.refresh_from_db()
        self.assertEqual(action_date(loan), date(2027, 1, 4))          # product's 7 days
        loan.maturity_grace_days = 0
        self.assertEqual(grace_days(loan), 0)
        self.assertEqual(action_date(loan), date(2026, 12, 28))        # on the due date


class MigratedClientLoanTests(_PartnerFixture):

    def _apply(self):
        return self.staff_call("post", "/api/v1/loans/loan-applications/add/", self.admin, {
            "applicant": self.member.pk, "loan_product": self.product.pk, "principal_amount": "5000"})

    def test_migrated_client_with_zero_limit_can_borrow(self):
        self.member.loan_limit = Decimal("0"); self.member.legacy_position = "closed"
        self.member.save(update_fields=["loan_limit", "legacy_position"])
        r = self._apply()
        self.assertIn(r.status_code, (200, 201), r.content)

    def test_new_client_with_zero_limit_still_blocked(self):
        self.member.loan_limit = Decimal("0")
        self.member.save(update_fields=["loan_limit"])
        r = self._apply()
        self.assertNotIn(r.status_code, (200, 201))

    def test_verify_kyc_and_activate_in_one_step(self):
        self.member.is_activated = False; self.member.is_kyc_verified = False
        self.member.save(update_fields=["is_activated", "is_kyc_verified"])
        with mock.patch("members.tasks.activation_notification.send_activation_notifications.apply_async"):
            r = self.staff_call("patch", f"/api/v1/members/{self.member.pk}/activate/", self.admin, {"verify_kyc": True})
        self.assertEqual(r.status_code, 200, r.content)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_kyc_verified and self.member.is_activated)

    def test_staff_sent_password_ignores_master_switches(self):
        from notifications.services.dispatcher import NotificationDispatcher
        from settings.models.notification_prefferences import NotificationPreferences
        prefs = NotificationPreferences.for_tenant()
        prefs.email_enabled = prefs.sms_enabled = False
        prefs.save()
        self.assertEqual(NotificationDispatcher._channel_flags("member_credentials_resent"), (True, True))
        self.assertEqual(NotificationDispatcher._channel_flags("member_activation"), (False, False))
