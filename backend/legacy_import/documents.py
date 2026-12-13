"""
Bulk-attach files to clients and loans, matched by name — for the documents
a lender downloads from their old system (Loandisk gives them one by one, or
through its paid API) or already keeps in folders.

Folders first — the set we generate (document_folders) for the lender to fill:
    8144210 - Mary Achieng/id-front.jpg                       → the client
    8144210 - Mary Achieng/1000002 - Toyota Probox/logbook.pdf → that loan's collateral item "Toyota Probox"
    8144210 - Mary Achieng/1000002/agreement.pdf               → the loan (its only collateral item, if one)
The client folder decides the client, and a loan folder only counts if that loan is the client's — so a
number that happens to be another client's loan number can't send a file to the wrong person.

Otherwise (loose files) any word in the folder or file name:
    1000001/logbook.jpg              → loan 1000001
    1000002_title deed.pdf           → loan 1000002
    8144210 - ID front.png           → the client with Loandisk id 8144210
    TE119/payslip-oct.pdf            → the client with membership number TE119
    12345678 id.jpg                  → the client with national ID 12345678
A loan match wins over a client match. The category is guessed from the name
(logbook, title, payslip, statement, agreement, id, photo); files for a loan go
on its collateral item when the folder names it or the loan has exactly one.

dry_run=True reports the matches without saving anything.
"""
import io
import os
import re
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction

CATEGORY_WORDS = [
    ("logbook", ("logbook", "log book", "logbk")),
    ("title_deed", ("title", "deed")),
    ("payslip", ("payslip", "pay slip", "salary")),
    ("statement", ("statement", "mpesa", "m-pesa", "bank")),
    ("agreement", ("agreement", "contract", "signed")),
    ("id", ("id front", "id back", "national id", "passport", "_id", " id", "id_", "id.")),
    ("photo", ("photo", "picture", "selfie")),
]
SKIP = re.compile(r"(^|/)(__MACOSX|\.DS_Store|Thumbs\.db)")


def _files(uploads):
    """(path, bytes) for each upload, expanding ZIPs."""
    for name, data in uploads:
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                for info in zf.infolist():
                    if not info.is_dir() and not SKIP.search(info.filename):
                        yield info.filename, zf.read(info)
        elif not SKIP.search(name):
            yield name, data


def _category(path):
    low = path.lower()
    for category, words in CATEGORY_WORDS:
        if any(w in low for w in words):
            return category
    return "other"


def _index():
    from loans.models import LoanApplication
    from members.models import Member
    loans = {l.application_ref.lower(): l for l in LoanApplication.objects.select_related("applicant")
             if l.application_ref}
    members = {}
    for m in Member.objects.all():
        for key in (m.external_ref, m.membership_number, m.id_number):
            if key:
                members.setdefault(key.strip().lower(), m)
    return loans, members


def _tokens(text):
    return [t for t in re.split(r"[\\/_\-\s.,()]+", text.lower()) if t]


def _folder_keys(folder):
    """'1000643-2 - Toyota Probox' → ['1000643-2', '1000643', '2', 'toyota', 'probox']."""
    head = folder.split(" - ")[0].strip().lower()
    return [head] + _tokens(folder)


def match(path, loans, members):
    """(member, loan, collateral label) for a file path; (None, None, None) when nothing matches."""
    parts = [p for p in re.split(r"[\\/]+", path) if p]
    folders = parts[:-1]
    for i, folder in enumerate(folders):
        member = next((members[k] for k in _folder_keys(folder) if k in members), None)
        if member is None:
            continue
        loan, label = None, ""
        for sub in folders[i + 1:]:
            hit = next((loans[k] for k in _folder_keys(sub) if k in loans and loans[k].applicant_id == member.pk),
                       None)
            if hit is not None:
                loan, label = hit, (sub.split(" - ", 1)[1].strip() if " - " in sub else "")
        return member, loan, label
    tokens = _tokens(path)
    for t in tokens:
        if t in loans:
            return loans[t].applicant, loans[t], ""
    for t in tokens:
        if t in members:
            return members[t], None, ""
    return None, None, ""


def _collateral_for(loan, label, category):
    """The loan's collateral item this file belongs to: named by the folder, else the only item."""
    items = list(loan.collateral.all()[:50])
    if label:
        want = re.sub(r"\s+", " ", label).strip().lower()
        named = [c for c in items if re.sub(r"\s+", " ", c.name).strip().lower() == want]
        if len(named) == 1:
            return named[0]
    if len(items) == 1 and (label or category in ("logbook", "title_deed", "photo", "other")):
        return items[0]
    return None


def attach_documents(uploads, *, uploaded_by=None, source="", dry_run=True):
    from loans.api.views.loan_records import save_document
    from loans.models import LoanDocument

    loans, members = _index()
    rows = []
    for path, data in _files(uploads):
        name = os.path.basename(path)
        member, loan, label = match(path, loans, members)
        row = {"file": path, "client": member.full_name if member else None,
               "loan": loan.application_ref if loan else None, "category": _category(path), "status": "ready"}
        if member is None:
            row.update(status="error", message="no loan number, client id, membership number or ID in the name")
            rows.append(row)
            continue
        if LoanDocument.objects.filter(member=member, source_path=path, size=len(data)).exists():
            row.update(status="skipped", message="already attached")
            rows.append(row)
            continue
        collateral = _collateral_for(loan, label, row["category"]) if loan is not None else None
        row["collateral"] = collateral.name if collateral else None
        if not dry_run:
            try:
                with transaction.atomic():
                    save_document(member=member, loan=loan, collateral=collateral,
                                  upload=SimpleUploadedFile(name, data), title=os.path.splitext(name)[0],
                                  category=row["category"], uploaded_by=uploaded_by,
                                  imported_from=source, source_path=path)
                row["status"] = "attached"
            except Exception as exc:
                detail = getattr(exc, "detail", None)
                row.update(status="error", message=str(detail[0] if isinstance(detail, list) else detail or exc))
        rows.append(row)
    summary = {k: sum(r["status"] == k for r in rows) for k in ("ready", "attached", "skipped", "error")}
    return {"dry_run": dry_run, "summary": summary, "rows": rows}
