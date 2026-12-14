/**
 * Export a table that is already on screen as Excel or PDF, with the
 * organisation's letterhead (POST finance/export-table/).
 *
 *   exportTable("pdf", {
 *     title: "Other Income", name: "other-income", rows,
 *     columns: [{ header: "Date", value: (r) => r.received_on }, { header: "Amount", value: (r) => r.amount, numeric: true }],
 *     meta: ["Category: Rent"],
 *   })
 */
import apiClient from "@/services/api/apiClient";
import { downloadBlob, today } from "@/lib/csv";

export async function exportTable(format, { title, name, columns, rows, meta = [] }) {
  const ext = format === "pdf" ? "pdf" : "xlsx";
  const plain = (v) => (v == null ? "" : typeof v === "number" ? v : String(v));
  const res = await apiClient.post(
    "finance/export-table/",
    {
      format: ext,
      title,
      name,
      headers: columns.map((c) => c.header),
      numeric: columns.map((c, i) => (c.numeric ? i : -1)).filter((i) => i >= 0),
      rows: (rows || []).map((r) => columns.map((c) => plain(c.value(r)))),
      meta: meta.filter(Boolean),
    },
    { responseType: "blob" },
  );
  downloadBlob(res.data, `${name}-${today()}.${ext}`);
}
