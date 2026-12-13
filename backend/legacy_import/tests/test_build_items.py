"""
Penalty rules, fee placement, documents and the full data export — run on the
migrated Loandisk test book (see test_loandisk_migration.py), so the numbers
can be checked against what Loandisk itself charged.
"""
import io
import shutil
import tempfile
import zipfile
from datetime import date
from decimal import Decimal

from django.test import override_settings

from legacy_import.tests.test_loandisk_migration import _Fixture
from loans.models import LoanApplication, LoanDocument, LoanProduct, PenaltyRule
from loans.services import terms_engine
from loans.services.penalty_rules import apply_penalty_rules, apply_to_loan

D = Decimal


class PenaltyRuleTests(_Fixture):

    def setUp(self):
        super().setUp()
        self.migrate()
        self.loans = {l.application_ref: l for l in LoanApplication.objects.all()}

    def rule(self, **kw):
        defaults = dict(product=self.product, name="Late 5%", kind="late", basis="installment_pi", rate=D("5"),
                        grace_days=3, frequency="once")
        return PenaltyRule.objects.create(**{**defaults, **kw})

    def test_matches_loandisk_late_penalty_and_skips_what_it_already_charged(self):
        # Logbook: 5% of the overdue installment's P+I after 3 grace days. Loandisk charged the
        # 24/09 installment on 28/09 (imported); the 24/10 one becomes due on 28/10.
        r = self.rule()
        rows = apply_to_loan(self.loans["1000002"], [r], date(2026, 10, 28))
        self.assertEqual([(x.due_date, x.penalty_amount) for x in rows], [(date(2026, 10, 28), D("1477.63"))])
        self.assertEqual(rows[0].description, "Late 5%: 5% of 29,552.62")
        loan = LoanApplication.objects.get(pk=self.loans["1000002"].pk)
        self.assertEqual(loan.outstanding_balance, D("149240.73") + D("1477.63"))
        # Same day again → nothing new.
        self.assertEqual(apply_to_loan(loan, [r], date(2026, 10, 28)), [])

    def test_recurring_after_maturity_with_cap(self):
        # Electronics #1000007: maturity 08/12/2026, 21,600 of P+I unpaid.
        r = self.rule(kind="after_maturity", basis="overdue_pi", rate=D("1"), grace_days=0, frequency="weekly",
                      cap_percent=D("1"))
        rows = apply_to_loan(self.loans["1000007"], [r], date(2026, 12, 20))
        # 09/12 and 16/12 at 1% of 21,600 = 216 each, but the cap is 1% of 22,400 = 224.
        self.assertEqual([(x.due_date, x.penalty_amount) for x in rows],
                         [(date(2026, 12, 9), D("216.00")), (date(2026, 12, 16), D("8.00"))])

    def test_amount_cap_per_loan(self):
        # Twins Capital: 1% a day of overdue P+I, never more than a set amount per loan.
        r = self.rule(kind="after_maturity", basis="overdue_pi", rate=D("1"), grace_days=0, frequency="daily",
                      cap_amount=D("300"))
        rows = apply_to_loan(self.loans["1000007"], [r], date(2026, 12, 20))
        # 216 a day on 21,600 unpaid: 216 on 09/12, then only 84 left under the 300 cap.
        self.assertEqual([(x.due_date, x.penalty_amount) for x in rows],
                         [(date(2026, 12, 9), D("216.00")), (date(2026, 12, 10), D("84.00"))])

    def test_newest_rule_wins_and_fixed_amount(self):
        self.rule(rate=D("5"))
        self.rule(name="Fixed 500", basis="fixed", rate=None, amount=D("500"), applies_from=date(2026, 10, 1))
        # 24/10 installments on #1000002 and #1000006 fall due on 28/10 — under the
        # fixed rule, which started on 01/10 and so replaces the 5% one.
        created = apply_penalty_rules(date(2026, 10, 28), notify=False)
        self.assertEqual(created, 2)
        for number in ("1000002", "1000006"):
            row = self.loans[number].repayment_schedule.get(row_type="penalty", penalty_rule__isnull=False)
            self.assertEqual((row.due_date, row.penalty_amount), (date(2026, 10, 28), D("500.00")))

    def test_products_with_rules_leave_the_default_penalty_job(self):
        from loans.services.penalty_service import PenaltyService
        self.rule()
        rows = PenaltyService()._get_overdue_schedules(date(2026, 12, 31))
        self.assertFalse(any(r.loan.loan_product_id == self.product.pk for r in rows))

    def test_waived_and_closed_loans_are_not_charged(self):
        r = self.rule()
        LoanApplication.objects.filter(pk=self.loans["1000002"].pk).update(penalty_waived=True)
        self.assertEqual(apply_to_loan(self.loans["1000002"], [r], date(2026, 10, 28)), [])
        self.assertEqual(apply_to_loan(self.loans["1000003"], [r], date(2026, 12, 31)), [])


