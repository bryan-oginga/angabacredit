"""
  POST /api/v1/migration/loandisk/                 multipart: files (repeat), dry_run (default true),
                                                   default_product (id), products (JSON {"Loandisk name": id}),
                                                   sub_statuses (JSON {"Loandisk status": sub-status id or name, "" = none})
  GET  /api/v1/migration/batches/                  past runs
  GET  /api/v1/migration/batches/<id>/report/      reconciliation workbook (.xlsx)
  GET  /api/v1/migration/records/<loan|member>/<id>/
                                                   the original source rows behind a loan or client,
                                                   plus the old system's activity log for it

Running a migration is admin-only (loans.import). Seeing a record's original
rows needs the same view rights as the record itself.
"""
import json
import logging

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from legacy_import.loandisk.migrate import LoandiskMigration
from legacy_import.loandisk.reader import LoandiskFileError, read_export
from legacy_import.loandisk.reconcile import workbook
from legacy_import.models import ImportBatch, ImportedAuditEntry, SourceRecord
from tenant_accounts.permissions.base import can

logger = logging.getLogger("legacy_import")

MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class LoandiskMigrationView(APIView):
    permission_classes = [IsAuthenticated, can("loans", "import")]
    parser_classes = [MultiPartParser]

    def post(self, request):
        from loans.models import LoanProduct

        uploads = request.FILES.getlist("files")
        if not uploads:
            return Response({"success": False, "message": "Choose the Loandisk export files to upload."},
                            status=status.HTTP_400_BAD_REQUEST)
        if sum(f.size for f in uploads) > MAX_UPLOAD_BYTES:
            return Response({"success": False, "message": "Files are too large (max 50 MB in total)."},
                            status=status.HTTP_400_BAD_REQUEST)
        dry_run = str(request.data.get("dry_run", "true")).lower() not in ("false", "0", "no")

        default = request.data.get("default_product")
        default_product = LoanProduct.objects.filter(pk=default).first() if str(default or "").isdigit() else None
        try:
            mapping_ids = json.loads(request.data.get("products") or "{}")
        except json.JSONDecodeError:
            return Response({"success": False, "message": "products must be JSON."}, status=status.HTTP_400_BAD_REQUEST)
        products = {p.pk: p for p in LoanProduct.objects.filter(pk__in=[v for v in mapping_ids.values() if v])}
        mapping = {name: products[int(pid)] for name, pid in mapping_ids.items() if pid and int(pid) in products}
        try:
            sub_status_map = json.loads(request.data.get("sub_statuses") or "{}")
        except json.JSONDecodeError:
            return Response({"success": False, "message": "sub_statuses must be JSON."},
                            status=status.HTTP_400_BAD_REQUEST)

        try:
            export = read_export((f.name, f.read()) for f in uploads)
        except LoandiskFileError as exc:
            return Response({"success": False, "message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        from tenantaudit.activity import log_event, suppressed
        performed_by = getattr(request.user, "email", "") or str(request.user)
        with suppressed():
            result = LoandiskMigration(export, performed_by=performed_by, dry_run=dry_run,
                                       default_product=default_product, product_map=mapping,
                                       sub_status_map=sub_status_map).run()
        if not dry_run and result["summary"].get("loans"):
            log_event("loan", "import", f"Migrated {result['summary'].get('loans', 0)} loans and "
                                        f"{result['summary'].get('borrowers', 0)} clients from Loandisk "
                                        f"(batch {result['batch']})")
        logger.info("[Loandisk] %s by %s: %s", "preview" if dry_run else "import", performed_by, result["summary"])
        return Response({"success": True, "files": export.files, "products_in_export": _product_names(export),
                         **result})


def _product_names(export):
    names = {rec.get("Loan Product", "") for _, rec in export.rows("loans_full")}
    return sorted(n for n in names if n)


class ImportBatchListView(APIView):
    permission_classes = [IsAuthenticated, can("loans", "import")]

    def get(self, request):
        batches = ImportBatch.objects.all()[:50]
        return Response([{
            "id": b.pk, "source": b.source, "dry_run": b.dry_run, "status": b.status,
            "performed_by": b.performed_by, "summary": b.summary, "started_at": b.started_at,
            "finished_at": b.finished_at, "mismatches": len(b.reconciliation.get("mismatches", [])),
            "checks": b.reconciliation.get("checks", 0),
        } for b in batches])


class ImportBatchReportView(APIView):
    permission_classes = [IsAuthenticated, can("loans", "import")]

    def get(self, request, pk):
        b = get_object_or_404(ImportBatch, pk=pk)
        data = workbook({"batch": b.pk, "dry_run": b.dry_run, "summary": b.summary, "issues": b.issues,
                         "reconciliation": b.reconciliation})
        response = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="loandisk-reconciliation-{b.pk}.xlsx"'
        return response


class SourceRecordView(APIView):
    """The verbatim rows a loan or client was imported from."""
    permission_classes = [IsAuthenticated]

    def get(self, request, kind, pk):
        from django.contrib.contenttypes.models import ContentType
        from rest_framework.exceptions import PermissionDenied
        from finance.models.general_ledger import GeneralLedger
        from loans.api.permissions.loan_permissions import CanViewLoan
        from loans.models import LoanApplication, LoanRepaymentSchedule
        from members.models import Member
        from tenant_accounts.permissions.base import can as can_

        me = getattr(request.user, "tenant_profile", None)
        if me is None or me.role == "member":
            raise PermissionDenied()

        def records_for(model, ids):
            ct = ContentType.objects.get_for_model(model)
            return list(SourceRecord.objects.filter(content_type=ct, object_id__in=[str(i) for i in ids]))

        if kind == "loan":
            if not can_("loans", "view")().has_permission(request, self):
                raise PermissionDenied()
            loan = get_object_or_404(LoanApplication, pk=pk)
            if not CanViewLoan().has_object_permission(request, self, loan):
                raise PermissionDenied()
            records = records_for(LoanApplication, [loan.pk])
            records += records_for(LoanRepaymentSchedule, loan.repayment_schedule.values_list("pk", flat=True))
            records += records_for(GeneralLedger, GeneralLedger.objects.filter(loan_application=loan)
                                   .values_list("pk", flat=True))
            audit = ImportedAuditEntry.objects.filter(loan=loan)
        elif kind == "member":
            if not can_("members", "view")().has_permission(request, self):
                raise PermissionDenied()
            member = get_object_or_404(Member, pk=pk)
            records = records_for(Member, [member.pk])
            audit = ImportedAuditEntry.objects.filter(member=member)
        else:
            return Response(status=status.HTTP_404_NOT_FOUND)

        return Response({
            "records": [{"entity": r.entity, "source": r.source, "external_ref": r.external_ref,
                         "source_file": r.source_file, "source_row": r.source_row, "data": r.data,
                         "imported_at": r.created_at} for r in records],
            "activity": [{"occurred_at": a.occurred_at, "staff": a.staff_name, "category": a.category,
                          "message": a.message, "action": a.action} for a in audit[:500]],
        })


class DocumentBulkAttachView(APIView):
    """POST /api/v1/migration/documents/  multipart: files (repeat; ZIPs ok), dry_run (default true)."""
    permission_classes = [IsAuthenticated, can("loans", "import")]
    parser_classes = [MultiPartParser]

    def post(self, request):
        from legacy_import.documents import attach_documents
        uploads = request.FILES.getlist("files")
        if not uploads:
            return Response({"success": False, "message": "Choose the files to attach."},
                            status=status.HTTP_400_BAD_REQUEST)
        if sum(f.size for f in uploads) > 200 * 1024 * 1024:
            return Response({"success": False, "message": "Too much at once (max 200 MB) — upload in parts."},
                            status=status.HTTP_400_BAD_REQUEST)
        dry_run = str(request.data.get("dry_run", "true")).lower() not in ("false", "0", "no")
        result = attach_documents(((f.name, f.read()) for f in uploads), uploaded_by=request.user.tenant_profile,
                                  source=request.data.get("source", "loandisk"), dry_run=dry_run)
        return Response({"success": True, **result})


class DataExportView(APIView):
    """
    GET /api/v1/migration/export/?files=1   ZIP of every record (CSV per kind), optionally with uploaded files.
    Business admins only — it is the whole organisation's data.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        import tempfile
        from django.db import connection
        from django.http import FileResponse
        from django.utils import timezone
        from rest_framework.exceptions import PermissionDenied
        from legacy_import.export import build_export

        me = getattr(request.user, "tenant_profile", None)
        if me is None or me.role != "business_admin":
            raise PermissionDenied("Only the organisation's admin can export all data.")
        include_files = str(request.query_params.get("files", "")).lower() in ("1", "true", "yes")
        tmp = tempfile.TemporaryFile()
        summary = build_export(tmp, include_files=include_files)
        tmp.seek(0)
        from tenantaudit.activity import log_event
        log_event("settings", "export", f"Exported all data ({sum(v for v in summary['tables'].values() if isinstance(v, int))} "
                                        f"records{', ' + str(summary['files']) + ' files' if include_files else ''})")
        name = f"lendpoint-export-{connection.schema_name}-{timezone.localdate():%Y%m%d}.zip"
        return FileResponse(tmp, as_attachment=True, filename=name, content_type="application/zip")


urlpatterns = [
    path("export/", DataExportView.as_view(), name="migration-export"),
    path("loandisk/", LoandiskMigrationView.as_view(), name="migration-loandisk"),
    path("documents/", DocumentBulkAttachView.as_view(), name="migration-documents"),
    path("batches/", ImportBatchListView.as_view(), name="migration-batches"),
    path("batches/<int:pk>/report/", ImportBatchReportView.as_view(), name="migration-batch-report"),
    path("records/<str:kind>/<int:pk>/", SourceRecordView.as_view(), name="migration-source-records"),
]
