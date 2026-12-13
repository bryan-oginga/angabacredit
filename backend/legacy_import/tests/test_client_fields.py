"""
Mint Mine's answers (13 Nov 2026): no Unique Number as the National ID; next of
kin onto the next-of-kin record and other custom columns as client fields;
Loandisk's loan officers are former staff (don't link them), account managers
come from the lender's list; collateral custody keeps repossessed apart from
sold; documents go to the client or the named collateral item by folder.
"""
import copy

from legacy_import.documents import attach_documents, match, _index
from legacy_import.loandisk.migrate import _norm, LoandiskMigration, _collateral_type, _custody, _nok_part
from legacy_import.tests.test_loandisk_migration import EXPORT_DAY, _Fixture
from loans.models import CustomField, LoanApplication, LoanCollateral
from members.models import Member


class HelperTests(_Fixture):

    def test_custody_and_types(self):
        self.assertEqual(_custody("Repossesed"), "repossessed")
        self.assertEqual(_custody("Under Auction"), "repossessed")
        self.assertEqual(_custody("Sold"), "sold")
        self.assertEqual(_custody("Deposited into Branch, Collateral with Borrower"), "with_borrower")
        self.assertEqual(_collateral_type("HP LAPTOP"), "electronics")
        self.assertEqual(_collateral_type("LOGBOOK"), "vehicle")
        self.assertEqual(_collateral_type("TITLE DEED"), "land")
        self.assertEqual(_collateral_type("TENANT"), "other")

    def test_next_of_kin_columns(self):
        self.assertEqual(_nok_part("Next  of Kin (Name)"), "name")
        self.assertEqual(_nok_part("Next of Kin Contact"), "phone")
        self.assertEqual(_nok_part("Relation to Borrower"), "relationship")
        self.assertIsNone(_nok_part("Sales Executive Name"))


class ClientFieldTests(_Fixture):

    def _export_with_extras(self):
        export = copy.deepcopy(self.export)
        for _, rec in export.table("borrowers_full").rows:
            if rec["Borrower Id"] == "8144212":
                rec["Next  of Kin (Name)(Borrowers Custom)"] = "Jane Wanjiru"
                rec["Next of Kin Contact(Borrowers Custom)"] = "0721000111"
                rec["Relation to Borrower(Borrowers Custom)"] = "Sister"
                rec["Sales Executive Name(Borrowers Custom)"] = "Judith"
                rec["Loan Officer"] = "Acc Admin"
        return export

    def _run(self, export, **kw):
        return LoandiskMigration(export, performed_by="test", dry_run=False, default_product=self.product,
                                 today=EXPORT_DAY, **kw).run()

    def test_next_of_kin_and_custom_client_field(self):
        self._run(self._export_with_extras())
        m = Member.objects.get(external_ref="8144212")
        nok = m.next_of_kin.get()
        self.assertEqual((nok.full_name, nok.relationship, nok.phone_number, nok.is_primary),
                         ("Jane Wanjiru", "Sister", "+254721000111", True))
        field = CustomField.objects.get(entity="client", label="Sales Executive Name")
        self.assertEqual(m.extra_fields[field.key], "Judith")
        self.assertFalse(any("Next" in k for k in m.extra_fields))

    def test_former_staff_not_linked_and_account_manager_from_list(self):
        from tenant_accounts.models.tenant_user import TenantUser
        admin = TenantUser.objects.create_business_admin(
            first_name="Acc", last_name="Admin", phone_number="+254700000990", email="acc.admin.cf@example.com",
            password="TestPass123!")
        officer = TenantUser.objects.create_loan_officer(
            first_name="Grace", last_name="Now", phone_number="+254700000991", email="grace.now@example.com",
            password="TestPass123!")
        self._run(self._export_with_extras(), match_staff=False,
                  client_plan={"8144212": {"account_manager": "Grace Now"}})
        m = Member.objects.get(external_ref="8144212")
        self.assertEqual(m.account_manager, officer)                  # from the list, not Loandisk's "Acc Admin"
        self.assertTrue(all(l.assigned_officer in (None, officer) for l in m.loans.all()))
        other = Member.objects.exclude(external_ref="8144212").exclude(external_ref="").first()
        self.assertIsNone(other.account_manager)                     # Loandisk's officer isn't used
        self.assertNotEqual(m.account_manager, admin)


