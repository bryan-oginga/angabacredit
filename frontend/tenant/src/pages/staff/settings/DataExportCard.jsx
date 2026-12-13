import { useState } from "react";
import apiClient from "@/services/api/apiClient";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { DatabaseBackup, Download, Loader2 } from "lucide-react";

/* "Your data": the whole organisation as one ZIP — the owner can take it any time. */
export default function DataExportCard() {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);

  const download = async (withFiles) => {
    setBusy(withFiles ? "files" : "data"); setError(null);
    try {
      const res = await apiClient.get(`migration/export/${withFiles ? "?files=1" : ""}`,
        { responseType: "blob", timeout: 900000 });
      const name = (res.headers?.["content-disposition"] || "").match(/filename="?([^"]+)"?/)?.[1] || "angaba-export.zip";
      const url = window.URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url; a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      setError("The export failed. Try again, or ask us for a copy.");
    } finally { setBusy(null); }
  };

  return (
    <Card className="overflow-hidden border-border shadow-sm">
      <CardHeader className="bg-brand-primary px-5 py-3 space-y-0">
        <CardTitle className="text-sm font-semibold text-white flex items-center gap-2">
          <DatabaseBackup className="h-4 w-4" /> Your data
        </CardTitle>
      </CardHeader>
      <CardContent className="pt-4 pb-4 space-y-3">
        <p className="text-sm text-muted-foreground">
          Download everything your organisation has in the system — clients, loans, schedules, every transaction,
          guarantors, collateral, notes and history — as spreadsheets (CSV) in one ZIP.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" className="gap-1.5" onClick={() => download(false)} disabled={!!busy}>
            {busy === "data" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
            Export all data
          </Button>
          <Button variant="outline" size="sm" className="gap-1.5" onClick={() => download(true)} disabled={!!busy}>
            {busy === "files" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
            Export with documents
          </Button>
        </div>
        {busy === "files" && <p className="text-xs text-muted-foreground">Including documents can take a few minutes.</p>}
        {error && <p className="text-xs text-destructive">{error}</p>}
      </CardContent>
    </Card>
  );
}
