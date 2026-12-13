/**
 * Excel / PDF export buttons for pages that export through one handler.
 *
 *   <ExportMenu onExport={(type) => api.export(type)} />   // type: "xlsx" | "pdf"
 *
 * onExport does the download; the pressed button spins while it runs and a
 * failure is surfaced through onError.
 */
import ExportButtons from "./ExportButtons";

export default function ExportMenu({ onExport, onError, disabled, className }) {
  const run = (type) => async () => {
    try { await onExport(type); }
    catch (e) { onError?.(e); }
  };
  return <ExportButtons excel={run("xlsx")} pdf={run("pdf")} disabled={disabled} className={className} />;
}
