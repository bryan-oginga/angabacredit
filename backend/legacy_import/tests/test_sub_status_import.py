"""
Loandisk statuses → LendPoint status + the lender's sub-status (loans.LoanSubStatus).

Every Defaulted sub-status writes the loan off in Loandisk's books, so they
all import written off, with the sub-status of the same name (or mapped).
Restructured loans are replayed and then closed at zero: their balance lives
in the loan they were rolled into.
"""
import copy

from legacy_import.tests.test_loandisk_migration import D, _Fixture
from loans.models import LoanApplication, LoanSubStatus

G = LoanSubStatus.Group


class SubStatusImportTests(_Fixture):

    def _with_status(self, number, status):
        export = copy.deepcopy(self.export)
        for _, rec in export.table("loans").rows:
            if rec.get("Loan#") == number:
                rec["Status"] = status
        return export

    def _loan(self, result, number):
        return LoanApplication.objects.get(application_ref=number)

    def test_write_off_gets_the_same_named_sub_status(self):
        write_off = LoanSubStatus.objects.create(name="Write-Off", group=G.WRITTEN_OFF)
        self.migrate()
        loan = LoanApplication.objects.get(application_ref="1000004")
        self.assertEqual(loan.loan_status, "Written_Off")
        self.assertEqual(loan.effective_sub_status, write_off)

    def test_defaulted_family_imports_written_off_with_mapping(self):
        defaulted = LoanSubStatus.objects.create(name="Defaulted", group=G.WRITTEN_OFF)
        legal = LoanSubStatus.objects.create(name="Legal", group=G.WRITTEN_OFF)
        export = self._with_status("1000006", "Interest Stopped")
        export = self._with_status_in(export, "1000007", "Legal")
        result = self.migrate(export=export)
        a, b = (LoanApplication.objects.get(application_ref=n) for n in ("1000006", "1000007"))
        # No "Interest Stopped" sub-status → folds into Defaulted.
        self.assertEqual((a.loan_status, a.effective_sub_status), ("Written_Off", defaulted))
        self.assertEqual((b.loan_status, b.effective_sub_status), ("Written_Off", legal))
        self.assertFalse(any("No sub-status" in i["message"] for i in result["issues"]))

    def test_explicit_map_and_missing_sub_status_reported(self):
        export = self._with_status("1000006", "Collateral Sold")
        result = LoandiskMigrationRun(self, export, {"Collateral Sold": ""})
        loan = LoanApplication.objects.get(application_ref="1000006")
        self.assertEqual(loan.loan_status, "Written_Off")
        self.assertIsNone(loan.sub_status)
        self.assertFalse(any("No sub-status ''" in i["message"] or "Collateral Sold" in i["message"]
                             for i in result["issues"]))

    def test_missing_sub_status_is_an_info_issue(self):
        result = self.migrate(export=self._with_status("1000006", "Fraud"))
        self.assertTrue(any(i["level"] == "info" and "No sub-status 'Fraud'" in i["message"]
                            for i in result["issues"]))
        self.assertEqual(LoanApplication.objects.get(application_ref="1000006").loan_status, "Written_Off")

    def test_open_statuses_get_no_sub_status(self):
        LoanSubStatus.objects.create(name="Missed Repayment", group=G.ACTIVE)
        self.migrate()
        self.assertIsNone(LoanApplication.objects.get(application_ref="1000002").sub_status)

    def test_restructured_closes_at_zero_and_reconciles(self):
        restructured = LoanSubStatus.objects.create(name="Restructured", group=G.CLOSED)
        result = self.migrate(export=self._with_status("1000006", "Restructured"))
        loan = LoanApplication.objects.get(application_ref="1000006")
        self.assertEqual(loan.loan_status, "Closed")
        self.assertEqual(loan.outstanding_balance, D("0.00"))
        self.assertEqual(loan.effective_sub_status, restructured)
        self.assertIn("restructured_balance_carried", loan.import_discrepancies)
        self.assertGreater(D(loan.import_discrepancies["restructured_balance_carried"]), 0)
        mine = [m for m in result["reconciliation"]["mismatches"] if m["subject"] == "1000006"]
        self.assertEqual(mine, [])
        self.assertEqual(result["summary"].get("restructured_closed"), 1)

    @staticmethod
    def _with_status_in(export, number, status):
        for _, rec in export.table("loans").rows:
            if rec.get("Loan#") == number:
                rec["Status"] = status
        return export


def LoandiskMigrationRun(case, export, sub_status_map):
    from legacy_import.loandisk.migrate import LoandiskMigration
    from legacy_import.tests.test_loandisk_migration import EXPORT_DAY
    return LoandiskMigration(export, performed_by="test", dry_run=False, default_product=case.product,
                             sub_status_map=sub_status_map, today=EXPORT_DAY).run()
