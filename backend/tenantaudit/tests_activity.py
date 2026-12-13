# tenantaudit/tests_activity.py
"""
Activity Log: edits are recorded with who, when and before → after; secrets
never appear; the log can't be changed or deleted; bulk work is summarised;
and the API gives the full log to admins/auditors and a record's history to
any staff member.
"""
from datetime import timedelta
from decimal import Decimal

from django.test import RequestFactory
from django.utils import timezone

from loans.tests.test_accounting import _LoanFixture
from tenantaudit import activity
from tenantaudit.models.activity_log import ActivityLog


class _ActivityFixture(_LoanFixture):

    def as_admin(self):
        request = RequestFactory().post("/api/v1/members/1/", REMOTE_ADDR="41.90.1.2")
        request.user = self.admin.user
        return activity.acting_as(request)

    def latest(self, **filters):
        return ActivityLog.objects.filter(**filters).order_by("-id").first()


class RecordingTests(_ActivityFixture):

    def test_client_edit_records_who_and_before_after(self):
        tu = self.member.tenant_user
        with self.as_admin():
            tu.phone_number = "+254799000111"
            tu.save()
            self.member.loan_limit = Decimal("50000")
            self.member.save()

        phone = self.latest(member_id=self.member.pk, changes__0__field="phone_number")
        self.assertEqual(phone.actor_name, self.admin.full_name)
        self.assertEqual(phone.actor_role, "Business Admin")
        self.assertEqual(phone.ip_address, "41.90.1.2")
        self.assertEqual(phone.area, "client")
        self.assertEqual((phone.changes[0]["old"], phone.changes[0]["new"]), ("+254700000091", "+254799000111"))
        self.assertIn("Changed phone number on client", phone.summary)
        limit = self.latest(member_id=self.member.pk, changes__0__field="loan_limit")
        self.assertEqual(limit.changes[0]["new"], "50,000.00")

    def test_balance_updates_and_unchanged_saves_are_not_logged(self):
        before = ActivityLog.objects.count()
        self.member.account_balance = Decimal("10")
        self.member.save(update_fields=["account_balance"])
        self.member.save()
        extra = list(ActivityLog.objects.order_by("id")[before:])
        self.assertEqual([e.changes for e in extra], [])

    def test_new_client_is_one_entry(self):
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        before = ActivityLog.objects.count()
        with self.as_admin():
            Member.objects.create(tenant_user=TenantUser.objects.create_member(
                first_name="New", last_name="Client", phone_number="+254700000095"), credit_score=50)
        added = list(ActivityLog.objects.order_by("id")[before:])
        self.assertEqual(len(added), 1)
        self.assertTrue(added[0].summary.startswith("Added client New Client"))

    def test_loan_lifecycle_on_one_timeline(self):
        with self.as_admin():
            loan = self._disbursed_loan("10000")
            self._repay(loan, "1000")
        history = list(ActivityLog.objects.filter(loan_id=loan.pk).order_by("id"))
        self.assertTrue(history[0].summary.startswith(f"Created loan {loan.application_ref}"))
        actions = [h.action for h in history]
        self.assertIn("approved", actions)
        self.assertIn("disbursed", actions)
        self.assertTrue(all(h.member_id == self.member.pk for h in history))

    def test_system_actor_without_request(self):
        self.member.credit_score = 10
        self.member.save()
        self.assertEqual(self.latest(member_id=self.member.pk).actor_name, "System")

    def test_secrets_are_masked(self):
        from django.db import models
        field = models.CharField(name="consumer_secret")
        field.name = "consumer_secret"
        spec = activity.Watch("integration", "M-Pesa setup")
        change = activity._diff(spec, field, "old-secret", "new-secret")[0]
        self.assertEqual((change["old"], change["new"], change["masked"]), (activity.MASK, activity.MASK, True))

    def test_suppressed_writes_nothing(self):
        before = ActivityLog.objects.count()
        with activity.suppressed():
            self.member.credit_score = 11
            self.member.save()
        self.assertEqual(ActivityLog.objects.count(), before)

    def test_failed_login_recorded(self):
        from tenantaudit.utils import log_access
        request = RequestFactory().post("/api/v1/auth/login/", REMOTE_ADDR="10.0.0.9")
        log_access(user=self.admin.user, action="login", request=request, success=False,
                   metadata={"reason": "bad_credentials"})
        entry = self.latest(area="access")
        self.assertEqual(entry.summary, "Failed login (wrong password)")
        self.assertEqual(entry.actor_name, self.admin.full_name)


