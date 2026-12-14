# loans/tests/test_collection_reminders.py
"""
Collection sheet "Send SMS": the preview shows the real message the send
will use, and a tenant without M-Pesa set up never texts "Paybill N/A".
"""
from django.db import connection

from loans.tests.test_accounting import _LoanFixture


class CollectionRemindersTests(_LoanFixture):

    def _first_due(self, loan):
        return loan.repayment_schedule.order_by("due_date").first()

    def test_daily_reminder_without_paybill(self):
        from loans.tasks.collection_reminders import build_reminders
        from notifications.services.template_loader import load_notification_templates
        loan = self._disbursed_loan("10000")
        due = self._first_due(loan)
        plan = build_reminders(connection.schema_name, "daily", [loan.pk], due.due_date.isoformat())
        self.assertTrue(plan["payment_setup_missing"])
        self.assertEqual(len(plan["messages"]), 1)
        msg = plan["messages"][0]
        self.assertEqual(msg["context"]["amount_due"], f"{due.total_due:,.0f}")
        _, sms, _ = load_notification_templates(msg["event"], msg["context"])
        self.assertIn(loan.application_ref, sms)
        self.assertIn("Please pay on time.", sms)
        self.assertNotIn("N/A", sms)

    def test_preview_endpoint(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        from django.test import Client
        loan = self._disbursed_loan("10000")
        due = self._first_due(loan)
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = connection.schema_name
        res = Client().get(
            f"/api/v1/loans/collection-sheets/daily/send-sms/?loan_ids={loan.pk}&date={due.due_date.isoformat()}",
            HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
            HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual((body["count"], body["kind"]), (1, "Payment reminder"))
        self.assertIn(loan.application_ref, body["samples"][0]["text"])


class CollectionSheetDateRangeTests(_LoanFixture):
    """Missed / past-maturity sheets filtered by when the installment fell due / the loan matured."""

    def test_missed_and_matured_between(self):
        from datetime import timedelta
        from loans.services import collection_sheet_service as cs
        loan = self._disbursed_loan("10000")
        rows = list(loan.repayment_schedule.order_by("due_date"))
        first, last = rows[0].due_date, rows[-1].due_date
        today = last + timedelta(days=5)          # every installment missed, loan past maturity
        qs = cs.open_loans()
        # No range: everything missed before today.
        [all_rows] = cs.missed_sheet(qs, today)
        self.assertEqual(all_rows["missed_count"], len(rows))
        # Only the first installment's day.
        [one] = cs.missed_sheet(qs, today, first, first)
        self.assertEqual((one["missed_count"], one["oldest_missed_date"]), (1, first))
        # A day with nothing due.
        self.assertEqual(cs.missed_sheet(qs, today, first - timedelta(days=3), first - timedelta(days=1)), [])
        # Matured between: in range → listed; range before maturity → not.
        self.assertEqual(len(cs.past_maturity_sheet(qs, today, last, today)), 1)
        self.assertEqual(cs.past_maturity_sheet(qs, today, first, last - timedelta(days=1)), [])

    def test_due_date_sheet(self):
        """Loans by their own due date, future included; a loan due outside the range never shows."""
        from datetime import timedelta
        from decimal import Decimal
        from loans.services import collection_sheet_service as cs
        from loans.tasks.collection_reminders import build_reminders
        loan = self._disbursed_loan("10000")
        loan.refresh_from_db()
        due, qs = loan.due_date, cs.open_loans()
        today = due - timedelta(days=10)          # a look-ahead: the due date is still to come
        [row] = cs.due_date_sheet(qs, today, today, due)
        self.assertEqual((row["maturity_date"], row["days_to_due"]), (due, 10))
        self.assertEqual(row["amount_paid"] + row["outstanding_balance"], row["total_repayable"])
        # Its installments fall due inside this window, but the loan itself doesn't — not listed.
        self.assertEqual(cs.due_date_sheet(qs, today, today, due - timedelta(days=1)), [])
        self.assertEqual(cs.due_date_sheet(qs, today, due + timedelta(days=1), due + timedelta(days=30)), [])
        # Part-paid still listed, with what's left.
        first = loan.repayment_schedule.order_by("due_date").first()
        first.amount_paid = Decimal("100.00"); first.save(update_fields=["amount_paid"])
        loan.recalculate_outstanding_balance()
        [row] = cs.due_date_sheet(qs, today, due, due)
        self.assertEqual(row["amount_paid"], row["total_repayable"] - row["outstanding_balance"])
        self.assertGreater(row["amount_paid"], 0)
        # Send SMS: a payment reminder for the balance and the loan's due date.
        [msg] = build_reminders(connection.schema_name, "due_date", [loan.id])["messages"]
        self.assertEqual(msg["event"], "loan_repayment_reminder")
        self.assertEqual(msg["context"]["due_date"], due.strftime("%B %d, %Y"))


class CreditAdminOwnSheetTests(_LoanFixture):
    """Settings → "Credit admins collect only their own loans"."""

    def test_only_their_own_loans_when_switched_on(self):
        from types import SimpleNamespace
        from loans.api.views.collection_sheets import _scoped_loans, _sheet_loans, own_loans_only
        from settings.models.governance_settings import GovernanceSettings
        from tenant_accounts.models.tenant_user import TenantUser

        loan = self._disbursed_loan("10000")
        type(loan).objects.filter(pk=loan.pk).update(assigned_officer=self.admin)

        def req(me, **params):
            return SimpleNamespace(user=SimpleNamespace(tenant_profile=me), query_params=params)

        # A credit admin who has the loan, one who doesn't, and the owner.
        holder = TenantUser.objects.get(pk=self.admin.pk)
        holder.role = "credit_admin"
        other = TenantUser.objects.get(pk=self.member.tenant_user_id)
        other.role = "credit_admin"

        # Off (the default): everyone sees everything, as before.
        GovernanceSettings.objects.update_or_create(id=1, defaults={"credit_admins_own_collection_sheet": False})
        self.assertEqual(_sheet_loans(req(other)).count(), 1)
        self.assertFalse(own_loans_only(req(other)))

        GovernanceSettings.objects.filter(id=1).update(credit_admins_own_collection_sheet=True)
        self.assertEqual(_sheet_loans(req(holder)).count(), 1)
        self.assertEqual(_sheet_loans(req(other)).count(), 0)
        # Picking another officer can't get round it.
        self.assertEqual(_scoped_loans(req(other, officer_id=str(holder.pk))).count(), 0)
        # A collector given "See every loan" keeps the full list.
        other.permissions = {"collection_sheets": ["view", "view_all"]}
        self.assertEqual(_sheet_loans(req(other)).count(), 1)
        self.assertFalse(own_loans_only(req(other)))
        # The business admin still sees everything.
        self.assertEqual(_sheet_loans(req(self.admin)).count(), 1)