class DocumentFolderTests(_Fixture):

    def setUp(self):
        super().setUp()
        LoandiskMigration(self.export, performed_by="test", dry_run=False, default_product=self.product,
                          today=EXPORT_DAY).run()
        self.loan = LoanApplication.objects.get(application_ref="1000002")
        self.member = self.loan.applicant
        self.car = LoanCollateral.objects.create(loan=self.loan, type="vehicle", name="Toyota Probox")
        self.tv = LoanCollateral.objects.create(loan=self.loan, type="electronics", name="Samsung TV")

    def test_folders_route_to_client_loan_and_named_collateral(self):
        loans, members = _index()
        top = f"{self.member.external_ref} - {self.member.full_name}"
        self.assertEqual(match(f"{top}/id-front.jpg", loans, members), (self.member, None, ""))
        self.assertEqual(match(f"{top}/1000002 - Toyota Probox/logbook.pdf", loans, members),
                         (self.member, self.loan, "Toyota Probox"))
        result = attach_documents([(f"{top}/1000002 - Toyota Probox/logbook.pdf", b"%PDF-1.4 x"),
                                   (f"{top}/1000002 - Samsung TV/photo.jpg", b"\xff\xd8\xff jpg"),
                                   (f"{top}/passport.jpg", b"\xff\xd8\xff jpg")], dry_run=True)
        by_file = {r["file"].rsplit("/", 1)[-1]: r for r in result["rows"]}
        self.assertEqual(by_file["logbook.pdf"]["collateral"], "Toyota Probox")
        self.assertEqual(by_file["photo.jpg"]["collateral"], "Samsung TV")
        self.assertIsNone(by_file["passport.jpg"]["loan"])

    def test_client_folder_wins_over_a_number_that_is_another_clients_loan(self):
        """A folder named for one client never sends a file to another client's loan."""
        loans, members = _index()
        other_loan = LoanApplication.objects.exclude(applicant=self.member).first()
        top = f"{self.member.external_ref} - {self.member.full_name}"
        member, loan, _ = match(f"{top}/{other_loan.application_ref}/agreement.pdf", loans, members)
        self.assertEqual(member, self.member)
        self.assertIsNone(loan)

    def test_generator_names_folders_from_the_import(self):
        from legacy_import.management.commands.document_folders import build_folders
        folders = build_folders()
        top = f"{self.member.external_ref} - {self.member.full_name}"
        self.assertIn(f"{top}/1000002 - Toyota Probox", folders)
        self.assertIn(f"{top}/1000002 - Samsung TV", folders)


class ClientPlanTests(_Fixture):
    """The workbook's Clients sheet: account managers and corrected mobiles (Mint Mine, 14 Nov)."""

    def test_reads_mobiles_and_managers(self):
        import io
        from openpyxl import Workbook
        from legacy_import.loandisk.loan_plan import read_client_plan
        wb = Workbook()
        ws = wb.active
        ws.title = "Clients"
        ws.append(["Borrower Id", "Client", "Mobile", "Account manager"])
        ws.append(["8144212", "Grace", 711222333, "Grace Now"])          # Excel dropped the leading 0
        ws.append(["8144210", "Peter", "", ""])
        buf = io.BytesIO()
        wb.save(buf)
        plan = read_client_plan(buf.getvalue())
        self.assertEqual(plan["8144212"], {"account_manager": "Grace Now", "mobile": "0711222333"})
        self.assertNotIn("8144210", plan)

    def test_workbook_mobile_wins(self):
        LoandiskMigration(self.export, performed_by="test", dry_run=False, default_product=self.product,
                          today=EXPORT_DAY, client_plan={"8144212": {"mobile": "0711222333"}}).run()
        self.assertEqual(Member.objects.get(external_ref="8144212").phone_number, "+254711222333")


