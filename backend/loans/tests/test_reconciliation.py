# loans/tests/test_reconciliation.py
"""
Reconciliation (finance.services.reconciliation_service): unmatched M-Pesa
payments assigned or refunded, member balances moved, wrong repayments
reversed — the schedule, ledger, wallets and (when on) the books must all
agree afterwards, and approval must hold money until a second admin says yes.
"""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from finance.models.accounting import LedgerSettings
from finance.models.c2b_transactions import MpesaC2BTransaction
from finance.models.general_ledger import GeneralLedger
from finance.models.member_wallet import MemberWalletAccount
from finance.models.reconciliation import ReconciliationAction, ReconciliationSettings, SuspenseItem
from finance.services import accounting_service as acc
from finance.services import reconciliation_service as recon
from loans.tests.test_accounting import _balance, _LoanFixture

Kind = ReconciliationAction.Kind
D = Decimal


class _ReconFixture(_LoanFixture):

    def setUp(self):
        super().setUp()
        from members.models.member import Member
        from tenant_accounts.models.tenant_user import TenantUser
        self.other = Member.objects.create(
            tenant_user=TenantUser.objects.create_member(first_name="Grace", last_name="Guarantor",
                                                         phone_number="+254700000092"),
            credit_score=90, loan_limit=D("1000000.00"), id_number="12345678",
        )
        self._n = 0

    def _c2b(self, amount, bill_ref="99999999", phone="254700000092", minutes_ago=0):
        self._n += 1
        c2b = MpesaC2BTransaction.objects.create(
            trans_id=f"QX{self._n:08d}", transaction_type="Pay Bill", trans_amount=D(amount),
            business_short_code="600000", bill_ref_number=bill_ref, msisdn=phone,
            first_name="Grace", last_name="Guarantor", trans_time=timezone.now(),
        )
        if minutes_ago:
            MpesaC2BTransaction.objects.filter(pk=c2b.pk).update(created_at=timezone.now() - timedelta(minutes=minutes_ago))
        return c2b

    def _act(self, kind, amount=None, by=None, **fields):
        return recon.request_action(kind=kind, amount=amount, reason="test", requested_by=by or self.admin, **fields)

    def _paid(self, loan):
        return loan.repayment_schedule.aggregate(t=Sum("amount_paid"))["t"] or D("0")

    def _wallet(self, member):
        w = MemberWalletAccount.objects.filter(member=member).first()
        return w.balance if w else D("0")

    def _total_due(self, loan):
        return sum((r.total_due for r in loan.repayment_schedule.all()), D("0"))


class SuspenseTests(_ReconFixture):

    def test_unmatched_payment_assigned_to_a_loan(self):
        loan = self._disbursed_loan("10000")
        item = recon.record_unmatched_c2b(self._c2b("3000"))
        self.assertEqual(item.status, SuspenseItem.Status.OPEN)

        action = self._act(Kind.ALLOCATE_TO_LOAN, suspense_item=item, to_loan=loan)
        self.assertEqual(action.status, ReconciliationAction.Status.DONE)
        item.refresh_from_db()
        self.assertEqual(item.status, SuspenseItem.Status.ALLOCATED)
        self.assertEqual(item.allocated_loan, loan)
        self.assertEqual(self._paid(loan), D("3000"))
        entry = GeneralLedger.objects.get(loan_application=loan, ledger_origin="suspense_allocation")
        self.assertEqual(entry.amount, D("3000"))
        self.assertEqual(item.c2b_transaction.status, "completed")

        with self.assertRaises(recon.ReconciliationError):          # can't assign it twice
            self._act(Kind.ALLOCATE_TO_LOAN, suspense_item=item, to_loan=loan)

    def test_sync_picks_up_old_strays_only(self):
        loan = self._disbursed_loan("10000")
        stray = self._c2b("500", minutes_ago=60)
        self._c2b("700")                                             # may still be mid-callback
        handled = self._c2b("900", minutes_ago=60)
        GeneralLedger.objects.create(member=self.member, entry_type="CREDIT", transaction_type="REPAYMENT",
                                     amount=D("900"), balance_before=0, balance_after=900, loan_application=loan,
                                     c2b_transaction=handled, description="paid")
        self.assertEqual(recon.sync_unmatched_mpesa(), 1)
        self.assertEqual(list(SuspenseItem.objects.values_list("c2b_transaction", flat=True)), [stray.pk])
        self.assertEqual(recon.sync_unmatched_mpesa(), 0)

    def test_suggestions_find_the_member(self):
        item = recon.record_unmatched_c2b(self._c2b("100", bill_ref="12345678"))
        members = [m for m, _ in recon.suggest_members(item)]
        self.assertEqual(members[0], self.other)

    def test_to_member_balance_and_refund(self):
        item = recon.record_unmatched_c2b(self._c2b("1200"))
        self._act(Kind.ALLOCATE_TO_WALLET, suspense_item=item, to_member=self.other)
        self.assertEqual(self._wallet(self.other), D("1200"))

        item2 = recon.record_unmatched_c2b(self._c2b("400"))
        with self.assertRaises(recon.ReconciliationError):          # refund needs a method
            self._act(Kind.REFUND_SUSPENSE, suspense_item=item2)
        self._act(Kind.REFUND_SUSPENSE, suspense_item=item2, refund_method="MPESA")
        item2.refresh_from_db()
        self.assertEqual(item2.status, SuspenseItem.Status.REFUNDED)


class BalanceTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        recon.wallet_for(self.other)
        item = recon.record_unmatched_c2b(self._c2b("5000"))
        self._act(Kind.ALLOCATE_TO_WALLET, suspense_item=item, to_member=self.other)

    def test_guarantor_balance_pays_borrowers_loan(self):
        loan = self._disbursed_loan("10000")
        self._act(Kind.WALLET_TO_LOAN, amount="2000", from_member=self.other, to_loan=loan)
        self.assertEqual(self._wallet(self.other), D("3000"))
        self.assertEqual(self._paid(loan), D("2000"))
        self.assertTrue(GeneralLedger.objects.filter(loan_application=loan, ledger_origin="wallet_apply").exists())

    def test_cannot_overspend_or_overpay(self):
        loan = self._disbursed_loan("1000")
        with self.assertRaises(recon.ReconciliationError):
            self._act(Kind.WALLET_TO_WALLET, amount="6000", from_member=self.other, to_member=self.member)
        with self.assertRaises(recon.ReconciliationError):
            self._act(Kind.WALLET_TO_LOAN, amount=str(self._total_due(loan) + 1), from_member=self.other, to_loan=loan)

    def test_transfer_and_refund(self):
        self._act(Kind.WALLET_TO_WALLET, amount="1500", from_member=self.other, to_member=self.member)
        self.assertEqual(self._wallet(self.other), D("3500"))
        self.assertEqual(self._wallet(self.member), D("1500"))
        self._act(Kind.WALLET_REFUND, amount="500", from_member=self.member, refund_method="CASH")
        self.assertEqual(self._wallet(self.member), D("1000"))


class ReversalTests(_ReconFixture):

    def test_wrong_repayment_moves_to_the_right_loan(self):
        wrong = self._disbursed_loan("10000")
        entry = self._repay(wrong, "3000")
        self._act(Kind.REVERSE_REPAYMENT, ledger_entry=entry)

        wrong.refresh_from_db()
        self.assertEqual(self._paid(wrong), D("0"))
        self.assertEqual(wrong.outstanding_balance, self._total_due(wrong))
        item = SuspenseItem.objects.get(reversed_entry=entry)
        self.assertEqual((item.source, item.status, item.amount), ("reversal", "open", D("3000")))
        self.assertTrue(GeneralLedger.objects.filter(transaction_type="REVERSAL", amount=D("3000")).exists())
        self.member.refresh_from_db()
        self.assertEqual(self.member.account_balance,
                         GeneralLedger.objects.filter(member=self.member).exclude(
                             transaction_type__in=["SAVINGS", "WITHDRAWAL"]).order_by("-id").first().balance_after)

        with self.assertRaises(recon.ReconciliationError):          # once only
            self._act(Kind.REVERSE_REPAYMENT, ledger_entry=entry)

        from loans.models.loan_application import LoanApplication
        right = LoanApplication.objects.create(applicant=self.other, loan_product=self.product,
                                               principal_amount=D("10000"))
        from loans.services.approval_service import LoanApprovalService
        from loans.services.disbursement_service import LoanDisbursementService
        LoanApprovalService.approve(right, approved_by=self.admin)
        LoanDisbursementService.disburse(right, enqueue=False, disbursed_by=self.admin)
        right.refresh_from_db()
        self._act(Kind.ALLOCATE_TO_LOAN, suspense_item=item, to_loan=right)
        self.assertEqual(self._paid(right), D("3000"))

    def test_reversing_payment_that_closed_loan_takes_back_overpayment_and_reopens(self):
        loan = self._disbursed_loan("1000")
        due = self._total_due(loan)
        first = self._repay(loan, str(due - 100))
        from loans.services.repayment_schedule_service import LoanScheduleService
        over = LoanScheduleService.allocate_payment(loan=loan, amount=D("600"))
        LoanScheduleService.credit_overpayment(loan=loan, overpayment=over, description="over")
        from finance.services.general_ledger_service import GeneralLedgerService
        GeneralLedgerService.record_repayment(member=self.member, loan=loan, amount=D("600"),
                                              transaction_type="MANUAL_REPAYMENT", ledger_origin="manual_repayment",
                                              description="Manual repayment via CASH", notify=False)
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, "Closed")
        self.assertEqual(self._wallet(self.member), D("500"))

        self._act(Kind.REVERSE_REPAYMENT, ledger_entry=first)
        loan.refresh_from_db()
        # Only the 600 stands: it covers 600 of the schedule, nothing left over.
        self.assertEqual(self._wallet(self.member), D("0"))
        self.assertEqual(self._paid(loan), D("600"))
        self.assertEqual(loan.loan_status, "Active")
        self.assertFalse(loan.payment_complete)


class ApprovalTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        from tenant_accounts.models.tenant_user import TenantUser
        self.admin2 = TenantUser.objects.create_business_admin(
            first_name="Second", last_name="Admin", phone_number="+254700000093",
            email="second.admin@example.com", password="TestPass123!",
        )
        s = ReconciliationSettings.get()
        s.require_approval, s.approval_threshold = True, D("1000")
        s.save()

    def test_maker_checker(self):
        loan = self._disbursed_loan("10000")
        small = recon.record_unmatched_c2b(self._c2b("500"))
        self.assertEqual(self._act(Kind.ALLOCATE_TO_LOAN, suspense_item=small, to_loan=loan).status, "done")

        item = recon.record_unmatched_c2b(self._c2b("4000"))
        action = self._act(Kind.ALLOCATE_TO_LOAN, suspense_item=item, to_loan=loan)
        self.assertEqual(action.status, "pending")
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")
        self.assertEqual(self._paid(loan), D("500"))                 # nothing moved yet

        with self.assertRaises(recon.ReconciliationError):
            recon.approve(action, self.admin)                         # not your own
        recon.approve(action, self.admin2)
        action.refresh_from_db()
        self.assertEqual((action.status, action.decided_by), ("done", self.admin2))
        self.assertEqual(self._paid(loan), D("4500"))

    def test_reject_reopens(self):
        loan = self._disbursed_loan("10000")
        item = recon.record_unmatched_c2b(self._c2b("4000"))
        action = self._act(Kind.ALLOCATE_TO_LOAN, suspense_item=item, to_loan=loan)
        recon.reject(action, self.admin2, "wrong loan")
        item.refresh_from_db()
        self.assertEqual(item.status, "open")
        self.assertEqual(self._paid(loan), D("0"))

    def test_pending_transfers_reserve_the_balance(self):
        item = recon.record_unmatched_c2b(self._c2b("800"))
        self._act(Kind.ALLOCATE_TO_WALLET, suspense_item=item, to_member=self.other)   # under threshold
        s = ReconciliationSettings.get()
        s.approval_threshold = D("0")
        s.save()
        self._act(Kind.WALLET_REFUND, amount="600", from_member=self.other, refund_method="CASH")
        with self.assertRaises(recon.ReconciliationError):
            self._act(Kind.WALLET_REFUND, amount="300", from_member=self.other, refund_method="CASH")


