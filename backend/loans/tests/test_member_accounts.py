# loans/tests/test_member_accounts.py
"""
Member accounts (finance.services.member_accounts): account types an
organisation sets up (e.g. Repossession / REPO), paybill payments routed to
them by <ID>#<code>, and the Reconciliation moves between loans and accounts —
the account balances, loan schedules and (when on) the books must agree.
"""
from decimal import Decimal
from unittest import mock

from finance.models.accounting import LedgerSettings
from finance.models.member_wallet import MemberAccountType, MemberWalletAccount
from finance.models.reconciliation import SuspenseItem
from finance.services import accounting_service as acc
from finance.services import reconciliation_service as recon
from finance.services.member_accounts import account_for, split_account_code
from integrations.views.c2b_callback import MpesaConfirmationView
from loans.tests.test_accounting import _balance
from loans.tests.test_reconciliation import Kind, _ReconFixture

D = Decimal
_quiet = [
    mock.patch("loans.tasks.repayment_notification.send_repayment_confirmation_task.delay"),
    mock.patch("loans.tasks.loan_completion_notification.send_loan_completion_notification_task.delay"),
]


class _AccountsFixture(_ReconFixture):

    def setUp(self):
        super().setUp()
        for p in _quiet:
            p.start()
            self.addCleanup(p.stop)
        self.repo = MemberAccountType.objects.create(name="Repossession", code="REPO")
        self.sav = MemberAccountType.objects.create(name="Savings", code="SAV")
        recon.wallet_for(self.other)
        recon.wallet_for(self.member)

    def _held(self, member, account_type=None):
        qs = MemberWalletAccount.objects.filter(member=member)
        qs = qs.filter(account_type=account_type) if account_type else qs.filter(account_type__isnull=True)
        w = qs.first()
        return w.balance if w else D("0")


class ParseTests(_AccountsFixture):

    def test_split_account_code(self):
        self.assertEqual(split_account_code("12345678#REPO"), ("12345678", self.repo))
        self.assertEqual(split_account_code(" 12345678 # repo "), ("12345678", self.repo))
        self.assertEqual(split_account_code("12345678")[1], None)
        self.assertEqual(split_account_code("12345678#NOPE"), ("12345678#NOPE", None))
        self.assertEqual(split_account_code("12345678#")[1], None)
        self.repo.is_active = False
        self.repo.save()
        self.assertEqual(split_account_code("12345678#REPO")[1], None)

    def test_bank_reference_keeps_the_code(self):
        from banking.services.references import parse_reference
        self.assertEqual(split_account_code(parse_reference("MINT#12345678#REPO")), ("12345678", self.repo))

    def test_one_account_per_type_and_overpayments_stay_in_client_balance(self):
        a = account_for(self.other, self.repo)
        self.assertEqual(account_for(self.other, self.repo), a)
        self.assertEqual(a.account_number, f"{self.other.membership_number}-REPO")
        self.assertNotEqual(account_for(self.other), a)

        loan = self._disbursed_loan("1000")
        from loans.services.repayment_schedule_service import LoanScheduleService
        over = LoanScheduleService.allocate_payment(loan=loan, amount=self._total_due(loan) + D("250"))
        LoanScheduleService.credit_overpayment(loan=loan, overpayment=over, description="over")
        self.assertEqual(self._held(self.member), D("250"))
        self.assertEqual(self._held(self.member, self.repo), D("0"))