class WorkbookAnswersTests(_Fixture):
    """Mint Mine's filled-in workbook (16 Nov): 'Closed (paid)' and 'Exclude (do not migrate)' leave a
    loan in Loandisk; 'MERGE INTO <id>' folds a duplicate client into the one to keep."""

    def _run(self, **kw):
        return LoandiskMigration(self.export, performed_by="test", dry_run=False, default_product=self.product,
                                 today=EXPORT_DAY, opening_balances=True, **kw).run()

    def test_closed_and_excluded_are_left_out(self):
        result = self._run(loan_plan={"1000002": {"status": "Closed (paid)"},
                                      "1000006": {"status": "Exclude (do not migrate)"}})
        numbers = set(LoanApplication.objects.values_list("application_ref", flat=True))
        self.assertNotIn("1000002", numbers)
        self.assertNotIn("1000006", numbers)
        self.assertIn("1000001", numbers)
        self.assertEqual(result["summary"]["errors"], 0, result["issues"])

    def test_merge_moves_loans_to_the_kept_client(self):
        loans_by_borrower = {}
        for number, s in self.export.schedules.items():
            loans_by_borrower.setdefault(s.terms.get("Full Name"), []).append(number)
        refs = [rec["Borrower Id"] for _, rec in self.export.rows("borrowers_full")]
        # Merge the borrower of 1000001 into another borrower.
        owner = LoandiskMigration(self.export, dry_run=True)
        owner._plan_borrowers()
        dup = owner._borrower_for_loan("1000001", self.export.schedules["1000001"].terms.get("Full Name", ""),
                                       None).ref
        keep = next(r for r in refs if r != dup)
        result = self._run(client_plan={dup: {"merge_into": keep}})
        self.assertFalse(Member.objects.filter(external_ref=dup).exists())
        kept = Member.objects.get(external_ref=keep)
        self.assertEqual(LoanApplication.objects.get(application_ref="1000001").applicant, kept)
        self.assertIn(dup, kept.extra_fields.get("Merged Loandisk records", ""))

    def test_left_out_client_and_their_loans_stay_behind(self):
        """16 Nov: four clients with no contacts (and one on a shared number) are left out, with their loans."""
        owner = LoandiskMigration(self.export, dry_run=True)
        owner._plan_borrowers()
        name = self.export.schedules["1000001"].terms.get("Full Name", "")
        ref = owner._borrower_for_loan("1000001", name, None).ref
        mine = [n for n, s in self.export.schedules.items() if _norm(s.terms.get("Full Name", "")) == _norm(name)]
        result = self._run(leave_out=[ref])
        self.assertFalse(Member.objects.filter(external_ref=ref).exists())
        numbers = set(LoanApplication.objects.values_list("application_ref", flat=True))
        self.assertFalse(numbers & set(mine))
        self.assertTrue(numbers)
        self.assertEqual(result["summary"]["errors"], 0, result["issues"])

    def test_reads_merge_column(self):
        import io
        from openpyxl import Workbook
        from legacy_import.loandisk.loan_plan import read_client_plan
        wb = Workbook()
        ws = wb.active
        ws.title = "Clients"
        ws.append(["Borrower Id", "Client", "Mobile", "Account manager", "Merge (Linda)", "Merge note (Linda)"])
        ws.append(["1073286", "PATRICK NGENO", "0727738712", "", "MERGE INTO 1829211", "Duplicate"])
        ws.append(["1829211", "PATRICK NGENO KIPNGETICH", "0727738712", "", "KEEP", ""])
        buf = io.BytesIO()
        wb.save(buf)
        plan = read_client_plan(buf.getvalue())
        self.assertEqual(plan["1073286"]["merge_into"], "1829211")
        self.assertNotIn("merge_into", plan["1829211"])


class BorrowerDataFixTests(_Fixture):
    """Mint Mine (16 Nov): a whole name typed into First Name is split, and a mobile kept in the
    Landline field is used when Mobile is empty."""

    def test_name_split_and_landline_used(self):
        export = copy.deepcopy(self.export)
        for _, rec in export.table("borrowers_full").rows:
            if rec["Borrower Id"] == "8144212":
                rec["First Name"], rec["Last Name"] = "NICHOLAS MWANIKI", ""
                rec["Full Name"] = "Mr. NICHOLAS MWANIKI"
                rec["Mobile"], rec["Landline"] = "", "0705476614"
        result = LoandiskMigration(export, performed_by="test", dry_run=False, default_product=self.product,
                                   today=EXPORT_DAY).run()
        m = Member.objects.get(external_ref="8144212")
        self.assertEqual((m.first_name, m.last_name), ("NICHOLAS", "MWANIKI"))
        self.assertEqual(m.phone_number, "+254705476614")
        messages = " ".join(i["message"] for i in result["issues"])
        self.assertIn("used the Landline number", messages)
        self.assertIn("split", messages)
