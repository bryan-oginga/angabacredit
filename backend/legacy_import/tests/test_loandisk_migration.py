"""
Loandisk migration against a real Loandisk export (fixtures/loandisk/: a test
account with made-up data — 5 borrowers, 7 loans covering on-time, arrears,
fully paid, written off, early settled, hand-edited fee and part payment, 9
repayments, 2 guarantors, 2 collateral items, 2 comments, 48 audit rows).

The known answers come from that account (clients/mint-mine/loandisk-trial-evaluation/ in the repo root
holds the write-up and screenshots).
"""
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.db.models import Sum

from finance.models.general_ledger import GeneralLedger
from insights.tests import _MigratedTenantTestCase
from legacy_import.loandisk.migrate import LoandiskMigration
from legacy_import.loandisk.reader import read_dir, rate_and_period
from legacy_import.loandisk.reconcile import workbook
from legacy_import.models import ImportBatch, ImportedAuditEntry, SourceRecord
from loans.models import LoanApplication, LoanCollateral, LoanGuarantor, LoanNote, LoanProduct

FIXTURES = Path(__file__).parent / "fixtures" / "loandisk"
EXPORT_DAY = date(2026, 10, 26)
D = Decimal


class _Fixture(_MigratedTenantTestCase):

    def setUp(self):
        self.export = read_dir(FIXTURES)
        self.product = LoanProduct.objects.create(
            name="Logbook Loan", interest_rate=D("5.00"), loan_duration=180, installment_frequency=30,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=D("1000000"), min_amount=D("1000"),
            minimum_credit_score=0, legal_fee_rate=D("0.00"), processing_fee=D("0.00"),
        )

    def migrate(self, dry_run=False, export=None):
        return LoandiskMigration(export or self.export, performed_by="test", dry_run=dry_run,
                                 default_product=self.product, today=EXPORT_DAY).run()


class ReaderTests(_Fixture):

    def test_recognises_every_file_and_schedule(self):
        kinds = {f["kind"] for f in self.export.files}
        self.assertTrue({"borrowers_full", "loans", "repayments", "guarantors", "collateral_full", "comments",
                         "audit", "all_entries", "schedule_adjusted"} <= kinds)
        self.assertEqual(sorted(self.export.schedules), [f"100000{i}" for i in range(1, 8)])
        self.assertEqual(len(self.export.rows("loans")), 7)                 # footer totals row stripped
        self.assertEqual(self.export.table("loans").footer[0]["Principal"], "650,000.00")
        s = self.export.schedules["1000002"]
        self.assertEqual([r.description for r in s.rows][3], "System Generated Penalty 5% of 29,552.62")
        rep = s.repayments[0]
        self.assertEqual((rep.amount, rep.principal, rep.interest, rep.fees), (D("32552.62"), D("22052.62"),
                                                                              D("7500.00"), D("3000.00")))

    def test_text_fields_keep_their_characters(self):
        b = {rec["Borrower Id"]: rec for _, rec in self.export.rows("borrowers_full")}
        self.assertEqual(b["8144212"]["Zipcode"], "01000")
        self.assertEqual(b["8144210"]["KRA PIN(Borrowers Custom)"], "A001234561T")

    def test_rate_and_period(self):
        self.assertEqual(rate_and_period("5%/Month"), (D("5"), "month"))
        self.assertEqual(rate_and_period("1%/Week"), (D("1"), "week"))


class DryRunTests(_Fixture):

    def test_dry_run_saves_nothing_but_reports_everything(self):
        result = self.migrate(dry_run=True)
        self.assertEqual(result["summary"]["borrowers"], 5)
        self.assertEqual(result["summary"]["loans"], 7)
        self.assertEqual(result["summary"]["repayments"], 9)
        self.assertEqual(result["summary"]["errors"], 0, result["issues"])
        self.assertEqual(result["reconciliation"]["mismatches"], [])
        self.assertFalse(LoanApplication.objects.exists())
        self.assertFalse(SourceRecord.objects.exists())
        self.assertFalse(GeneralLedger.objects.exists())
        batch = ImportBatch.objects.get(pk=result["batch"])
        self.assertTrue(batch.dry_run)
        self.assertEqual(batch.status, ImportBatch.Status.DONE)
        self.assertTrue(workbook(result).startswith(b"PK"))                  # a real .xlsx