class PaybillTests(_AccountsFixture):

    def test_id_hash_code_pays_the_account_not_the_loan(self):
        loan = self._disbursed_loan("10000")
        self.member.id_number = "11112222"
        self.member.save(update_fields=["id_number"])
        c2b = self._c2b("4000", bill_ref="11112222#REPO", phone="254799999999")
        MpesaConfirmationView()._route(c2b)

        self.assertEqual(self._held(self.member, self.repo), D("4000"))
        self.assertEqual(self._paid(loan), D("0"))
        c2b.refresh_from_db()
        self.assertEqual(c2b.status, "completed")
        self.assertFalse(SuspenseItem.objects.exists())

        MpesaConfirmationView()._route(c2b)                         # M-Pesa re-sends: nothing twice
        self.assertEqual(self._held(self.member, self.repo), D("4000"))

    def test_plain_id_still_pays_the_loan(self):
        loan = self._disbursed_loan("10000")
        self.member.id_number = "11112222"
        self.member.save(update_fields=["id_number"])
        MpesaConfirmationView()._route(self._c2b("3000", bill_ref="11112222", phone="254799999999"))
        self.assertEqual(self._paid(loan), D("3000"))
        self.assertEqual(self._held(self.member, self.repo), D("0"))

    def test_unknown_client_goes_to_unmatched_with_the_account_suggested(self):
        self._disbursed_loan("10000")
        c2b = self._c2b("700", bill_ref="00000000#REPO", phone="254799999999")
        MpesaConfirmationView()._route(c2b)
        item = SuspenseItem.objects.get(c2b_transaction=c2b)
        self.assertEqual(item.status, SuspenseItem.Status.OPEN)

        from finance.api.views.reconciliation_views import _item_json
        self.assertEqual(_item_json(item)["suggested_account_type"]["code"], "REPO")

        self._act(Kind.ALLOCATE_TO_WALLET, suspense_item=item, to_member=self.member, to_account_type=self.repo)
        self.assertEqual(self._held(self.member, self.repo), D("700"))
        self.assertEqual(self._held(self.member), D("0"))


class TransferTests(_AccountsFixture):

    def test_repayment_moved_into_an_account_part_stays_on_loan(self):
        loan = self._disbursed_loan("10000")
        entry = self._repay(loan, "3000")
        action = self._act(Kind.REPAYMENT_TO_ACCOUNT, ledger_entry=entry, amount="1000", to_account_type=self.repo)
        self.assertEqual(action.status, "done", action.result)
        self.assertEqual(action.to_member, self.member)               # defaults to the payer
        self.assertEqual(self._held(self.member, self.repo), D("1000"))
        self.assertEqual(self._paid(loan), D("2000"))

        with self.assertRaises(recon.ReconciliationError):             # already reversed
            self._act(Kind.REPAYMENT_TO_ACCOUNT, ledger_entry=entry, to_account_type=self.repo)

    def test_repayment_to_another_clients_account(self):
        loan = self._disbursed_loan("10000")
        entry = self._repay(loan, "2000")
        self._act(Kind.REPAYMENT_TO_ACCOUNT, ledger_entry=entry, to_member=self.other, to_account_type=self.sav)
        self.assertEqual(self._held(self.other, self.sav), D("2000"))
        self.assertEqual(self._paid(loan), D("0"))

    def test_account_to_loan_and_account_to_account(self):
        account_for(self.member, self.repo)
        item = recon.record_unmatched_c2b(self._c2b("5000"))
        self._act(Kind.ALLOCATE_TO_WALLET, suspense_item=item, to_member=self.member, to_account_type=self.repo)

        loan = self._disbursed_loan("10000")
        self._act(Kind.WALLET_TO_LOAN, amount="1500", from_member=self.member, from_account_type=self.repo, to_loan=loan)
        self.assertEqual(self._held(self.member, self.repo), D("3500"))
        self.assertEqual(self._paid(loan), D("1500"))

        self._act(Kind.WALLET_TO_WALLET, amount="1000", from_member=self.member, from_account_type=self.repo,
                  to_member=self.member, to_account_type=self.sav)
        self.assertEqual(self._held(self.member, self.repo), D("2500"))
        self.assertEqual(self._held(self.member, self.sav), D("1000"))

        self._act(Kind.WALLET_TO_WALLET, amount="500", from_member=self.member, from_account_type=self.repo,
                  to_member=self.other, to_account_type=None)
        self.assertEqual(self._held(self.other), D("500"))

        with self.assertRaises(recon.ReconciliationError):             # same account
            self._act(Kind.WALLET_TO_WALLET, amount="10", from_member=self.member, from_account_type=self.repo,
                      to_member=self.member, to_account_type=self.repo)
        with self.assertRaises(recon.ReconciliationError):             # Client balance is empty
            self._act(Kind.WALLET_TO_WALLET, amount="10", from_member=self.member, to_member=self.member,
                      to_account_type=self.repo)


