/**
 * Build and download a CSV. `columns`: [{ header, value: (row) => any }].
 * Prefixed with a BOM so Excel opens it as UTF-8.
 */
export function downloadCsv(filename, columns, rows) {
  const cell = (v) => {
    if (v == null) return "";
    let s = String(v);
    // Keep spreadsheet apps from evaluating cell text as a formula.
    if (/^[=+\-@\t\r]/.test(s) && !/^-?\d/.test(s)) s = `'${s}`;
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [
    columns.map((c) => cell(c.header)).join(","),
    ...rows.map((r) => columns.map((c) => cell(c.value(r))).join(",")),
  ];
  const BOM = String.fromCharCode(0xfeff);
  downloadBlob(new Blob([BOM + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }), filename);
}

/** Save a Blob (e.g. an .xlsx from the API) as a file. */
export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** Today as yyyy-mm-dd, for export file names. */
export const today = () => new Date().toISOString().slice(0, 10);