class LiveImportTests(_Fixture):

    def setUp(self):
        super().setUp()
        self.result = self.migrate()
        self.loans = {l.application_ref: l for l in LoanApplication.objects.all()}

    def test_everything_reconciles(self):
        rec = self.result["reconciliation"]
        self.assertEqual(self.result["summary"]["errors"], 0, self.result["issues"])
        self.assertEqual(rec["mismatches"], [])
        self.assertGreater(rec["checks"], 100)
        # Loandisk's own header vs schedule conflict on #1000006 is the only known difference.
        self.assertTrue(rec["known_differences"])
        self.assertTrue(all(k["subject"] in ("1000006", "portfolio") for k in rec["known_differences"]))

    def test_borrowers_keep_every_field(self):
        from members.models import Member
        m = Member.objects.get(external_ref="8144212")
        self.assertEqual((m.first_name, m.last_name), ("Grace", "Wanjiru"))
        self.assertEqual(m.phone_number, "+254722345602")
        self.assertEqual((m.title, m.gender, m.date_of_birth), ("Mrs", "female", date(1990, 7, 22)))
        self.assertEqual((m.postal_code, m.county, m.business_name), ("01000", "Kiambu County",
                                                                     "Wanjiru Tailoring (TEST)"))
        # Loandisk's Unique Number is its own internal number, not the National ID (Mint Mine, 13 Nov 2026).
        self.assertEqual((m.kra_pin_number, m.id_number or "", m.alt_phone), ("A001234562T", "", "+254672345602"))
        self.assertEqual(m.extra_fields["Loandisk Unique Number"], "TEST31457829")
        self.assertEqual(m.extra_fields["Loandisk credit score"], "710")
        self.assertEqual(m.employment.employment_type, "self_employed")
        self.assertTrue(LoanNote.objects.filter(member=m, author_name__startswith="Loandisk").exists())

    def test_statuses(self):
        status = {n: l.loan_status for n, l in self.loans.items()}
        self.assertEqual(status, {"1000001": "Active", "1000002": "Active", "1000003": "Closed",
                                  "1000004": "Written_Off", "1000005": "Closed", "1000006": "Active",
                                  "1000007": "Active"})
        self.assertEqual(self.loans["1000004"].written_off_amount, D("33936.00"))
        self.assertEqual(self.loans["1000004"].source_status, "Write-Off")

    def test_closed_loans_keep_their_payment_history(self):
        for number, n, total in (("1000003", 3, D("68100.00")), ("1000005", 2, D("96210.00"))):
            credits = GeneralLedger.objects.filter(loan_application=self.loans[number],
                                                   entry_type=GeneralLedger.EntryType.CREDIT)
            self.assertEqual(credits.count(), n)
            self.assertEqual(credits.aggregate(t=Sum("amount"))["t"], total)
        self.assertEqual(GeneralLedger.objects.filter(entry_type="CREDIT").aggregate(t=Sum("amount"))["t"],
                         D("280469.60"))

    def test_schedule_rows_keep_type_split_and_dates(self):
        rows = list(self.loans["1000002"].repayment_schedule.order_by("installment_number"))
        self.assertEqual([r.row_type for r in rows[:4]], ["fee", "installment", "installment", "penalty"])
        fee, penalty = rows[0], rows[3]
        self.assertEqual((fee.due_date, fee.fee_due, fee.amount_due), (date(2026, 7, 24), D("3000.00"),
                                                                      D("3000.00")))
        self.assertEqual((penalty.due_date, penalty.penalty_amount, penalty.amount_due),
                         (date(2026, 9, 28), D("1477.63"), D("0.00")))
        self.assertEqual(self.loans["1000002"].outstanding_balance, D("149240.73"))
        settle = self.loans["1000005"].repayment_schedule.order_by("installment_number").last()
        self.assertEqual((settle.row_type, settle.interest_due, settle.fee_due),
                         ("settlement", D("1920.00"), D("240.00")))

    def test_edited_schedule_wins_over_loandisk_header(self):
        loan = self.loans["1000006"]
        self.assertEqual(loan.processing_fee, D("1000.00"))
        self.assertEqual(loan.outstanding_balance, D("119210.48"))
        self.assertEqual(loan.import_discrepancies["fees"], {"header": "2000.00", "schedule": "1000.00"})

    def test_part_payment_goes_to_interest_first(self):
        first = self.loans["1000007"].repayment_schedule.order_by("installment_number").first()
        self.assertEqual(first.amount_paid, D("800.00"))
        self.assertFalse(first.is_paid)

    def test_guarantors_collateral_comments_audit(self):
        g = LoanGuarantor.objects.get(loan_application=self.loans["1000001"])
        self.assertEqual((g.full_name, g.phone_number, g.business_name),
                         ("Mary Njeri", "+254766345606", "Njeri Groceries (TEST)"))
        car = LoanCollateral.objects.get(loan=self.loans["1000001"])
        self.assertEqual((car.type, car.registration_number, car.engine_number, car.mileage, car.valuation),
                         ("vehicle", "KDA 123T", "1NZ-9876543", 145000, D("650000.00")))
        self.assertEqual((car.custody, car.year_of_manufacture), ("with_borrower", 2015))
        land = LoanCollateral.objects.get(loan=self.loans["1000002"])
        self.assertEqual((land.type, land.custody, land.serial_number), ("land", "held", "KSM/MNY/1234"))
        comments = LoanNote.objects.filter(imported_from="loandisk").exclude(author_name__startswith="Loandisk")
        self.assertEqual({(c.loan.application_ref, c.author_name) for c in comments},
                         {("1000001", "Brian Oginga"), ("1000002", "Brian Oginga")})
        self.assertEqual(ImportedAuditEntry.objects.count(), 48)
        self.assertTrue(ImportedAuditEntry.objects.filter(loan=self.loans["1000005"]).exists())

    def test_every_object_keeps_its_source_row(self):
        counts = {e: SourceRecord.objects.filter(entity=e).count() for e in SourceRecord.Entity.values}
        self.assertEqual(counts["borrower"], 5)
        self.assertEqual(counts["loan"], 7)
        self.assertEqual(counts["repayment"], 9)
        self.assertEqual(counts["schedule_row"], 52)
        loan_rec = SourceRecord.objects.get(entity="loan", external_ref="1000004")
        self.assertEqual(loan_rec.target, self.loans["1000004"])
        self.assertEqual(loan_rec.data["loans"]["Status"], "Write-Off")

    def test_rerun_imports_nothing_twice(self):
        again = self.migrate()
        self.assertEqual(again["summary"].get("loans", 0), 0)
        self.assertEqual(again["summary"].get("borrowers", 0), 0)
        self.assertEqual(again["summary"]["errors"], 0, again["issues"])
        self.assertEqual(LoanApplication.objects.count(), 7)
        self.assertEqual(GeneralLedger.objects.filter(entry_type="CREDIT").count(), 9)
        self.assertEqual(LoanGuarantor.objects.count(), 2)
        self.assertEqual(ImportedAuditEntry.objects.count(), 48)

    def test_native_penalties_skip_imported_rows(self):
        from loans.services.penalty_service import PenaltyService
        rows = PenaltyService()._get_overdue_schedules(date(2026, 12, 31))
        self.assertFalse(any(r.row_type != "installment" for r in rows))
        self.assertFalse(any(r.due_date < EXPORT_DAY for r in rows))      # imported before cutover


