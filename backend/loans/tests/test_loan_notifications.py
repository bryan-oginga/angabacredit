"""New loan applications alert everyone who can approve them (bell + phone push)."""
from decimal import Decimal
from unittest import mock

from loans.models.loan_application import LoanApplication
from loans.services.loan_notifications import notify_new_application
from loans.tests.test_accounting import _LoanFixture

PUSH = "notifications.services.push_service.push_notification"


class NewApplicationNotificationTests(_LoanFixture):

    def setUp(self):
        super().setUp()
        from tenant_accounts.models.tenant_user import TenantUser
        self.manager = TenantUser.objects.create_branch_manager(
            first_name="Mary", last_name="Manager", phone_number="+254700000071",
            email="mary@example.com", password="TestPass123!",
        )
        self.officer = TenantUser.objects.create_loan_officer(   # no loans.approve by default
            first_name="Otto", last_name="Officer", phone_number="+254700000072",
            email="otto@example.com", password="TestPass123!",
        )

    def _loan(self):
        return LoanApplication.objects.create(
            applicant=self.member, loan_product=self.product, principal_amount=Decimal("5000"),
        )

    def test_approvers_are_alerted_but_not_the_person_who_entered_it(self):
        loan = self._loan()
        with mock.patch(PUSH) as push, self.captureOnCommitCallbacks(execute=True):
            notify_new_application(loan, created_by=self.manager)
        notified = {c.kwargs["user_id"] for c in push.call_args_list}
        self.assertEqual(notified, {self.admin.user_id})          # manager entered it; officer can't approve
        self.assertEqual(push.call_args.kwargs["event_type"], "loan_applied")
        self.assertEqual(push.call_args.kwargs["data"]["loan_id"], loan.pk)

    def test_client_application_alerts_admin_and_manager(self):
        loan = self._loan()
        with mock.patch(PUSH) as push, self.captureOnCommitCallbacks(execute=True):
            notify_new_application(loan, created_by=self.member.tenant_user, source="online")
        notified = {c.kwargs["user_id"] for c in push.call_args_list}
        self.assertEqual(notified, {self.admin.user_id, self.manager.user_id})
        self.assertIn("(online)", push.call_args.kwargs["title"])
