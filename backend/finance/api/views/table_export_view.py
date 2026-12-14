"""
POST finance/export-table/ — a finance page's table, as shown, as Excel or PDF.

For pages whose rows are already on screen (Client Ledger, Other Income,
Reconciliation, Approvals). The browser sends what it shows; the server adds
the organisation's letterhead and brand colours.

    {"format": "xlsx" | "pdf", "title": "Other Income", "name": "other-income",
     "headers": [...], "rows": [[...], ...], "numeric": [column indexes], "meta": ["Filter: …"]}
"""
import re

from rest_framework import serializers
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, IsStaff
from lendpoint.common.table_export import build_pdf, build_xlsx, file_response

MAX_ROWS = 20000


class _Body(serializers.Serializer):
    format = serializers.ChoiceField(choices=["xlsx", "pdf"])
    title = serializers.CharField(max_length=120)
    name = serializers.CharField(max_length=60, required=False, default="export")
    headers = serializers.ListField(child=serializers.CharField(max_length=80, allow_blank=True), min_length=1,
                                    max_length=40)
    rows = serializers.ListField(child=serializers.ListField(allow_empty=True), max_length=MAX_ROWS)
    numeric = serializers.ListField(child=serializers.IntegerField(min_value=0), required=False, default=list)
    meta = serializers.ListField(child=serializers.CharField(max_length=200), required=False, default=list,
                                 max_length=5)


def _cell(v, numeric):
    if v is None:
        return ""
    if numeric and isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    if numeric:
        try:
            return float(str(v).replace(",", ""))
        except ValueError:
            pass
    return str(v)[:500]


class TableExportView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, IsStaff]

    def post(self, request):
        body = _Body(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        headers, numeric = d["headers"], set(d["numeric"])
        width = len(headers)
        rows = [[_cell(r[i] if i < len(r) else None, i in numeric) for i in range(width)] for r in d["rows"]]
        name = re.sub(r"[^a-z0-9-]+", "-", d["name"].lower()).strip("-") or "export"

        if d["format"] == "xlsx":
            widths = [max(12, len(h) + 4) for h in headers]
            return file_response(build_xlsx(d["title"], headers, rows, widths), "xlsx", name)

        text = [[f"{v:,.2f}" if i in numeric and isinstance(v, float) else v for i, v in enumerate(r)]
                for r in rows]
        return file_response(
            build_pdf(d["title"], headers, text, [1] * width, meta=d["meta"], numeric_cols=tuple(numeric)),
            "pdf", name,
        )
