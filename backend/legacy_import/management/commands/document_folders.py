"""
The empty, named folders a migrating lender fills with their documents (KYC,
logbooks, title deeds, item photos), then sends back for the bulk attach
(legacy_import.documents / POST /api/v1/migration/documents/):

    8144210 - Mary Achieng/                         client documents and photos
    8144210 - Mary Achieng/1000002 - Toyota Probox/ documents and photos of that collateral item
    8144210 - Mary Achieng/1000003/                 loan documents (a loan with no collateral)

Run after the import, so the names match what's in LendPoint:
    manage.py document_folders --schema mintmine --out folders.zip [--all]
By default: imported clients with an open or defaulted loan; --all for every imported client.
"""
import re
import zipfile

from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context

README = """How to fill these folders

1. Each client has a folder: "<Loandisk Borrower Id> - <name>".
   Put the client's own documents and photos in it: ID front and back, passport photo, KRA PIN, and so on.
2. Inside it, each loan has a folder: "<loan number> - <collateral item>".
   Put that item's documents and photos in it: logbook, title deed, item photos, valuation.
   A loan without collateral has a folder named with the loan number only: put its signed agreement there.
3. Any file name works. Words like logbook, title, ID, payslip, statement, agreement or photo set the document type.
4. Please don't rename or move the folders. Zip them all together and send them back.
   We send you the list of where every file goes before anything is saved.
"""

BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def clean(text, limit=80):
    text = BAD.sub(" ", str(text or ""))
    text = re.sub(r"\s+", " ", text).strip().rstrip(". ")
    return text[:limit].rstrip(". ") or "unnamed"


def build_folders(include_all=False):
    """[folder path], from the imported clients and their loans and collateral."""
    from loans.models import LoanApplication
    from members.models import Member

    open_statuses = [*LoanApplication.ACTIVE_STATUSES, LoanApplication.LoanStatus.WRITTEN_OFF]
    members = Member.objects.exclude(external_ref="").select_related("tenant_user").order_by("external_ref")
    folders = []
    for m in members:
        loans = list(m.loans.filter(loan_status__in=open_statuses).prefetch_related("collateral")
                     .order_by("application_ref"))
        if not loans and not include_all:
            continue
        top = f"{clean(m.external_ref, 20)} - {clean(m.full_name)}"
        folders.append(top)
        for loan in loans:
            items = list(loan.collateral.all())
            if not items:
                folders.append(f"{top}/{clean(loan.application_ref, 20)}")
            for item in items:
                folders.append(f"{top}/{clean(loan.application_ref, 20)} - {clean(item.name)}")
    return folders


class Command(BaseCommand):
    help = "Write the empty, named folder set a migrating lender fills with their documents (a ZIP)."

    def add_arguments(self, parser):
        parser.add_argument("--schema", required=True)
        parser.add_argument("--out", required=True, help="The ZIP file to write.")
        parser.add_argument("--all", action="store_true", help="Every imported client, not just those with an "
                                                                "open or defaulted loan.")

    def handle(self, *args, **opts):
        with schema_context(opts["schema"]):
            folders = build_folders(include_all=opts["all"])
        seen = set()
        with zipfile.ZipFile(opts["out"], "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("READ ME - how to fill these folders.txt", README)
            for folder in folders:
                name = folder
                n = 2
                while name.lower() in seen:            # Windows folders ignore case
                    name, n = f"{folder} ({n})", n + 1
                seen.add(name.lower())
                zf.writestr(zipfile.ZipInfo(name + "/"), "")
        clients = sum(1 for f in folders if "/" not in f)
        self.stdout.write(f"{opts['out']}: {clients} client folders, {len(folders) - clients} loan / collateral "
                          "folders.")
