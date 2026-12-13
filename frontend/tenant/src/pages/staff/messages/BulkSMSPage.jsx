/**
 * pages/staff/messages/BulkSMSPage.jsx
 *
 * Route: /messages/send   (perm: messaging.send)
 * Compose one SMS and send it to a list of clients: all, due soon, overdue,
 * inactive, never applied, not activated, a group, or clients picked
 * elsewhere (Members list / reports pass { audience, filters } in router
 * state or ?audience=&min_days= in the URL).
 *
 * The preview is rendered by the backend — the same code the send uses — so
 * the count, skipped numbers and sample texts are exactly what goes out.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { useCurrency } from "@/hooks/useCurrency";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertTriangle, BookmarkPlus, Loader2, Megaphone, MessageSquare, Send, Users, BellRing,
} from "lucide-react";
import BulkSMSService from "@/services/api/BulkSMSService";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { SmsAllowanceCard } from "@/components/sms/SmsAllowance";

const KINDS = [
  { key: "service", label: "Reminder / notice", icon: BellRing,
    help: "Loan reminders, notices and account updates. Goes to everyone in the list." },
  { key: "promotional", label: "Promotion", icon: Megaphone,
    help: "Offers and win-back messages. Skips clients who opted out of promotions." },
];

// Rough client-side segment count while typing; the server preview is exact
// (placeholders change the length per client).
const GSM = /^[@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !"#¤%&'()*+,\-./0-9:;<=>?¡A-ZÄÖÑÜ§¿a-zäöñüà^{}\\[~\]|€]*$/;
function segments(text) {
  if (!text) return { chars: 0, parts: 0 };
  const gsm = GSM.test(text);
  const chars = gsm ? [...text].reduce((n, c) => n + ("^{}\\[~]|€".includes(c) ? 2 : 1), 0) : text.length;
  const [single, multi] = gsm ? [160, 153] : [70, 67];
  return { chars, parts: chars <= single ? 1 : Math.ceil(chars / multi), gsm };
}

const SKIP_LABELS = {
  no_phone: "no phone number",
  invalid_phone: "invalid phone number",
  duplicate: "same number as another client",
  opted_out: "opted out of promotions",
};

const errText = (e, fallback) => e?.response?.data?.detail || fallback;

function SmsBubble({ sample }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-3 text-xs">
        <span className="font-semibold text-foreground truncate">{sample.name}</span>
        <span className="font-mono text-muted-foreground shrink-0">{sample.phone}</span>
      </div>
      <div className="rounded-2xl rounded-tl-sm bg-muted px-4 py-3 text-sm leading-relaxed text-foreground whitespace-pre-line break-words">
        {sample.text}
      </div>
      <p className={cn("text-right text-[11px]", sample.parts > 1 ? "text-amber-700 dark:text-amber-400" : "text-muted-foreground")}>
        {sample.text.length} characters · {sample.parts} SMS
      </p>
    </div>
  );
}

function initialFromRoute(location, params) {
  const st = location.state || {};
  if (st.audience) return { audience: st.audience, filters: st.filters || {}, names: st.names || [] };
  const audience = params.get("audience");
  if (!audience) return { audience: "all", filters: {}, names: [] };
  const filters = {};
  ["days", "min_days", "group_id"].forEach((k) => { if (params.get(k)) filters[k] = Number(params.get(k)); });
  return { audience, filters, names: [] };
}

export default function BulkSMSPage() {
  const { sym } = useCurrency();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const init = useMemo(() => initialFromRoute(location, params), []); // eslint-disable-line react-hooks/exhaustive-deps

  const [options, setOptions] = useState(null);
  const [templates, setTemplates] = useState([]);
  const [audience, setAudience] = useState(init.audience);
  const [filters, setFilters] = useState(init.filters);
  const [kind, setKind] = useState("service");
  const [message, setMessage] = useState("");
  const [preview, setPreview] = useState(null);
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [templateName, setTemplateName] = useState("");
  const [notice, setNotice] = useState(null);
  const textRef = useRef(null);
  const reqId = useRef(0);

  useEffect(() => {
    BulkSMSService.getOptions().then(setOptions).catch(() => setPreviewError("Couldn't load the send options."));
    BulkSMSService.listTemplates().then(setTemplates).catch(() => {});
  }, []);

  const audiences = useMemo(() => {
    const list = options?.audiences ?? [];
    // "Selected clients" only makes sense when someone was picked elsewhere.
    return list.filter((a) => a.key !== "selected" || audience === "selected");
  }, [options, audience]);
  const current = audiences.find((a) => a.key === audience);

  // Live preview: counts as soon as the audience changes, texts once there's a message.
  useEffect(() => {
    if (!options) return;
    if (audience === "group" && !filters.group_id) { setPreview(null); return; }
    const id = ++reqId.current;
    setPreviewing(true);
    const t = setTimeout(() => {
      BulkSMSService.preview({ audience, filters, message, kind })
        .then((res) => { if (id === reqId.current) { setPreview(res); setPreviewError(null); } })
        .catch((e) => { if (id === reqId.current) { setPreview(null); setPreviewError(errText(e, "Couldn't prepare the preview.")); } })
        .finally(() => { if (id === reqId.current) setPreviewing(false); });
    }, message ? 600 : 150);
    return () => clearTimeout(t);
  }, [options, audience, filters, message, kind]);

  const pickAudience = (a) => {
    setAudience(a.key);
    setFilters(a.option ? { [a.option.key]: a.option.default } : {});
  };

  const insertPlaceholder = (key) => {
    const el = textRef.current;
    const token = `{${key}}`;
    if (!el) { setMessage((m) => m + token); return; }
    const start = el.selectionStart ?? message.length;
    const end = el.selectionEnd ?? message.length;
    const next = message.slice(0, start) + token + message.slice(end);
    setMessage(next);
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(start + token.length, start + token.length); });
  };

  const applyTemplate = (id) => {
    const t = templates.find((x) => String(x.id) === String(id));
    if (t) { setMessage(t.body); setKind(t.kind); }
  };

  const saveTemplate = async () => {
    try {
      const t = await BulkSMSService.createTemplate({ name: templateName.trim(), body: message, kind });
      setTemplates((list) => [...list, t].sort((a, b) => a.name.localeCompare(b.name)));
      setSaveOpen(false);
      setTemplateName("");
      setNotice(`Saved "${t.name}" to your templates.`);
    } catch (e) {
      const d = e?.response?.data;
      setNotice(null);
      setPreviewError(d?.body?.[0] || d?.name?.[0] || errText(e, "Couldn't save the template."));
    }
  };

  const send = async () => {
    setSending(true);
    setSendError(null);
    try {
      const campaign = await BulkSMSService.send({ audience, filters, message, kind });
      navigate(`/messages/sent/${campaign.id}`, { state: { justSent: true } });
    } catch (e) {
      setSendError(errText(e, "Couldn't send the messages."));
      setSending(false);
    }
  };

  const seg = segments(message);
  const count = preview?.count ?? 0;
  const canSend = message.trim() && preview && count > 0 && !previewing && !previewError && !preview.over_allowance;
  const skippedEntries = Object.entries(preview?.skipped || {}).filter(([, n]) => n > 0);

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="max-w-screen-xl mx-auto space-y-5">

        <div className="space-y-1">
          <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
            Send Bulk SMS
          </h1>
          <p className="text-sm text-muted-foreground">
            Pick who to text, write one message, and each client gets their own name, balance and due date.
          </p>
        </div>

        {notice && (
          <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700 dark:text-emerald-300">{notice}</div>
        )}

        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
          <div className="space-y-5 min-w-0">

            {/* 1 — Who */}
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base flex items-center gap-2">
                  <Users className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> 1. Who gets it
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                {!options ? (
                  <div className="flex justify-center py-8"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>
                ) : (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {audiences.map((a) => (
                      <button key={a.key} type="button" onClick={() => pickAudience(a)}
                              className={cn("rounded-lg border px-3 py-2.5 text-left transition-colors",
                                audience === a.key
                                  ? "border-brand-primary bg-brand-primary/5 ring-1 ring-brand-primary"
                                  : "border-border hover:border-brand-primary/40")}>
                        <p className={cn("text-sm font-semibold", audience === a.key ? "text-brand-primary dark:text-brand-secondary" : "text-foreground")}>
                          {a.label}
                        </p>
                        <p className="text-xs text-muted-foreground">{a.description}</p>
                      </button>
                    ))}
                  </div>
                )}

                {current?.option && (
                  <label className="flex items-center gap-3 text-sm">
                    <span className="text-muted-foreground">{current.option.label}</span>
                    <Input type="number" min={current.option.key === "days" ? 0 : 1} max={3650}
                           className="h-9 w-24"
                           value={filters[current.option.key] ?? ""}
                           onWheel={(e) => e.currentTarget.blur()}
                           onChange={(e) => setFilters({ ...filters, [current.option.key]: e.target.value === "" ? "" : Number(e.target.value) })} />
                  </label>
                )}

                {audience === "group" && (
                  <label className="flex items-center gap-3 text-sm">
                    <span className="text-muted-foreground">Group</span>
                    <select className="h-9 rounded-md border border-input bg-background px-2 text-sm min-w-[200px]"
                            value={filters.group_id ?? ""}
                            onChange={(e) => setFilters({ group_id: e.target.value ? Number(e.target.value) : "" })}>
                      <option value="">Choose a group…</option>
                      {(options?.groups ?? []).map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
                    </select>
                  </label>
                )}

                {audience === "selected" && init.names.length > 0 && (
                  <p className="text-xs text-muted-foreground">
                    {init.names.slice(0, 5).join(", ")}{init.names.length > 5 && ` and ${init.names.length - 5} more`}
                  </p>
                )}
              </CardContent>
            </Card>

            {/* 2 — Message */}
            <Card>
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-base flex items-center gap-2">
                    <MessageSquare className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> 2. Message
                  </CardTitle>
                  {templates.length > 0 && (
                    <select className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                            value="" onChange={(e) => applyTemplate(e.target.value)}>
                      <option value="">Use a template…</option>
                      {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                    </select>
                  )}
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid gap-2 sm:grid-cols-2">
                  {KINDS.map((k) => (
                    <button key={k.key} type="button" onClick={() => setKind(k.key)}
                            className={cn("rounded-lg border px-3 py-2.5 text-left transition-colors",
                              kind === k.key ? "border-brand-primary bg-brand-primary/5 ring-1 ring-brand-primary" : "border-border hover:border-brand-primary/40")}>
                      <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
                        <k.icon className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> {k.label}
                      </p>
                      <p className="text-xs text-muted-foreground">{k.help}</p>
                    </button>
                  ))}
                </div>

                <div className="space-y-2">
                  <Textarea ref={textRef} rows={6} value={message} onChange={(e) => setMessage(e.target.value)}
                            placeholder={`Hi {first_name}, your loan payment of ${sym} {amount_due} is due on {due_date}. Pay via paybill {paybill}, account {account_number}.`}
                            className="text-sm" />
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
                    <span className={cn(seg.parts > 1 && "text-amber-700 dark:text-amber-400")}>
                      {seg.chars} characters · {seg.parts} SMS per client{seg.gsm === false && " · special characters use 70 per SMS"}
                    </span>
                    <button type="button" disabled={!message.trim()} onClick={() => setSaveOpen(true)}
                            className="inline-flex items-center gap-1 font-medium text-brand-primary disabled:opacity-40 dark:text-brand-secondary">
                      <BookmarkPlus className="h-3.5 w-3.5" /> Save as template
                    </button>
                  </div>
                </div>

                <div className="space-y-1.5">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">Insert</p>
                  <div className="flex flex-wrap gap-1.5">
                    {(options?.placeholders ?? []).map((p) => (
                      <button key={p.key} type="button" title={p.description} onClick={() => insertPlaceholder(p.key)}
                              className="rounded-md border border-border px-2 py-1 font-mono text-[11px] text-foreground hover:border-brand-primary hover:text-brand-primary">
                        {`{${p.key}}`}
                      </button>
                    ))}
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Preview */}
          <div className="relative min-h-[420px]">
            <Card className="flex flex-col lg:absolute lg:inset-0">
              <CardHeader className="pb-3">
                <CardTitle className="text-base flex items-center justify-between">
                  Preview
                  {previewing && <Loader2 className="h-4 w-4 animate-spin text-brand-primary" />}
                </CardTitle>
              </CardHeader>
              <CardContent className="flex min-h-0 flex-1 flex-col gap-4">
                {previewError && (
                  <div className="flex gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-800 dark:bg-red-500/10 dark:text-red-300 dark:border-red-500/30">
                    <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />{previewError}
                  </div>
                )}
                {!preview && !previewError && (
                  <p className="py-6 text-center text-sm text-muted-foreground">
                    {audience === "group" ? "Choose a group to see who gets it." : "Working out who gets it…"}
                  </p>
                )}
                {preview && (
                  <div className="flex min-h-0 flex-1 flex-col gap-4">
                    <div className="grid grid-cols-2 gap-2">
                      <div className="rounded-xl border border-border p-3">
                        <p className="text-2xl font-bold text-foreground">{count.toLocaleString()}</p>
                        <p className="text-xs text-muted-foreground">clients get it</p>
                      </div>
                      <div className="rounded-xl border border-border p-3">
                        <p className="text-2xl font-bold text-foreground">{message.trim() ? preview.total_parts.toLocaleString() : "—"}</p>
                        <p className="text-xs text-muted-foreground">
                          SMS in total
                        </p>
                      </div>
                    </div>
                    {skippedEntries.length > 0 && (
                      <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:bg-amber-500/10 dark:text-amber-200 dark:border-amber-500/30">
                        <p className="font-semibold">{preview.skipped_total.toLocaleString()} skipped</p>
                        <ul className="mt-1 space-y-0.5">
                          {skippedEntries.map(([k, n]) => <li key={k}>{n.toLocaleString()} — {SKIP_LABELS[k] || k}</li>)}
                        </ul>
                      </div>
                    )}
                    {preview.samples?.length > 0 ? (
                      <div className="flex min-h-0 flex-1 flex-col gap-2">
                        <p className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                          How it reads{count > preview.samples.length ? ` · ${preview.samples.length} of ${count.toLocaleString()}` : ""}
                        </p>
                        {/* Only the samples scroll, so the card never outgrows the form. */}
                        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
                          {preview.samples.map((s, i) => <SmsBubble key={i} sample={s} />)}
                        </div>
                      </div>
                    ) : (
                      <p className="flex-1 text-xs text-muted-foreground">
                        {message.trim() ? "" : "Write a message to see how it reads for real clients."}
                      </p>
                    )}
                    <SmsAllowanceCard allowance={preview.allowance} needed={message.trim() ? preview.total_parts : 0} />
                  </div>
                )}
                {!preview && <div className="flex-1" />}
                <Button className="w-full shrink-0 bg-brand-primary text-white hover:bg-brand-primary/90"
                        disabled={!canSend} onClick={() => { setSendError(null); setConfirmOpen(true); }}>
                  <Send className="h-4 w-4 mr-2" />
                  {count > 0 ? `Send to ${count.toLocaleString()} client${count === 1 ? "" : "s"}` : "Send"}
                </Button>
              </CardContent>
            </Card>
          </div>
        </div>
      </div>

      {/* Confirm */}
      <Dialog open={confirmOpen} onOpenChange={(o) => !o && !sending && setConfirmOpen(false)}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Send className="h-5 w-5 text-brand-primary" /> Send this SMS?
            </DialogTitle>
            <DialogDescription>
              {count.toLocaleString()} client{count === 1 ? "" : "s"} ({preview?.audience_label}) ·{" "}
              {preview?.total_parts?.toLocaleString()} SMS.
              This can't be undone once messages go out.
            </DialogDescription>
          </DialogHeader>
          {sendError && (
            <div className="flex gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-800 dark:bg-red-500/10 dark:text-red-300 dark:border-red-500/30">
              <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />{sendError}
            </div>
          )}
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setConfirmOpen(false)} disabled={sending}>Cancel</Button>
            <Button onClick={send} disabled={sending} className="bg-brand-primary text-white hover:bg-brand-primary/90">
              {sending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Send className="h-4 w-4 mr-2" />}
              Send now
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Save as template */}
      <Dialog open={saveOpen} onOpenChange={setSaveOpen}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Save as template</DialogTitle>
            <DialogDescription>Reuse this message next time from "Use a template".</DialogDescription>
          </DialogHeader>
          <Input autoFocus placeholder="e.g. Overdue reminder" value={templateName}
                 onChange={(e) => setTemplateName(e.target.value)} maxLength={100} />
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setSaveOpen(false)}>Cancel</Button>
            <Button disabled={!templateName.trim()} onClick={saveTemplate}
                    className="bg-brand-primary text-white hover:bg-brand-primary/90">Save</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
