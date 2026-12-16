// Support → customer inquiries: messages sent from the website's contact form
// (backend support.Inquiry). Staff read them here and reply; the reply is
// emailed to the customer from the support address, so their answer comes
// back to that mailbox.
import React, { useCallback, useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Inbox, Mail, Phone, Send, Search, Loader2, CheckCircle2, RotateCcw, AlertCircle, ArrowLeft,
} from "lucide-react";
import { cn } from "@/lib/utils";
import SupportService from "@/services/api/support.service";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { apiErrorMessage } from "@/utils/apiError";

const TABS = [
  { key: "new", label: "New" },
  { key: "open", label: "Open" },
  { key: "replied", label: "Replied" },
  { key: "closed", label: "Closed" },
  { key: "all", label: "All" },
];

const STATUS_STYLE = {
  new: "bg-brand-primary/10 text-brand-primary",
  open: "bg-amber-100 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300",
  replied: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-300",
  closed: "bg-muted text-muted-foreground",
};

function when(value) {
  if (!value) return "";
  const d = new Date(value);
  const sameDay = d.toDateString() === new Date().toDateString();
  return sameDay
    ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
}

function StatusPill({ status }) {
  return (
    <span className={cn("text-[11px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-full", STATUS_STYLE[status])}>
      {status}
    </span>
  );
}

