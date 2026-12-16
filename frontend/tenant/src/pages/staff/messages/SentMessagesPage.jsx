/**
 * pages/staff/messages/SentMessagesPage.jsx
 *
 * Route: /messages/sent   (perm: messaging.view)
 * Every bulk SMS send: who it went to, how many went out / failed, cost.
 */
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight, Loader2, MessageSquare, RefreshCw, Send } from "lucide-react";
import BulkSMSService from "@/services/api/BulkSMSService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { HEAD_ROW } from "@/pages/staff/reports/ReportUI";
import { CampaignStatusPill } from "./CampaignStatusPill";

export const fmtDateTime = (v) => v ? new Date(v).toLocaleString(undefined, {
  day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
}) : "—";

export default function SentMessagesPage() {
  const navigate = useNavigate();
  const { hasPermission } = usePermissions();
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    BulkSMSService.listCampaigns({ page })
      .then((d) => { setData(d); setError(null); })
      .catch(() => setError("Couldn't load sent messages."));
  }, [page]);

  useEffect(() => { load(); }, [load]);

  // Keep counts moving while something is still going out.
  const rows = data?.results ?? data ?? [];
  const active = rows.some((r) => r.status === "queued" || r.status === "sending");
  useEffect(() => {
    if (!active) return;
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [active, load]);

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="max-w-screen-xl mx-auto space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
              Sent Messages
            </h1>
            <p className="text-sm text-muted-foreground">Every bulk SMS your team has sent, and how each one went.</p>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={load} className="h-9 gap-1.5"><RefreshCw className="h-3.5 w-3.5" /> Refresh</Button>
            {hasPermission("messaging.send") && (
              <Button size="sm" onClick={() => navigate("/messages/send")}
                      className="h-9 gap-1.5 bg-brand-primary text-white hover:bg-brand-primary/90">
                <Send className="h-3.5 w-3.5" /> New bulk SMS
              </Button>
            )}
          </div>
        </div>

        {error && <div className="rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</div>}

        <Card>
          <CardContent className="p-0">
            {!data ? (
              <div className="flex justify-center py-16"><Loader2 className="h-6 w-6 animate-spin text-brand-primary" /></div>
            ) : rows.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-16 gap-2 text-muted-foreground">
                <MessageSquare className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
                <p className="text-sm font-semibold">No bulk SMS sent yet</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow className={HEAD_ROW}>
                      <TableHead>Sent</TableHead>
                      <TableHead>To</TableHead>
                      <TableHead>Message</TableHead>
                      <TableHead className="text-right">Recipients</TableHead>
                      <TableHead className="text-right">Delivered</TableHead>
                      <TableHead className="text-right">Failed</TableHead>
                      <TableHead className="text-right">SMS</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>By</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {rows.map((c) => (
                      <TableRow key={c.id} className="cursor-pointer" onClick={() => navigate(`/messages/sent/${c.id}`)}>
                        <TableCell className="whitespace-nowrap text-xs">{fmtDateTime(c.created_at)}</TableCell>
                        <TableCell className="text-sm font-medium">
                          {c.audience_label}
                          {c.kind === "promotional" && <span className="ml-1.5 text-[10px] font-semibold capitalize text-muted-foreground">promo</span>}
                        </TableCell>
                        <TableCell className="max-w-[320px] truncate text-xs text-muted-foreground" title={c.message}>{c.message}</TableCell>
                        <TableCell className="text-right tabular-nums">{c.total_recipients.toLocaleString()}</TableCell>
                        <TableCell className="text-right tabular-nums text-emerald-700 dark:text-emerald-400">{c.sent_count.toLocaleString()}</TableCell>
                        <TableCell className="text-right tabular-nums text-red-600">{c.failed_count ? c.failed_count.toLocaleString() : "—"}</TableCell>
                        <TableCell className="text-right tabular-nums">{c.total_parts.toLocaleString()}</TableCell>
                        <TableCell><CampaignStatusPill status={c.status} /></TableCell>
                        <TableCell className="text-xs whitespace-nowrap">{c.created_by_name || "—"}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </CardContent>
        </Card>

        {data?.count > rows.length && (
          <div className="flex items-center justify-end gap-2">
            <Button variant="outline" className="h-8 px-3 text-xs gap-1" disabled={!data.previous} onClick={() => setPage((p) => p - 1)}>
              <ChevronLeft className="h-3.5 w-3.5" /> Previous
            </Button>
            <Button variant="outline" className="h-8 px-3 text-xs gap-1" disabled={!data.next} onClick={() => setPage((p) => p + 1)}>
              Next <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