class BooksTests(_ReconFixture):

    def setUp(self):
        super().setUp()
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)

    def _assert_balanced(self):
        from finance.models.accounting import JournalLine
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"], agg["c"])

    def test_suspense_fills_and_clears(self):
        loan = self._disbursed_loan("10000")
        item = recon.record_unmatched_c2b(self._c2b("3000"))
        self.assertEqual(_balance(acc.SUSPENSE), D("-3000"))         # credit balance: money held
        self.assertEqual(_balance(acc.MPESA, entry__source_type="suspense_in"), D("3000"))
        receivable = _balance(acc.PRINCIPAL)

        self._act(Kind.ALLOCATE_TO_LOAN, suspense_item=item, to_loan=loan)
        self.assertEqual(_balance(acc.SUSPENSE), D("0"))
        self.assertLess(_balance(acc.PRINCIPAL), receivable)
        self._assert_balanced()

    def test_owners_money_moves_to_capital_not_income(self):
        item = recon.record_unmatched_c2b(self._c2b("250000"))
        self._act(Kind.SUSPENSE_TO_CAPITAL, suspense_item=item)
        item.refresh_from_db()
        self.assertEqual(item.status, SuspenseItem.Status.CAPITAL)
        self.assertEqual(_balance(acc.SUSPENSE), D("0"))
        self.assertEqual(_balance(acc.CAPITAL), D("-250000"))       # credit balance: equity
        self.assertEqual(_balance(acc.MPESA), D("250000"))
        self.assertEqual(_balance(acc.INTEREST) + _balance(acc.FEE), D("0"))
        self._assert_balanced()

    def test_only_business_admin_records_capital(self):
        from tenant_accounts.models.tenant_user import TenantUser
        officer = TenantUser.objects.create_member(first_name="Olly", last_name="Officer", phone_number="+254700000093")
        officer.role = "loan_officer"
        item = recon.record_unmatched_c2b(self._c2b("1000"))
        with self.assertRaises(recon.ReconciliationError):
            self._act(Kind.SUSPENSE_TO_CAPITAL, suspense_item=item, by=officer)

    def test_reversal_puts_money_back_in_suspense(self):
        loan = self._disbursed_loan("10000")
        receivable = _balance(acc.PRINCIPAL)
        entry = self._repay(loan, "3000")
        self._act(Kind.REVERSE_REPAYMENT, ledger_entry=entry)
        self.assertEqual(_balance(acc.PRINCIPAL), receivable)
        self.assertEqual(_balance(acc.SUSPENSE), D("-3000"))
        self.assertEqual(_balance(acc.CASH), D("3000") + _balance(acc.CASH, entry__source_type="disbursement"))
        self._assert_balanced()

    def test_balances_in_the_books(self):
        item = recon.record_unmatched_c2b(self._c2b("2000"))
        self._act(Kind.ALLOCATE_TO_WALLET, suspense_item=item, to_member=self.other)
        self.assertEqual(_balance(acc.WALLET), D("-2000"))
        self._act(Kind.WALLET_TO_WALLET, amount="500", from_member=self.other, to_member=self.member)
        self.assertEqual(_balance(acc.WALLET), D("-2000"))
        self._act(Kind.WALLET_REFUND, amount="500", from_member=self.member, refund_method="MPESA")
        self.assertEqual(_balance(acc.WALLET), D("-1500"))
        loan = self._disbursed_loan("10000")
        self._act(Kind.WALLET_TO_LOAN, amount="1000", from_member=self.other, to_loan=loan)
        self.assertEqual(_balance(acc.WALLET), D("-500"))
        self._assert_balanced()


class ReconciliationApiTests(_ReconFixture):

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
        return getattr(Client(), method)(f"/api/v1/finance/reconciliation/{path}", **kwargs)

    def test_screen_end_to_end(self):
        loan = self._disbursed_loan("10000")
        item = recon.record_unmatched_c2b(self._c2b("2500", bill_ref="12345678"))
        summary = self._call("get", "summary/").json()
        self.assertEqual((summary["unmatched_count"], summary["unmatched_total"]), (1, "2500.00"))
        listed = self._call("get", "unmatched/").json()["results"]
        self.assertEqual(listed[0]["id"], item.pk)
        detail = self._call("get", f"unmatched/{item.pk}/").json()
        self.assertEqual(detail["suggestions"][0]["member"]["id"], self.other.pk)

        res = self._call("post", "actions/", {"kind": "allocate_to_loan", "suspense_item": item.pk,
                                              "to_loan": loan.pk, "reason": "Typo in ID"})
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(self._call("get", "repayments/").json()["results"][0]["amount"], "2500.00")
        bad = self._call("post", "actions/", {"kind": "allocate_to_loan", "suspense_item": item.pk,
                                              "to_loan": loan.pk, "reason": "again"})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(len(self._call("get", "actions/").json()["results"]), 1)

    def test_member_role_refused(self):
        res = self._call("get", "summary/", user=self.member.tenant_user)
        self.assertIn(res.status_code, (401, 403))