class FeePlacementTests(_Fixture):

    def rows(self):
        return [terms_engine.Installment(number=i, due_date=date(2026, 9 + i, 24), principal=D("100"),
                                         interest=D("10"), fee=D("5")) for i in range(1, 4)]

    def test_release_date_row(self):
        out = terms_engine.place_fees(self.rows(), "release_date", date(2026, 9, 24))
        self.assertEqual([(r.number, r.due_date, r.fee, r.amount) for r in out],
                         [(1, date(2026, 9, 24), D("15"), D("15")), (2, date(2026, 10, 24), D("0"), D("110")),
                          (3, date(2026, 11, 24), D("0"), D("110")), (4, date(2026, 12, 24), D("0"), D("110"))])
        self.assertEqual(out[0].row_type, "fee")

    def test_first_last_spread(self):
        self.assertEqual([r.fee for r in terms_engine.place_fees(self.rows(), "first", None)], [D("15"), 0, 0])
        self.assertEqual([r.fee for r in terms_engine.place_fees(self.rows(), "last", None)], [0, 0, D("15")])
        self.assertEqual([r.fee for r in terms_engine.place_fees(self.rows(), "spread", None)], [D("5")] * 3)

    def test_product_setting_reaches_the_schedule(self):
        from loans.services.loan_terms import loan_schedule
        product = LoanProduct.objects.create(
            name="Fee on release", interest_rate=D("5.00"), loan_duration=3, installment_frequency=30,
            loan_type=LoanProduct.LoanType.INSTALLMENT, max_amount=D("1000000"), min_amount=D("1000"),
            minimum_credit_score=0, legal_fee_rate=D("0"), processing_fee=D("0"), repayment_cycle="monthly",
            term_unit="months", interest_method="flat", interest_rate_period="month", installments=3,
            fee_placement="release_date",
        )
        loan = LoanApplication(principal_amount=D("10000"), interest_rate=D("5"), loan_product=product)
        rows = loan_schedule(loan, date(2026, 1, 1), total=D("11700"))     # 10,000 + 1,500 interest + 200 fee
        self.assertEqual(rows[0].due_date, date(2026, 1, 1))
        self.assertEqual(rows[0].amount, D("200"))
        self.assertEqual(sum(r.amount for r in rows), D("11700"))


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class DocumentAndExportTests(_Fixture):

    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.migrate()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)
        super().tearDown()

    def test_bulk_attach_matches_names(self):
        from legacy_import.documents import attach_documents
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("1000001/test_logbook_scan.png", b"\x89PNG fake")
            zf.writestr("8144213 - ID front.jpg", b"jpg")
            zf.writestr("nobody.pdf", b"%PDF")
        uploads = [("loandisk-files.zip", buf.getvalue())]

        preview = attach_documents(uploads, dry_run=True)
        self.assertEqual(preview["summary"], {"ready": 2, "attached": 0, "skipped": 0, "error": 1})
        self.assertFalse(LoanDocument.objects.exists())

        done = attach_documents(uploads, source="loandisk", dry_run=False)
        self.assertEqual(done["summary"]["attached"], 2)
        logbook = LoanDocument.objects.get(original_name="test_logbook_scan.png")
        self.assertEqual((logbook.loan.application_ref, logbook.category), ("1000001", "logbook"))
        self.assertEqual(logbook.collateral.registration_number, "KDA 123T")
        idcard = LoanDocument.objects.get(original_name="8144213 - ID front.jpg")
        self.assertEqual((idcard.member.external_ref, idcard.loan, idcard.category), ("8144213", None, "id"))
        # Uploading the same files again attaches nothing new.
        self.assertEqual(attach_documents(uploads, dry_run=False)["summary"]["skipped"], 2)

    def test_full_export(self):
        import csv
        from legacy_import.documents import attach_documents
        from legacy_import.export import build_export
        attach_documents([("1000001_logbook.png", b"\x89PNG fake")], dry_run=False)
        buf = io.BytesIO()
        summary = build_export(buf, include_files=True)
        self.assertEqual(summary["tables"]["clients.csv"], 5)
        self.assertEqual(summary["tables"]["loans.csv"], 7)
        self.assertEqual(summary["files"], 1)
        with zipfile.ZipFile(buf) as zf:
            names = zf.namelist()
            self.assertIn("README.txt", names)
            self.assertTrue(any(n.startswith("files/documents/") for n in names))
            loans = list(csv.DictReader(io.StringIO(zf.read("loans.csv").decode("utf-8-sig"))))
            self.assertEqual({l["application_ref"] for l in loans}, {f"100000{i}" for i in range(1, 8)})
            self.assertEqual(next(l for l in loans if l["application_ref"] == "1000004")["source_status"], "Write-Off")
            clients = zf.read("clients.csv").decode("utf-8-sig")
            self.assertIn("01000", clients)                                  # postal code kept as text
            staff_header = zf.read("staff.csv").decode("utf-8-sig").splitlines()[0]
            self.assertNotIn("pin_hash", staff_header)
            self.assertNotIn("password", staff_header)