export default function SupportPage() {
  const { hasPermission } = usePermissions();
  const canReply = hasPermission("inquiries.reply");

  const [tab, setTab] = useState("new");
  const [q, setQ] = useState("");
  const [list, setList] = useState(null);
  const [counts, setCounts] = useState({});
  const [selectedId, setSelectedId] = useState(null);
  const [inquiry, setInquiry] = useState(null);
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const loadList = useCallback(async () => {
    try {
      const data = await SupportService.getInquiries({ status: tab, q: q.trim() || undefined });
      setList(data.results);
      setCounts(data.counts);
    } catch (err) {
      setList([]);
      setError(apiErrorMessage(err, "Couldn't load inquiries."));
    }
  }, [tab, q]);

  useEffect(() => {
    const t = setTimeout(loadList, q ? 300 : 0);
    return () => clearTimeout(t);
  }, [loadList, q]);

  const open = async (id) => {
    setSelectedId(id);
    setInquiry(null);
    setReply("");
    setError(null);
    setNotice(null);
    try {
      setInquiry(await SupportService.getInquiry(id));
      loadList(); // a new one is now read
    } catch (err) {
      setError(apiErrorMessage(err, "Couldn't open this inquiry."));
    }
  };

  const sendReply = async () => {
    if (!reply.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setInquiry(await SupportService.replyToInquiry(inquiry.id, reply.trim()));
      setReply("");
      setNotice(`Reply emailed to ${inquiry.email}.`);
      loadList();
    } catch (err) {
      const data = err?.response?.data;
      if (data?.inquiry) setInquiry(data.inquiry);
      setError(apiErrorMessage(err, "Couldn't send the reply."));
    } finally {
      setBusy(false);
    }
  };

  const setStatus = async (status) => {
    setBusy(true);
    setError(null);
    try {
      setInquiry(await SupportService.setInquiryStatus(inquiry.id, status));
      loadList();
    } catch (err) {
      setError(apiErrorMessage(err, "Couldn't update the inquiry."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-background">
      <div className="max-w-7xl mx-auto p-6 space-y-5">
        <div className="flex items-center gap-3">
          <Inbox className="h-6 w-6 text-brand-primary" />
          <div>
            <h1 className="text-2xl font-bold text-foreground tracking-tight">Customer Inquiries</h1>
            <p className="text-sm text-muted-foreground mt-0.5">
              Messages from the website's contact form. Replies are emailed to the customer from the support address.
            </p>
          </div>
        </div>

        <div className="grid gap-5 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
          {/* List */}
          <Card className={cn("border-border shadow-sm overflow-hidden", selectedId && "hidden lg:block")}>
            <div className="p-3 border-b border-border space-y-3">
              <div className="flex flex-wrap gap-1">
                {TABS.map((t) => (
                  <button
                    key={t.key}
                    onClick={() => { setTab(t.key); setList(null); }}
                    className={cn(
                      "px-3 py-1.5 rounded-md text-sm font-medium transition-colors",
                      tab === t.key ? "bg-brand-primary text-white" : "text-muted-foreground hover:bg-muted"
                    )}
                  >
                    {t.label}
                    {counts[t.key] > 0 && <span className="ml-1.5 text-xs opacity-80">{counts[t.key]}</span>}
                  </button>
                ))}
              </div>
              <div className="relative">
                <Search className="h-4 w-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
                <Input className="pl-9" placeholder="Search name, email, phone or message" value={q}
                  onChange={(e) => setQ(e.target.value)} />
              </div>
            </div>
            <div className="max-h-[calc(100vh-280px)] overflow-y-auto divide-y divide-border">
              {list === null ? (
                <div className="p-8 flex justify-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
              ) : list.length === 0 ? (
                <p className="p-8 text-center text-sm text-muted-foreground">No inquiries here.</p>
              ) : list.map((i) => (
                <button
                  key={i.id}
                  onClick={() => open(i.id)}
                  className={cn("w-full text-left p-3 hover:bg-muted/60 transition-colors",
                    selectedId === i.id && "bg-muted")}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className={cn("truncate text-sm", i.status === "new" ? "font-bold text-foreground" : "font-medium text-foreground")}>
                      {i.name}
                    </span>
                    <span className="text-xs text-muted-foreground shrink-0">{when(i.created_at)}</span>
                  </div>
                  <div className="flex items-center justify-between gap-2 mt-0.5">
                    <span className="truncate text-sm text-foreground/80">{i.subject || "(no subject)"}</span>
                    <StatusPill status={i.status} />
                  </div>
                  <p className="text-xs text-muted-foreground line-clamp-2 mt-1">{i.preview}</p>
                </button>
              ))}
            </div>
          </Card>

          {/* Detail */}
          <Card className={cn("border-border shadow-sm", !selectedId && "hidden lg:block")}>
            <CardContent className="p-5">
              {!selectedId ? (
                <div className="py-20 text-center text-sm text-muted-foreground">
                  <Mail className="h-8 w-8 mx-auto mb-3 opacity-40" />
                  Select an inquiry to read it.
                </div>
              ) : !inquiry ? (
                error
                  ? <p className="text-sm text-red-600">{error}</p>
                  : <div className="py-20 flex justify-center"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
              ) : (
                <div className="space-y-5">
                  <button className="lg:hidden inline-flex items-center gap-1 text-sm text-muted-foreground"
                    onClick={() => { setSelectedId(null); setInquiry(null); }}>
                    <ArrowLeft className="h-4 w-4" /> Back
                  </button>

                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h2 className="text-lg font-semibold text-foreground break-words">{inquiry.subject || "(no subject)"}</h2>
                      <p className="text-sm text-foreground mt-1">{inquiry.name}</p>
                      <div className="flex flex-wrap gap-x-4 gap-y-1 mt-1 text-sm">
                        <a href={`mailto:${inquiry.email}`} className="inline-flex items-center gap-1 text-brand-primary dark:text-brand-secondary hover:underline">
                          <Mail className="h-3.5 w-3.5" />{inquiry.email}
                        </a>
                        {inquiry.phone && (
                          <a href={`tel:${inquiry.phone.replace(/\s/g, "")}`} className="inline-flex items-center gap-1 text-brand-primary dark:text-brand-secondary hover:underline">
                            <Phone className="h-3.5 w-3.5" />{inquiry.phone}
                          </a>
                        )}
                      </div>
                      <p className="text-xs text-muted-foreground mt-1">
                        {inquiry.source} · {new Date(inquiry.created_at).toLocaleString()}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusPill status={inquiry.status} />
                      {canReply && (inquiry.status === "closed" ? (
                        <Button variant="outline" size="sm" disabled={busy} onClick={() => setStatus("open")}>
                          <RotateCcw className="h-4 w-4 mr-1" />Reopen
                        </Button>
                      ) : (
                        <Button variant="outline" size="sm" disabled={busy} onClick={() => setStatus("closed")}>
                          <CheckCircle2 className="h-4 w-4 mr-1" />Close
                        </Button>
                      ))}
                    </div>
                  </div>

                  <div className="rounded-lg bg-muted/50 p-4 text-sm text-foreground whitespace-pre-wrap break-words">
                    {inquiry.message}
                  </div>

                  {inquiry.replies.length > 0 && (
                    <div className="space-y-3">
                      <h3 className="text-sm font-semibold text-foreground">Replies</h3>
                      {inquiry.replies.map((r) => (
                        <div key={r.id} className={cn("rounded-lg border p-4 text-sm ml-6",
                          r.status === "failed" ? "border-red-300 bg-red-50 dark:bg-red-950/20" : "border-brand-primary/20 bg-brand-primary/5")}>
                          <div className="flex justify-between gap-2 text-xs text-muted-foreground mb-2">
                            <span>{r.sent_by || "Staff"}</span>
                            <span>{new Date(r.created_at).toLocaleString()}</span>
                          </div>
                          <p className="whitespace-pre-wrap break-words text-foreground">{r.body}</p>
                          {r.status === "failed" && (
                            <p className="mt-2 text-xs text-red-600">Not delivered: {r.error}</p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  {error && (
                    <p className="flex items-center gap-2 text-sm text-red-600"><AlertCircle className="h-4 w-4" />{error}</p>
                  )}
                  {notice && (
                    <p className="flex items-center gap-2 text-sm text-emerald-700 dark:text-emerald-400"><CheckCircle2 className="h-4 w-4" />{notice}</p>
                  )}

                  {canReply && inquiry.status !== "closed" && (
                    <div className="space-y-2">
                      <Textarea rows={6} placeholder={`Reply to ${inquiry.name}…`} value={reply}
                        onChange={(e) => setReply(e.target.value)} />
                      <div className="flex items-center justify-between gap-3">
                        <p className="text-xs text-muted-foreground">
                          Emailed to {inquiry.email} with their message quoted below.
                        </p>
                        <Button onClick={sendReply} disabled={busy || !reply.trim()}
                          className="bg-brand-primary text-white hover:bg-brand-primary/90">
                          {busy ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Send className="h-4 w-4 mr-2" />}
                          Send reply
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
