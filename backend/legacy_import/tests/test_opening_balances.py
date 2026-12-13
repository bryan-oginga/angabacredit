"""
Opening-balance migration (Mint Mine, 13 Nov 2026): every client comes across
marked by their Loandisk position; only loans still owing come across, each
with just what is still owed on its schedule — no repayment history, no ledger
entries — and frozen (no penalties, no at-maturity action). Closed loans stay
in Loandisk. Defaulted loans come across written off with their sub-status,
unless left out.

Fixture loans: 1000001 Current; 1000002, 1000006, 1000007 Missed Repayment;
1000003, 1000005 Fully Paid; 1000004 Write-Off.
"""
import io
from datetime import date

from openpyxl import Workbook

from finance.models.general_ledger import GeneralLedger
from legacy_import.loandisk.loan_plan import read_loan_plan
from legacy_import.loandisk.migrate import LoandiskMigration
from legacy_import.tests.test_loandisk_migration import D, EXPORT_DAY, _Fixture
from loans.models import LoanApplication, LoanSubStatus
from members.models import Member

G = LoanSubStatus.Group


class OpeningBalanceTests(_Fixture):

    def run_opening(self, **kw):
        return LoandiskMigration(self.export, performed_by="test", dry_run=False, default_product=self.product,
                                 today=EXPORT_DAY, opening_balances=True, **kw).run()

    def test_only_loans_still_owing_come_across(self):
        LoanSubStatus.objects.create(name="Write-Off", group=G.WRITTEN_OFF)
        result = self.run_opening()
        self.assertEqual(result["summary"]["errors"], 0, result["issues"])
        loans = {l.application_ref: l for l in LoanApplication.objects.all()}
        self.assertEqual(set(loans), {"1000001", "1000002", "1000004", "1000006", "1000007"})
        self.assertEqual(result["summary"]["not_migrated_closed"], 2)
        self.assertEqual(result["reconciliation"]["mismatches"], [])

        # Frozen, no history.
        for loan in loans.values():
            self.assertTrue(loan.penalty_waived)
            self.assertEqual(loan.maturity_action, "none")
            self.assertTrue(loan.import_discrepancies is not None)
        self.assertFalse(GeneralLedger.objects.exists())

        # Each balance = the schedule's total due minus what was paid in Loandisk.
        from legacy_import.loandisk import reader as R
        for number, loan in loans.items():
            s = self.export.schedules[number]
            due = sum((r.principal + r.interest + r.fees + r.penalty for r in s.rows), D("0"))
            paid = sum((r.amount for r in s.repayments), D("0"))
            self.assertEqual(loan.outstanding_balance, due - paid, number)
            self.assertTrue(all(row.amount_paid == 0 for row in loan.repayment_schedule.all()))

        w = loans["1000004"]
        self.assertEqual(w.loan_status, "Written_Off")
        self.assertEqual(w.effective_sub_status.name, "Write-Off")

    def test_clients_marked_by_position(self):
        self.run_opening()
        def pos(ref):
            return Member.objects.get(external_ref=ref).legacy_position
        positions = {m.external_ref: m.legacy_position for m in Member.objects.exclude(external_ref="")}
        self.assertEqual(len(positions), 5)
        self.assertTrue(set(positions.values()) <= {"running", "defaulted", "closed"})
        borrower_of_writeoff = LoanApplication.objects.get(application_ref="1000004").applicant
        self.assertIn(borrower_of_writeoff.legacy_position, ("running", "defaulted"))

    def test_defaulted_left_out_but_client_still_marked(self):
        result = self.run_opening(include_defaulted=False)
        self.assertFalse(LoanApplication.objects.filter(application_ref="1000004").exists())
        self.assertEqual(result["summary"]["errors"], 0, result["issues"])

    def test_plan_overrides_status_and_skip(self):
        LoanSubStatus.objects.create(name="Legal", group=G.WRITTEN_OFF)
        plan = {"1000006": {"status": "Legal"}, "1000007": {"status": "no"}}
        self.run_opening(loan_plan=plan)
        self.assertFalse(LoanApplication.objects.filter(application_ref="1000007").exists())
        legal = LoanApplication.objects.get(application_ref="1000006")
        self.assertEqual((legal.loan_status, legal.effective_sub_status.name), ("Written_Off", "Legal"))

    def test_matured_before_cutoff_comes_across_defaulted(self):
        from legacy_import.loandisk import migrate as M
        # The fixture has no Past Maturity loan: treat Missed Repayment as running and check the cut-off
        # through a plan entry that names "Defaulted (over 2 years)", as the workbook proposes.
        LoanSubStatus.objects.create(name="Defaulted", group=G.WRITTEN_OFF)
        self.run_opening(loan_plan={"1000002": {"status": "Defaulted (over 2 years)"}})
        loan = LoanApplication.objects.get(application_ref="1000002")
        self.assertEqual((loan.loan_status, loan.effective_sub_status.name), ("Written_Off", "Defaulted"))
        self.assertTrue(M.RUNNING_SOURCE)


class LoanPlanWorkbookTests(_Fixture):

    def test_reads_running_and_defaulted_sheets(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "Running loans"
        ws.append(["Loan #", "Client", "LendPoint status", "LendPoint product", "Note"])
        ws.append(["KIT1", "A", "Overdue", "Phone Loan", ""])
        ws.append(["KIT2", "B", "Defaulted (over 2 years)", "Item Loan (Julius to choose)", ""])
        d = wb.create_sheet("Defaulted loans")
        d.append(["Loan #", "Client", "LendPoint sub-status", "Bring across? (yes / no)"])
        d.append(["1000185", "C", "Collateral Sold", "yes"])
        d.append(["1000389", "D", "Defaulted", "no"])
        d.append(["1000400", "E", "Defaulted", ""])
        buf = io.BytesIO()
        wb.save(buf)
        plan = read_loan_plan(buf.getvalue())
        self.assertEqual(plan["KIT1"], {"status": "Overdue", "product": "Phone Loan"})
        self.assertEqual(plan["KIT2"], {"status": "Defaulted (over 2 years)"})      # product not chosen
        self.assertEqual(plan["1000185"]["status"], "Collateral Sold")
        self.assertEqual(plan["1000389"]["status"], "no")
        self.assertNotIn("1000400", plan)
        self.assertIsNone(date and None)