class AccountingTests(_Fixture):

    def test_income_split_matches_loandisk(self):
        from finance.models.accounting import JournalLine, LedgerSettings
        from finance.services import accounting_service as acc
        acc.seed_chart_of_accounts()
        LedgerSettings.objects.create(pk=1, enabled=True)
        result = self.migrate()
        self.assertEqual(result["summary"]["errors"], 0, result["issues"])

        def credited(code, number):
            agg = JournalLine.objects.filter(account__code=code, loan__application_ref=number,
                                             entry__source_type="repayment").aggregate(c=Sum("credit"), d=Sum("debit"))
            return (agg["c"] or 0) - (agg["d"] or 0)

        # Loandisk 'All Entries': interest / fees collected per loan.
        self.assertEqual(credited(acc.INTEREST, "1000001"), D("18529.83"))
        self.assertEqual(credited(acc.FEE, "1000001"), D("4000.00"))
        self.assertEqual(credited(acc.INTEREST, "1000005"), D("5520.00"))
        self.assertEqual(credited(acc.INTEREST, "1000007"), D("200.00"))
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"], agg["c"])


class ProblemDataTests(_Fixture):

    def test_borrower_whose_phone_exists_blocks_only_their_loans(self):
        from tenant_accounts.models import TenantUser
        TenantUser.objects.create_member(first_name="Someone", last_name="Else", phone_number="+254744345604")
        result = self.migrate()
        errors = {(i["entity"], i["ref"]) for i in result["issues"] if i["level"] == "error"}
        self.assertIn(("borrower", "8144214"), errors)                     # Faith Achieng
        self.assertIn(("loan", "1000004"), errors)
        self.assertIn(("loan", "1000007"), errors)
        self.assertEqual(LoanApplication.objects.count(), 5)
        # Her loans are reported, not silently dropped.
        subjects = {m["subject"] for m in result["reconciliation"]["mismatches"]}
        self.assertTrue({"1000004", "1000007", "8144214"} <= subjects)

    def test_missing_schedule_is_an_error_for_that_loan(self):
        self.export.schedules.pop("1000003")
        result = self.migrate(dry_run=True)
        errors = [i for i in result["issues"] if i["level"] == "error"]
        self.assertEqual([(e["ref"]) for e in errors], ["1000003"])
        self.assertIn("schedule", errors[0]["message"])


