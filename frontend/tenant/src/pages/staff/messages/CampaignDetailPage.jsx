/**
 * pages/staff/messages/CampaignDetailPage.jsx
 *
 * Route: /messages/sent/:id   (perm: messaging.view)
 * One bulk send: progress, the message, and every recipient with their own
 * text and status. Cancel while sending; resend the failed ones after.
 */
import { useCallback, useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft, CheckCircle2, ChevronLeft, ChevronRight, Loader2, RotateCcw, Search, XCircle,
} from "lucide-react";
import BulkSMSService from "@/services/api/BulkSMSService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { HEAD_ROW } from "@/pages/staff/reports/ReportUI";
import { CampaignStatusPill } from "./CampaignStatusPill";
import { fmtDateTime } from "./SentMessagesPage";
import { cn } from "@/lib/utils";

const FILTERS = [
  { key: "", label: "All" }, { key: "sent", label: "Delivered" }, { key: "failed", label: "Failed" },
  { key: "pending", label: "Waiting" }, { key: "cancelled", label: "Cancelled" },
];

export default function CampaignDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { hasPermission } = usePermissions();
  const canSend = hasPermission("messaging.send");

  const [campaign, setCampaign] = useState(null);
  const [recipients, setRecipients] = useState(null);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(location.state?.justSent ? "Sending — this page updates as messages go out." : null);

  const load = useCallback(() => {
    BulkSMSService.getCampaign(id).then(setCampaign).catch(() => setError("Couldn't load this send."));
    BulkSMSService.listRecipients(id, { page, status: filter || undefined, search: search || undefined })
      .then(setRecipients).catch(() => {});
  }, [id, page, filter, search]);

  useEffect(() => { const t = setTimeout(load, search ? 300 : 0); return () => clearTimeout(t); }, [load, search]);

  const running = campaign && (campaign.status === "queued" || campaign.status === "sending");
  useEffect(() => {
    if (!running) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [running, load]);

  const act = async (fn, done) => {
    setBusy(true); setError(null);
    try { await fn(); setNotice(done); load(); }
    catch (e) { setError(e?.response?.data?.detail || "That didn't work. Please try again."); }
    finally { setBusy(false); }
  };

  if (!campaign) {
    return (
      <div className="flex justify-center py-24">
        {error ? <p className="text-sm text-destructive">{error}</p> : <Loader2 className="h-6 w-6 animate-spin text-brand-primary" />}
      </div>
    );
  }

  const rows = recipients?.results ?? recipients ?? [];
  const done = campaign.sent_count + campaign.failed_count;
  const pct = campaign.total_recipients ? Math.round((done / campaign.total_recipients) * 100) : 0;

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="max-w-screen-xl mx-auto space-y-5">
        <button onClick={() => navigate("/messages/sent")} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-4 w-4" /> Sent messages
        </button>

        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-2xl font-bold text-brand-primary flex items-center gap-3">
              {campaign.audience_label}
              <CampaignStatusPill status={campaign.status} />
            </h1>
            <p className="text-sm text-muted-foreground">
              {fmtDateTime(campaign.created_at)}{campaign.created_by_name && ` · by ${campaign.created_by_name}`}
              {campaign.kind === "promotional" && " · promotion"}
            </p>
          </div>
          {canSend && (
            <div className="flex gap-2">
              {running && (
                <Button variant="outline" disabled={busy} className="h-9 gap-1.5 border-red-200 text-red-600 hover:bg-red-50"
                        onClick={() => act(() => BulkSMSService.cancel(id), "Stopped. Messages already sent can't be recalled.")}>
                  <XCircle className="h-4 w-4" /> Stop sending
                </Button>
              )}
              {!running && campaign.failed_count > 0 && (
                <Button disabled={busy} className="h-9 gap-1.5 bg-brand-primary text-white hover:bg-brand-primary/90"
                        onClick={() => act(() => BulkSMSService.retryFailed(id), "Resending the failed messages.")}>
                  <RotateCcw className="h-4 w-4" /> Resend {campaign.failed_count.toLocaleString()} failed
                </Button>
              )}
            </div>
          )}
        </div>

        {notice && (
          <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300">
            <CheckCircle2 className="h-4 w-4 shrink-0" /> {notice}
          </div>
        )}
        {error && <div className="rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</div>}

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          {[
            ["Recipients", campaign.total_recipients],
            ["Delivered to network", campaign.sent_count],
            ["Failed", campaign.failed_count],
            ["Skipped", campaign.skipped_count],
            ["SMS used", campaign.total_parts],
          ].map(([label, n]) => (
            <div key={label} className="rounded-xl border border-border bg-card p-3">
              <p className="text-2xl font-bold text-foreground tabular-nums">{n.toLocaleString()}</p>
              <p className="text-xs text-muted-foreground">{label}</p>
            </div>
          ))}
        </div>

        {running && (
          <div className="space-y-1">
            <div className="h-2 overflow-hidden rounded-full bg-muted">
              <div className="h-full bg-brand-primary transition-all" style={{ width: `${pct}%` }} />
            </div>
            <p className="text-xs text-muted-foreground">{done.toLocaleString()} of {campaign.total_recipients.toLocaleString()} processed</p>
          </div>
        )}

        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-sm">Message</CardTitle></CardHeader>
          <CardContent>
            <p className="whitespace-pre-line rounded-lg bg-muted px-4 py-3 font-mono text-sm">{campaign.message}</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="inline-flex rounded-lg border border-border bg-muted/40 p-0.5">
                {FILTERS.map((f) => (
                  <button key={f.key} onClick={() => { setFilter(f.key); setPage(1); }}
                          className={cn("rounded-md px-2.5 py-1 text-xs font-medium",
                            filter === f.key ? "bg-card text-brand-primary shadow-sm" : "text-muted-foreground hover:text-foreground")}>
                    {f.label}
                  </button>
                ))}
              </div>
              <div className="relative ml-auto w-full sm:w-64">
                <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input className="h-9 pl-8" placeholder="Search name or phone" value={search}
                       onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
              </div>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className={HEAD_ROW}>
                    <TableHead>Client</TableHead>
                    <TableHead>Phone</TableHead>
                    <TableHead>Message</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Sent at</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.length === 0 ? (
                    <TableRow><TableCell colSpan={5} className="py-10 text-center text-sm text-muted-foreground">No recipients here.</TableCell></TableRow>
                  ) : rows.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell className="text-sm font-medium whitespace-nowrap">
                        {r.member ? (
                          <button className="hover:text-brand-primary hover:underline" onClick={() => navigate(`/members/${r.member}/detail`)}>{r.name}</button>
                        ) : r.name}
                      </TableCell>
                      <TableCell className="font-mono text-xs whitespace-nowrap">{r.phone}</TableCell>
                      <TableCell className="max-w-[420px] text-xs text-muted-foreground">
                        <p className="line-clamp-2" title={r.text}>{r.text}</p>
                        {r.error && <p className="mt-0.5 text-red-600" title={r.error}>{r.error}</p>}
                      </TableCell>
                      <TableCell><CampaignStatusPill status={r.status} /></TableCell>
                      <TableCell className="text-xs whitespace-nowrap">{fmtDateTime(r.sent_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>

        {recipients?.count > rows.length && (
          <div className="flex items-center justify-end gap-2">
            <Button variant="outline" className="h-8 px-3 text-xs gap-1" disabled={!recipients.previous} onClick={() => setPage((p) => p - 1)}>
              <ChevronLeft className="h-3.5 w-3.5" /> Previous
            </Button>
            <Button variant="outline" className="h-8 px-3 text-xs gap-1" disabled={!recipients.next} onClick={() => setPage((p) => p + 1)}>
              Next <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