class BooksTests(_AccountsFixture):

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def _assert_balanced(self):
        from django.db.models import Sum
        from finance.models.accounting import JournalLine
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"], agg["c"])

    def test_each_account_type_has_its_own_liability(self):
        self.member.id_number = "11112222"
        self.member.save(update_fields=["id_number"])
        MpesaConfirmationView()._route(self._c2b("4000", bill_ref="11112222#REPO", phone="254799999999"))
        self.repo.refresh_from_db()
        code = self.repo.ledger_account_code
        self.assertTrue(code.startswith("21"))
        self.assertEqual(_balance(code), D("-4000"))                  # credit balance: money held
        self.assertEqual(_balance(acc.MPESA, entry__source_type="account_deposit"), D("4000"))

        loan = self._disbursed_loan("10000")
        self._act(Kind.WALLET_TO_LOAN, amount="1000", from_member=self.member, from_account_type=self.repo, to_loan=loan)
        self.assertEqual(_balance(code), D("-3000"))

        self._act(Kind.WALLET_TO_WALLET, amount="1000", from_member=self.member, from_account_type=self.repo,
                  to_member=self.member, to_account_type=None)
        self.assertEqual(_balance(code), D("-2000"))
        self.assertEqual(_balance(acc.WALLET), D("-1000"))

        entry = self._repay(loan, "500")
        self._act(Kind.REPAYMENT_TO_ACCOUNT, ledger_entry=entry, to_account_type=self.repo)
        self.assertEqual(_balance(code), D("-2500"))
        self.assertEqual(_balance(acc.SUSPENSE), D("0"))
        self._assert_balanced()


class AccountApiTests(_AccountsFixture):

    def _call(self, method, path, payload=None, user=None):
        import json
        from django.db import connection
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user((user or self.admin).user)
        refresh["schema"] = connection.schema_name
        kwargs = dict(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}", HTTP_X_TENANT=connection.schema_name,
                      HTTP_HOST="localhost", HTTP_X_FORWARDED_PROTO="https")
        if payload is not None:
            kwargs.update(data=json.dumps(payload), content_type="application/json")
        return getattr(Client(), method)(f"/api/v1/finance/{path}", **kwargs)

    def test_account_types_and_member_accounts(self):
        res = self._call("post", "account-types/", {"name": "Deposit", "code": "#dep"})
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["code"], "DEP")
        self.assertEqual(self._call("post", "account-types/", {"name": "Dup", "code": "repo"}).status_code, 400)
        self.assertEqual(self._call("post", "account-types/", {"name": "Bad", "code": "R"}).status_code, 400)
        names = [t["name"] for t in self._call("get", "account-types/").json()["results"]]
        self.assertIn("Deposit", names)

        self.member.id_number = "11112222"
        self.member.save(update_fields=["id_number"])
        account_for(self.member, self.repo)
        data = self._call("get", f"member-accounts/{self.member.pk}/").json()
        labels = [a["label"] for a in data["accounts"]]
        self.assertEqual(labels[0], "Client balance")
        repo = next(a for a in data["accounts"] if a["label"] == "Repossession")
        self.assertEqual(repo["paybill_account"], "11112222#REPO")

    def test_only_business_admin_sets_up_types(self):
        from tenant_accounts.models.tenant_user import TenantUser
        officer = TenantUser.objects.create_loan_officer(
            first_name="Lo", last_name="Officer", phone_number="+254700000094", email="lo@example.com",
            password="TestPass123!",
        )
        self.assertEqual(self._call("post", "account-types/", {"name": "X", "code": "XX"}, user=officer).status_code, 403)
        self.assertEqual(self._call("get", "account-types/", user=officer).status_code, 200)
