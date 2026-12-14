"""
Shared list filters for the finance pages (Money In & Out, Disbursements,
Repayments): free-text search, a date range and paging that lets the export
pull the whole filtered set in one request.
"""
from datetime import datetime, time

from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.pagination import PageNumberPagination


class FinancePagination(PageNumberPagination):
    """Project default of 20 per page, plus `?page_size=` so Export can ask
    for every filtered row at once (plain PageNumberPagination ignores it)."""
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100000


def date_bounds(params):
    """(start, end) aware datetimes from ?date_from= / ?date_to= (yyyy-mm-dd,
    both inclusive, in the tenant's local time). Either may be None."""
    tz = timezone.get_current_timezone()
    start = end = None
    d_from = parse_date(params.get("date_from") or "")
    d_to = parse_date(params.get("date_to") or "")
    if d_from:
        start = timezone.make_aware(datetime.combine(d_from, time.min), tz)
    if d_to:
        end = timezone.make_aware(datetime.combine(d_to, time.max), tz)
    return start, end


LEDGER_SEARCH_FIELDS = (
    "member__tenant_user__first_name",
    "member__tenant_user__middle_name",
    "member__tenant_user__last_name",
    "member__tenant_user__phone_number",
    "member__membership_number",
    "member__id_number",
    "loan_application__application_ref",
    "mpesa_receipt",
    "reference",
)


def filter_ledger(qs, params, date_field="transaction_date"):
    """Apply ?search= and ?date_from=/?date_to= to a GeneralLedger queryset.
    Each word of the search must match one of the fields, so "jane doe" finds
    Jane Doe."""
    for word in (params.get("search") or "").split():
        q = Q()
        for field in LEDGER_SEARCH_FIELDS:
            q |= Q(**{f"{field}__icontains": word})
        qs = qs.filter(q)

    start, end = date_bounds(params)
    if start:
        qs = qs.filter(**{f"{date_field}__gte": start})
    if end:
        qs = qs.filter(**{f"{date_field}__lte": end})
    return qs


def xlsx_response(filename, sheet_title, columns, rows):
    """Excel download of `rows` with `columns` = [(header, getter)]. Header row
    in brand green, datetimes in local time, amounts as numbers."""
    from decimal import Decimal

    import openpyxl
    from django.http import HttpResponse
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    ws.append([h for h, _ in columns])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="194335")
    ws.freeze_panes = "A2"

    def value(v):
        if isinstance(v, datetime):
            return timezone.localtime(v).replace(tzinfo=None) if timezone.is_aware(v) else v
        if isinstance(v, Decimal):
            return float(v)
        return v

    for row in rows:
        ws.append([value(get(row)) for _, get in columns])

    for i, (header, _) in enumerate(columns, start=1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = max(12, len(header) + 4)
        if header in ("Created", "Created At", "Completed At", "Date"):
            ws.column_dimensions[letter].width = 20
            for cell in ws[letter][1:]:
                cell.number_format = "yyyy-mm-dd hh:mm"
        elif header in ("Amount", "Money In", "Money Out"):
            for cell in ws[letter][1:]:
                cell.number_format = "#,##0.00"

    resp = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{filename}-{timezone.localdate():%Y-%m-%d}.xlsx"'
    wb.save(resp)
    return resp


_NUMERIC_HEADERS = ("Amount", "Money In", "Money Out", "Balance", "Principal", "Paid", "Due")


def pdf_response(filename, title, columns, rows, meta=()):
    """The same export as xlsx_response, as a branded landscape PDF (the
    organisation's letterhead and colours)."""
    from decimal import Decimal

    from lendpoint.common.table_export import build_pdf, file_response

    def text(v):
        if v is None:
            return ""
        if isinstance(v, datetime):
            return (timezone.localtime(v) if timezone.is_aware(v) else v).strftime("%d %b %Y %H:%M")
        if isinstance(v, (Decimal, float, int)) and not isinstance(v, bool):
            return f"{Decimal(str(v)):,.2f}"
        if hasattr(v, "strftime"):
            return v.strftime("%d %b %Y")
        return str(v)

    headers = [h for h, _ in columns]
    numeric = tuple(i for i, h in enumerate(headers) if h in _NUMERIC_HEADERS)
    body = [[text(get(row)) for _, get in columns] for row in rows]
    widths = [1.6 if h in ("Client", "Description", "Purpose") else 1 for h in headers]
    resp = file_response(build_pdf(title, headers, body, widths, meta=meta, numeric_cols=numeric), "pdf", filename)
    return resp


def export_response(fmt, filename, title, columns, rows):
    """`?export=xlsx` → Excel, `?export=pdf` → PDF, of the same columns."""
    if fmt == "pdf":
        return pdf_response(filename, title, columns, rows)
    return xlsx_response(filename, title, columns, rows)


EXPORT_FORMATS = ("xlsx", "pdf")


class XlsxExportMixin:
    """`?export=xlsx` (or `?export=pdf`) on a ListAPIView returns every
    filtered row as Excel (or PDF) instead of a page. Set export_name,
    export_title and export_columns = [(header, getter(obj))]."""
    export_name = "export"
    export_title = "Export"
    export_columns = ()

    def list(self, request, *args, **kwargs):
        fmt = request.query_params.get("export")
        if fmt in EXPORT_FORMATS:
            qs = self.filter_queryset(self.get_queryset())
            return export_response(fmt, self.export_name, self.export_title, self.export_columns, qs.iterator())
        return super().list(request, *args, **kwargs)


def member_name(entry):
    return entry.member.full_name if entry.member else ""


def loan_ref(entry):
    return entry.loan_application.application_ref if entry.loan_application else ""
