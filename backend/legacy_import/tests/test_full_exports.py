"""
Loandisk's "Export all pages" files, as checked on a live account (11 Nov 2026,
clients/mint-mine/loandisk-export-verification/): the full repayments export names its columns
differently from the quick one, and no loan export carries the internal
Borrower Id, only "Borrower #" (the borrower's Unique Number, not unique on
real books).
"""
import io
import zipfile
from pathlib import Path

from openpyxl import load_workbook

from legacy_import.loandisk.migrate import BorrowerPlan, LoandiskMigration, _method, _payment_reference
from legacy_import.loandisk.reader import LoandiskExport, read_export
from insights.tests import _MigratedTenantTestCase

FULL_REPAYMENTS = (
    "Approved By,Borrower #,Collected By,Collection Date,Description,Loan #,Loan Id,Repayment Id,"
    "Repayment Method,Total Paid Amount,Principal Paid Amount\n"
    ",12345678,Ben Doe,01/10/2026,QAB12CD34E,1000001,9001,77,Mpesa,20000.00,7500.00\n"
)


class FullRepaymentsExportTests(_MigratedTenantTestCase):

    def test_full_export_is_read_as_repayments(self):
        export = read_export([("repayments_branch-7797162-18169899.csv", FULL_REPAYMENTS.encode())])
        rows = export.rows("repayments")
        self.assertEqual(len(rows), 1)
        rec = rows[0][1]
        self.assertEqual((rec["Loan#"], rec["Amount"], rec["Method"]), ("1000001", "20000.00", "Mpesa"))
        self.assertEqual(rec["Description"], "QAB12CD34E")       # the M-Pesa code
        self.assertEqual(rec["Repayment Id"], "77")             # original columns kept too


class BorrowerLinkTests(_MigratedTenantTestCase):

    def _migration(self, *borrowers):
        m = LoandiskMigration(LoandiskExport(), dry_run=True)
        for ref, unique, phone, name in borrowers:
            m.borrowers[ref] = BorrowerPlan(ref=ref, row=1, raw={"Unique Number": unique}, first="", last="",
                                            title="", full_name=name, phone=phone, email="")
        return m

    def test_links_by_borrower_number(self):
        m = self._migration(("1051863", "1000136", "+254748812018", "MIKE MONDO"),
                            ("1051941", "1000178", "+254720590484", "DERRICK MWAKINA"))
        b = m._borrower_for_loan("1000005", "Someone Else", {"Borrower #": "1000178"})
        self.assertEqual(b.ref, "1051941")

    def test_shared_borrower_number_resolved_by_mobile_then_name(self):
        m = self._migration(("1622474", "1000362", "+254700000001", "Dinah Kweyu Nandeka"),
                            ("1698304", "1000362", "+254700000002", "Merceline Anyango Okoth"))
        b = m._borrower_for_loan("1000700", "x", {"Borrower #": "1000362", "Borrower Mobile": "0700000002"})
        self.assertEqual(b.ref, "1698304")
        b = m._borrower_for_loan("1000701", "Dinah Kweyu Nandeka", {"Borrower #": "1000362", "Borrower Mobile": ""})
        self.assertEqual(b.ref, "1622474")


class MintMineExportTests(_MigratedTenantTestCase):
    """What Mint Mine's real files (13 Nov 2026) need: their own method names, M-Pesa codes in a custom
    column, and one Loan # (1000643) used by two different borrowers' loans."""

    def test_methods_by_keyword(self):
        self.assertEqual(_method("MPESA TO DTB ACCOUNT"), "MPESA")
        self.assertEqual(_method("MPESA TO OFFICE LINE"), "MPESA")
        self.assertEqual(_method("BANK DEPOSIT BY OFFICE STAFF"), "BANK")
        self.assertEqual(_method("Cheque"), "BANK")
        self.assertEqual(_method("Cash"), "CASH")
        self.assertEqual(_method("SALE OF COLLATERAL"), "OTHER")

    def test_reference_from_custom_columns(self):
        self.assertEqual(_payment_reference({"MPESA REF(Loan Repayments Custom)": "QAB12CD34E", "Description": "x"}),
                         "QAB12CD34E")
        self.assertEqual(_payment_reference({"Bank Transaction Ref(Loan Repayments Custom)": "FT26100"}), "FT26100")
        self.assertEqual(_payment_reference({"CHECK NUMBER(Loan Repayments Custom)": "000123"}), "000123")
        self.assertEqual(_payment_reference({"Description": "paid"}), "")

    def test_same_loan_number_two_borrowers_kept_apart(self):
        fixture = Path(__file__).parent / "fixtures" / "loandisk" / "adjusted_loan_schedules-17864676.zip"
        inner = {}

        def walk(data):
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                for info in zf.infolist():
                    if info.filename.endswith(".zip"):
                        walk(zf.read(info))
                    elif info.filename.endswith(".xlsx"):
                        inner[info.filename] = zf.read(info)
        walk(fixture.read_bytes())
        name, data = next((n, d) for n, d in inner.items() if n.endswith("1000002.xlsx"))
        wb = load_workbook(io.BytesIO(data))
        ws = wb.active
        for row in ws.iter_rows():
            if row[0].value and str(row[0].value).strip() == "Full Name":
                row[1].value = "Mrs MERCELINE ANYANGO OKOTH"
        buf = io.BytesIO()
        wb.save(buf)
        export = read_export([(name, data), ("other - 1000002.xlsx", buf.getvalue()), (name, data)])
        self.assertIn("1000002", export.schedules)
        self.assertIn("1000002-2", export.schedules)
        self.assertTrue(any("used by 2 different loans" in w for w in export.warnings))
        # A loans-list row pairs with the schedule of the same borrower.
        m = LoandiskMigration(export, dry_run=True)
        okoth = export.schedules["1000002"] if "okoth" in export.schedules["1000002"].terms["Full Name"].lower()             else export.schedules["1000002-2"]
        key = m._loan_key({"Loan #": "1000002", "Full Name": "MERCELINE ANYANGO OKOTH"}, {})
        self.assertIs(export.schedules[key], okoth)