class ImmutabilityTests(_ActivityFixture):

    def test_cannot_change_or_delete(self):
        entry = activity.log_event("client", "update", "something")
        with self.assertRaises(PermissionError):
            entry.summary = "edited"
            entry.save()
        with self.assertRaises(PermissionError):
            entry.delete()
        with self.assertRaises(PermissionError):
            ActivityLog.objects.filter(pk=entry.pk).update(summary="x")
        with self.assertRaises(PermissionError):
            ActivityLog.objects.filter(pk=entry.pk).delete()


class ActivityApiTests(_ActivityFixture):

    def _get(self, path, user=None):
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user((user or self.admin).user)
        refresh["schema"] = connection.schema_name
        return Client().get(f"/api/v1/audits/{path}", HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}",
                            HTTP_X_TENANT=connection.schema_name, HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https")

    def test_admin_reads_filters_and_exports(self):
        with self.as_admin():
            self.member.credit_score = 77
            self.member.save()
        res = self._get("activity/?area=client")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertGreaterEqual(body["count"], 1)
        self.assertEqual(body["results"][0]["actor"], self.admin.full_name)
        self.assertEqual(self._get(f"activity/?member={self.member.pk}").json()["results"][0]["member_id"], self.member.pk)
        self.assertEqual(self._get("activity/?actor=system&area=client&q=credit").json()["count"], 0)
        csv = self._get("activity/?export=csv")
        self.assertIn("text/csv", csv["Content-Type"])
        self.assertIn("Credit score", csv.content.decode())
        self.assertEqual(self.latest(area="export").summary, "Exported the activity log (CSV)")
        self.assertEqual(self._get("activity/actors/").json()["results"][0]["id"], self.admin.pk)

    def test_loan_officer_sees_record_history_only(self):
        from tenant_accounts.models.tenant_user import TenantUser
        officer = TenantUser.objects.create_loan_officer(
            first_name="Lo", last_name="Officer", phone_number="+254700000096",
            email="lo.officer@example.com", password="TestPass123!",
        ) if hasattr(TenantUser.objects, "create_loan_officer") else None
        if officer is None:
            self.skipTest("no loan-officer factory")
        self.assertEqual(self._get("activity/", user=officer).status_code, 403)
        self.assertEqual(self._get(f"activity/?member={self.member.pk}", user=officer).status_code, 200)


class PruneTests(_ActivityFixture):

    def test_only_old_page_views_go(self):
        from tenantaudit.models.audit_log import TenantAuditLog
        from tenantaudit.tasks import _prune
        old = timezone.now() - timedelta(days=120)
        read = TenantAuditLog.objects.create(category="access", action="view", metadata={"method": "GET"})
        write = TenantAuditLog.objects.create(category="access", action="view", metadata={"method": "POST"})
        login = TenantAuditLog.objects.create(category="access", action="login", metadata={"success": True})
        fresh = TenantAuditLog.objects.create(category="access", action="view", metadata={"method": "GET"})
        TenantAuditLog.objects.filter(pk__in=[read.pk, write.pk, login.pk]).update(created_at=old)
        self.assertEqual(_prune(TenantAuditLog, timezone.now() - timedelta(days=90)), 1)
        self.assertEqual(set(TenantAuditLog.objects.values_list("pk", flat=True)) & {read.pk, write.pk, login.pk, fresh.pk},
                         {write.pk, login.pk, fresh.pk})
