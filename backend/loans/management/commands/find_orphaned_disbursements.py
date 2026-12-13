from django.core.management.base import BaseCommand
from django_tenants.utils import get_tenant_model, schema_context

from loans.models.loan_application import LoanApplication


class Command(BaseCommand):
    """
    Find loans whose loan_status says "disbursed" (Active/Disbursed/Closed with
    a disbursement_date set) but have no matching GeneralLedger DISBURSEMENT
    entry — the ledger is the source of truth for every dashboard/report total,
    so a loan in this state will show its principal in the Loan Book but count
    as KES 0 in Total Disbursed everywhere else.

    This happens when a loan's status is set directly (e.g. via Django admin,
    a fixture, or a manual DB edit) instead of going through
    LoanDisbursementService.disburse(), which is the only code path that both
    updates loan_status AND writes the ledger entry together.

    Usage:
        python manage.py find_orphaned_disbursements
        python manage.py find_orphaned_disbursements --schema=acme_sacco
        python manage.py find_orphaned_disbursements --list-all   # dump every
            disbursed loan's ledger entry (transaction_date, amount, origin,
            tenant timezone) even when nothing is orphaned — use this to check
            whether a real disbursement's transaction_date actually falls
            inside the date range a report/dashboard is filtering on.
    """

    help = "List loans that look disbursed but have no GeneralLedger DISBURSEMENT entry"

    def add_arguments(self, parser):
        parser.add_argument(
            "--schema",
            type=str,
            default=None,
            help="Limit to a single tenant schema_name (default: check all tenants)",
        )
        parser.add_argument(
            "--list-all",
            action="store_true",
            help="Also print every disbursed loan's matching ledger entry, not just orphans",
        )

    def handle(self, *args, **options):
        from finance.models.general_ledger import GeneralLedger
        from settings.utils import get_tenant_timezone_name

        Tenant = get_tenant_model()
        tenants = Tenant.objects.exclude(schema_name="public")
        if options["schema"]:
            tenants = tenants.filter(schema_name=options["schema"])
        list_all = options["list_all"]

        disbursed_statuses = [
            LoanApplication.LoanStatus.ACTIVE,
            LoanApplication.LoanStatus.DISBURSED,
            LoanApplication.LoanStatus.CLOSED,
        ]

        total_checked = 0
        total_orphaned = 0

        for tenant in tenants:
            with schema_context(tenant.schema_name):
                loans = LoanApplication.objects.filter(
                    loan_status__in=disbursed_statuses,
                    disbursement_date__isnull=False,
                ).select_related("applicant", "loan_product")

                orphaned = []
                matched = []
                for loan in loans:
                    total_checked += 1
                    entry = GeneralLedger.objects.filter(
                        loan_application=loan,
                        transaction_type=GeneralLedger.TransactionType.DISBURSEMENT,
                        entry_type=GeneralLedger.EntryType.DEBIT,
                    ).first()
                    if entry is None:
                        orphaned.append(loan)
                    else:
                        matched.append((loan, entry))

                if not orphaned and not (list_all and matched):
                    continue

                if orphaned or matched:
                    self.stdout.write(f"\n[{tenant.schema_name}] tz={get_tenant_timezone_name()}")

                if orphaned:
                    total_orphaned += len(orphaned)
                    self.stdout.write(self.style.WARNING(f"  {len(orphaned)} orphaned (no ledger entry):"))
                    for loan in orphaned:
                        self.stdout.write(
                            f"    - {loan.application_ref} | {loan.applicant.full_name if loan.applicant else 'unknown'} "
                            f"| status={loan.loan_status} | principal=KES {loan.principal_amount} "
                            f"| disbursement_amount=KES {loan.disbursement_amount} "
                            f"| disbursement_date={loan.disbursement_date}"
                        )

                if list_all and matched:
                    self.stdout.write(f"  {len(matched)} matched (has ledger entry):")
                    for loan, entry in matched:
                        self.stdout.write(
                            f"    - {loan.application_ref} | {loan.applicant.full_name if loan.applicant else 'unknown'} "
                            f"| status={loan.loan_status} | ledger_amount=KES {entry.amount} "
                            f"| ledger_origin={entry.ledger_origin} "
                            f"| transaction_date={entry.transaction_date} "
                            f"| loan.disbursement_date={loan.disbursement_date}"
                        )

        self.stdout.write("")
        if total_orphaned == 0:
            self.stdout.write(self.style.SUCCESS(
                f"Checked {total_checked} disbursed loan(s) across {tenants.count()} tenant(s) — none orphaned."
            ))
        else:
            self.stdout.write(self.style.ERROR(
                f"Checked {total_checked} disbursed loan(s) — {total_orphaned} orphaned "
                f"(no ledger entry). These are why Total Disbursed under-counts."
            ))
