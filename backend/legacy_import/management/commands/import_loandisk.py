"""
Migrate a lender off Loandisk into one tenant.

    python manage.py import_loandisk --schema mintmine --dir /path/to/exports
    python manage.py import_loandisk --schema mintmine --dir ... --default-product "Logbook Loan" \
        --product "School Fees Loan=School Fees" --report /tmp/reconciliation.xlsx
    python manage.py import_loandisk ... --commit        # without it: dry run, nothing saved

--dir holds the Loandisk files as downloaded (Excel/CSV exports, the
schedule ZIPs; subfolders and ZIPs are searched). Safe to re-run: what a
previous run imported is skipped.
"""
from django.core.management.base import BaseCommand, CommandError
from django_tenants.utils import schema_context

from legacy_import.loandisk.migrate import LoandiskMigration
from legacy_import.loandisk import reader as R
from legacy_import.loandisk.reader import LoandiskFileError, read_dir
from legacy_import.loandisk.reconcile import workbook


class Command(BaseCommand):
    help = "Migrate borrowers, loans, schedules, repayments and history from a Loandisk export."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)
        parser.add_argument("--dir", required=True, help="Folder with the Loandisk export files.")
        parser.add_argument("--commit", action="store_true", help="Save. Without it the run is a dry run.")
        parser.add_argument("--default-product", help="Loan product (name or id) for loans whose product the "
                                                      "export doesn't name.")
        parser.add_argument("--product", action="append", default=[],
                            help='Map a Loandisk product to ours: "Loandisk name=LendPoint name or id". Repeatable.')
        parser.add_argument("--sub-status", action="append", default=[],
                            help='Map a Loandisk status to a LendPoint sub-status: "Interest Stopped=Defaulted" '
                                 '(name or id; empty = none). Unmapped statuses use the sub-status of the same name.')
        parser.add_argument("--opening-balances", action="store_true",
                            help="Bring across only loans still owing, as opening balances (no repayment history, "
                                 "frozen). Closed loans stay in Loandisk.")
        parser.add_argument("--leave-out", action="append", default=[],
                            help="A client to leave out with their loans (Borrower Id or full name); repeat it. "
                                 "They stay in Loandisk until a later run.")
        parser.add_argument("--exclude-defaulted", action="store_true",
                            help="With --opening-balances: leave Loandisk's defaulted loans out (clients are still "
                                 "marked defaulted).")
        parser.add_argument("--defaulted-matured-before", help="dd/mm/yyyy: Past Maturity loans that matured before "
                                                               "this come across as Defaulted.")
        parser.add_argument("--plan", help="The filled-in 'loans to migrate' workbook: per-loan status and product, "
                                           "and each client's account manager.")
        parser.add_argument("--sign-off", help="The lender's signed-off opening balances workbook. Only loans "
                                               "initialled in 'Signed off by' come across, at their AGREED BALANCE "
                                               "where one is given. Needs --opening-balances.")
        parser.add_argument("--no-staff-match", action="store_true",
                            help="Don't link Loandisk's 'Loan Officer' names to LendPoint staff (former staff).")
        parser.add_argument("--report", help="Write the reconciliation workbook (.xlsx) here.")
        parser.add_argument("--by", default="import_loandisk", help="Name recorded as performed by.")

    def handle(self, *args, **opts):
        try:
            export = read_dir(opts["dir"])
        except LoandiskFileError as exc:
            raise CommandError(str(exc))

        with schema_context(opts["schema"]):
            from loans.models import LoanProduct

            def product(value):
                if not str(value).isdigit() and LoanProduct.objects.filter(name__iexact=value.strip()).count() > 1:
                    ids = list(LoanProduct.objects.filter(name__iexact=value.strip()).values_list("pk", flat=True))
                    raise CommandError(f"{len(ids)} loan products are called '{value}' (ids {ids}) — "
                                       "use the id instead.")
                p = (LoanProduct.objects.filter(pk=int(value)).first() if str(value).isdigit()
                     else LoanProduct.objects.filter(name__iexact=value.strip()).first())
                if p is None:
                    raise CommandError(f"No loan product '{value}' in {opts['schema']}.")
                return p

            default = product(opts["default_product"]) if opts.get("default_product") else None
            mapping = {}
            for item in opts["product"]:
                if "=" not in item:
                    raise CommandError(f'--product takes "Loandisk name=LendPoint product", got {item!r}.')
                left, right = item.split("=", 1)
                mapping[left.strip()] = product(right)

            sub_map = {}
            for item in opts["sub_status"]:
                if "=" not in item:
                    raise CommandError(f'--sub-status takes "Loandisk status=LendPoint sub-status", got {item!r}.')
                left, right = item.split("=", 1)
                sub_map[left.strip()] = right.strip()

            from legacy_import.loandisk.loan_plan import read_client_plan, read_loan_plan, read_sign_off
            if opts.get("sign_off") and not opts["opening_balances"]:
                raise CommandError("--sign-off works with --opening-balances.")
            sign_off = read_sign_off(opts["sign_off"]) if opts.get("sign_off") else None
            if opts.get("sign_off") and not sign_off:
                raise CommandError("No 'Loan #' / 'Agreed balance' columns found in the sign-off workbook.")
            cutoff = R.dmy(opts["defaulted_matured_before"]) if opts.get("defaulted_matured_before") else None
            if opts.get("defaulted_matured_before") and cutoff is None:
                raise CommandError("--defaulted-matured-before takes a date as dd/mm/yyyy.")
            loan_plan = read_loan_plan(opts["plan"]) if opts.get("plan") else None
            client_plan = read_client_plan(opts["plan"]) if opts.get("plan") else None

            result = LoandiskMigration(export, performed_by=opts["by"], dry_run=not opts["commit"],
                                       default_product=default, product_map=mapping, sub_status_map=sub_map,
                                       opening_balances=opts["opening_balances"],
                                       include_defaulted=not opts["exclude_defaulted"],
                                       defaulted_matured_before=cutoff, loan_plan=loan_plan,
                                       client_plan=client_plan, match_staff=not opts["no_staff_match"],
                                       leave_out=opts["leave_out"], sign_off=sign_off).run()

        for f in export.files:
            self.stdout.write(f"  {f['kind']:<18} {f['rows']:>5}  {f['name']}")
        self.stdout.write("")
        for i in result["issues"]:
            self.stdout.write(f"  {i['level'].upper():<8} {i['entity']:<10} {i['ref']:<12} {i['message']}")
        rec = result["reconciliation"]
        self.stdout.write("")
        self.stdout.write(f"Summary: {result['summary']}")
        self.stdout.write(f"Reconciliation: {rec.get('checks', 0)} checks, {rec.get('passed', 0)} passed, "
                          f"{len(rec.get('mismatches', []))} mismatches, "
                          f"{len(rec.get('known_differences', []))} known differences")
        for m in rec.get("mismatches", []):
            self.stdout.write(self.style.ERROR(
                f"  MISMATCH {m['subject']}: {m['check']} — Loandisk {m['loandisk']} / LendPoint {m['lendpoint']}"))
        for m in rec.get("known_differences", []):
            self.stdout.write(f"  KNOWN    {m['subject']}: {m['check']} — Loandisk {m['loandisk']} / "
                              f"LendPoint {m['lendpoint']}")
        if opts.get("report"):
            with open(opts["report"], "wb") as fh:
                fh.write(workbook(result))
            self.stdout.write(f"Report: {opts['report']}")
        self.stdout.write(self.style.WARNING("DRY RUN — nothing saved. Add --commit to import.")
                          if result["dry_run"] else self.style.SUCCESS(f"Imported (batch {result['batch']})."))