class ApiTests(_Fixture):
    """Upload → preview → import → report, notes/collateral endpoints, original record."""

    def setUp(self):
        super().setUp()
        from django.db import connection
        from tenant_accounts.models.tenant_user import TenantUser
        self.schema = connection.schema_name
        self.admin = TenantUser.objects.create_business_admin(
            first_name="Mig", last_name="Admin", phone_number="+254700000070",
            email="mig.admin@example.com", password="TestPass123!",
        )

    def _headers(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.admin.user)
        refresh["schema"] = self.schema
        return {"HTTP_X_TENANT": self.schema, "HTTP_HOST": "localhost",
                "HTTP_AUTHORIZATION": f"Bearer {refresh.access_token}"}

    def _upload(self, dry_run):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import Client
        from unittest.mock import patch
        files = [SimpleUploadedFile(p.name, p.read_bytes()) for p in sorted(FIXTURES.iterdir())]
        # The fixtures are dated 26/10/2026 — pin "today" so their dates aren't in the future.
        with patch("settings.utils.tenant_localdate", return_value=EXPORT_DAY):
            return Client().post("/api/v1/migration/loandisk/", {
                "files": files, "dry_run": "true" if dry_run else "false",
                "default_product": str(self.product.pk),
            }, **self._headers())

    def test_preview_import_report_and_records(self):
        from django.test import Client
        preview = self._upload(dry_run=True)
        self.assertEqual(preview.status_code, 200, preview.content[:500])
        self.assertTrue(preview.json()["dry_run"])
        self.assertFalse(LoanApplication.objects.exists())

        done = self._upload(dry_run=False)
        body = done.json()
        self.assertEqual(body["summary"]["loans"], 7)
        self.assertEqual(body["reconciliation"]["mismatches"], [])

        report = Client().get(f"/api/v1/migration/batches/{body['batch']}/report/", **self._headers())
        self.assertEqual(report.status_code, 200)
        self.assertTrue(report.content.startswith(b"PK"))
        self.assertTrue(ImportBatch.objects.get(pk=body["batch"]).issues)

        loan = LoanApplication.objects.get(application_ref="1000002")
        rec = Client().get(f"/api/v1/migration/records/loan/{loan.pk}/", **self._headers()).json()
        self.assertEqual({r["entity"] for r in rec["records"]}, {"loan", "schedule_row", "repayment"})
        self.assertTrue(rec["activity"])

        detail = Client().get(f"/api/v1/loans/loan-applications/{loan.pk}/", **self._headers()).json()
        self.assertEqual(detail["source_status"], "Missed Repayment")
        # Dated when the money moved in Loandisk, not on the import day.
        dates = {(p["transaction_type"], p["transaction_date"][:10]) for p in detail["payments"]}
        self.assertIn(("DISBURSEMENT", "2026-07-24"), dates)
        self.assertIn(("MANUAL_REPAYMENT", "2026-08-24"), dates)

    def test_notes_and_collateral_endpoints(self):
        import json
        from django.test import Client
        self.migrate()
        loan = LoanApplication.objects.get(application_ref="1000001")
        base = f"/api/v1/loans/loan-applications/{loan.pk}"
        c = Client()
        notes = c.get(f"{base}/notes/", **self._headers()).json()
        self.assertEqual(len(notes), 1)
        r = c.post(f"{base}/notes/", json.dumps({"text": "Called, will pay Friday", "contact_method": "call",
                                                 "promise_amount": "5000", "promise_date": "2026-10-30"}),
                   content_type="application/json", **self._headers())
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["author"], "Mig Admin")
        member_notes = c.get(f"/api/v1/members/{loan.applicant_id}/notes/", **self._headers()).json()
        self.assertEqual(len(member_notes), 3)          # borrower description + Loandisk comment + new note

        items = c.get(f"{base}/collateral/", **self._headers()).json()
        self.assertEqual(items[0]["registration_number"], "KDA 123T")
        r = c.patch(f"{base}/collateral/{items[0]['id']}/", json.dumps({"custody": "held"}),
                    content_type="application/json", **self._headers())
        self.assertEqual(r.json()["custody"], "held")
        r = c.post(f"{base}/collateral/", json.dumps({"type": "electronics", "name": "Samsung TV",
                                                      "make_model": "Samsung QA55", "serial_number": "SN123",
                                                      "valuation": "45000"}),
                   content_type="application/json", **self._headers())
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(LoanCollateral.objects.filter(loan=loan).count(), 2)
