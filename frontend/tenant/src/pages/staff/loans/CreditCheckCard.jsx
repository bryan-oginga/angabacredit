import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Textarea } from "@/components/ui/textarea";
import ConfirmDialog from "@/components/common/ConfirmDialog";
import { cn } from "@/lib/utils";
import CRBService from "@/services/api/CRBService";
import { FileSearch, Loader2, PenLine, RefreshCw, ShieldAlert, ShieldCheck, History } from "lucide-react";

// Credit bureau tab on the loan page: run a CRB check through the lender's
// own bureau subscription (crb app), or record a report read on the bureau's
// portal. Every check needs the client's consent and lands on the loan file.

const BUREAUS = [
  { value: "metropol", label: "Metropol" },
  { value: "transunion", label: "TransUnion" },
  { value: "creditinfo", label: "Creditinfo" },
];

const errorText = (e, fallback) => e?.response?.data?.detail || fallback;

function Card({ title, icon: Icon, action, children }) {
  return (
    <div className="rounded-2xl bg-card border border-border overflow-hidden shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-border bg-muted/70">
        <div className="flex items-center gap-2">
          <Icon className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
          <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted-foreground">{title}</p>
        </div>
        {action}
      </div>
      {children}
    </div>
  );
}

function ListingPill({ listing }) {
  if (!listing) return <span className="text-xs text-muted-foreground">Not stated</span>;
  const negative = listing === "negative";
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold",
      negative ? "bg-red-50 text-red-700 dark:bg-red-950/40 dark:text-red-300" : "bg-brand-primary text-white")}>
      {negative ? <ShieldAlert className="h-3 w-3" /> : <ShieldCheck className="h-3 w-3" />}
      {negative ? "Adverse listing" : "No adverse listing"}
    </span>
  );
}

function LatestResult({ check, fmt, fmtDate }) {
  const failed = check.status === "failed";
  const cells = [
    { label: "Score", value: check.score ?? "—", big: true },
    { label: "Grade", value: check.grade || "—" },
    { label: "Open accounts", value: check.open_accounts ?? "—" },
    { label: "Non-performing", value: check.non_performing_accounts ?? "—" },
    { label: "Arrears", value: check.total_arrears != null ? fmt(check.total_arrears) : "—" },
  ];
  return (
    <div className="p-4 space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span className="font-semibold text-foreground">{check.provider_name}</span>
        <span>·</span>
        <span>{fmtDate(check.created_at)}</span>
        {check.requested_by_name && <><span>·</span><span>by {check.requested_by_name}</span></>}
        {check.source === "manual" && <><span>·</span><span>recorded from the bureau's portal</span></>}
        {!failed && <span className="ml-auto"><ListingPill listing={check.listing} /></span>}
      </div>
      {failed ? (
        <p className="text-sm text-red-600">{check.summary || check.error}</p>
      ) : check.status === "not_found" ? (
        <p className="text-sm text-foreground">{check.summary}</p>
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-5 rounded-lg border border-border divide-x divide-border">
            {cells.map((c) => (
              <div key={c.label} className="px-3 py-2.5">
                <p className="text-[10px] font-bold uppercase tracking-widest text-muted-foreground">{c.label}</p>
                <p className={cn("mt-1 font-bold text-foreground", c.big ? "text-xl text-brand-primary dark:text-brand-secondary" : "text-sm")}>{c.value}</p>
              </div>
            ))}
          </div>
          <p className="text-sm text-foreground">{check.summary}</p>
          {check.bureau_reference && (
            <p className="text-[11px] text-muted-foreground">Bureau reference <span className="font-mono">{check.bureau_reference}</span></p>
          )}
        </>
      )}
    </div>
  );
}

function ManualDialog({ open, onOpenChange, onSave, saving }) {
  const [f, setF] = useState({ provider: "metropol", score: "", grade: "", listing: "", open_accounts: "",
    non_performing_accounts: "", total_arrears: "", bureau_reference: "", note: "", consent: false });
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  return (
    <ConfirmDialog
      open={open} onOpenChange={onOpenChange} loading={saving} confirmLabel="Save report"
      confirmDisabled={!f.consent} onConfirm={() => onSave(f)}
      title="Record a CRB report"
      description="For a report you pulled on the bureau's own portal. It is saved to this loan file like an API check."
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="m-bureau">Bureau</Label>
          <select id="m-bureau" value={f.provider} onChange={(e) => set("provider", e.target.value)}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm">
            {BUREAUS.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="m-listing">Listing</Label>
          <select id="m-listing" value={f.listing} onChange={(e) => set("listing", e.target.value)}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm">
            <option value="">Not stated</option>
            <option value="positive">No adverse listing</option>
            <option value="negative">Adverse listing</option>
          </select>
        </div>
        {[["score", "Score"], ["grade", "Grade"], ["open_accounts", "Open accounts"],
          ["non_performing_accounts", "Non-performing accounts"], ["total_arrears", "Arrears (amount)"],
          ["bureau_reference", "Bureau reference"]].map(([k, l]) => (
          <div key={k} className="space-y-1.5">
            <Label htmlFor={`m-${k}`}>{l}</Label>
            <Input id={`m-${k}`} value={f[k]} onChange={(e) => set(k, e.target.value)}
                   inputMode={["grade", "bureau_reference"].includes(k) ? "text" : "decimal"} />
          </div>
        ))}
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="m-note">Note</Label>
          <Textarea id="m-note" rows={2} value={f.note} onChange={(e) => set("note", e.target.value)} />
        </div>
        <label className="flex items-start gap-2 sm:col-span-2 text-xs text-foreground">
          <Checkbox checked={f.consent} onCheckedChange={(v) => set("consent", !!v)} className="mt-0.5" />
          The client consented to this credit bureau check.
        </label>
      </div>
    </ConfirmDialog>
  );
}

export default function CreditCheckCard({ loan, canCheck, isAdmin, fmt, fmtDate, showToast }) {
  const memberId = loan?.applicant?.id;
  const [status, setStatus] = useState(null);
  const [checks, setChecks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [provider, setProvider] = useState("");
  const [idNumber, setIdNumber] = useState("");
  const [consent, setConsent] = useState(false);
  const [running, setRunning] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const notify = showToast || (() => {});

  const load = () => {
    if (!memberId) return;
    Promise.all([CRBService.getStatus(), CRBService.getChecks({ member: memberId })])
      .then(([s, c]) => {
        setStatus(s);
        setChecks(c);
        setProvider((p) => p || s.bureaus.find((b) => b.is_default)?.provider || s.bureaus[0]?.provider || "");
      })
      .catch(() => setStatus({ connected: false, bureaus: [] }))
      .finally(() => setLoading(false));
  };

  useEffect(load, [memberId]);   // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (force = false) => {
    setRunning(true);
    try {
      const r = await CRBService.runCheck({
        member: memberId, loan: loan.id, provider, consent, force,
        identity_number: idNumber.trim() || undefined,
      });
      if (r.status === "failed") notify("error", r.summary || "The bureau check failed.");
      else if (r.reused) notify("success", `Using the ${r.provider_name} report from ${fmtDate(r.created_at)}. Run a fresh check to pay for a new one.`);
      else notify("success", "CRB report received.");
      setConsent(false);
      load();
    } catch (e) {
      notify("error", errorText(e, "Couldn't run the CRB check."));
    } finally {
      setRunning(false);
    }
  };

  const saveManual = async (f) => {
    setSaving(true);
    try {
      await CRBService.recordManual({ ...f, member: memberId, loan: loan.id });
      notify("success", "CRB report saved to the loan file.");
      setManualOpen(false);
      load();
    } catch (e) {
      notify("error", errorText(e, "Couldn't save the report."));
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>;
  }

  const latest = checks[0];
  const recentReused = latest && latest.status !== "failed" && latest.provider === provider &&
    (Date.now() - new Date(latest.created_at).getTime()) / 86400000 < (status?.reuse_days || 30);

  return (
    <div className="space-y-4">
      <Card title="Credit bureau check" icon={FileSearch}
            action={canCheck && (
              <Button size="sm" variant="outline" onClick={() => setManualOpen(true)}>
                <PenLine className="h-3.5 w-3.5 mr-1.5" /> Record a report
              </Button>
            )}>
        {!status?.connected ? (
          <div className="px-4 py-6 text-center space-y-2">
            <FileSearch className="h-7 w-7 mx-auto text-brand-primary dark:text-brand-secondary" />
            <p className="text-sm font-semibold text-foreground">No credit bureau connected</p>
            <p className="text-xs text-muted-foreground max-w-md mx-auto">
              Connect your Metropol, TransUnion or Creditinfo subscription to pull reports from this screen.
              Until then, record reports you pull on the bureau's portal.
            </p>
            {isAdmin && (
              <Button asChild size="sm" className="bg-brand-primary hover:bg-brand-primary/90 text-white mt-2">
                <Link to="/integrations/crb">Connect a bureau</Link>
              </Button>
            )}
          </div>
        ) : canCheck ? (
          <div className="p-4 space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="crb-bureau">Bureau</Label>
                <select id="crb-bureau" value={provider} onChange={(e) => setProvider(e.target.value)}
                        className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm">
                  {status.bureaus.map((b) => <option key={b.provider} value={b.provider}>{b.name}</option>)}
                </select>
              </div>
              <div className="space-y-1.5 sm:col-span-2">
                <Label htmlFor="crb-id">ID number</Label>
                <Input id="crb-id" value={idNumber} onChange={(e) => setIdNumber(e.target.value)}
                       placeholder="Leave blank to use the ID on the client's profile" />
              </div>
            </div>
            <label className="flex items-start gap-2 text-xs text-foreground">
              <Checkbox checked={consent} onCheckedChange={(v) => setConsent(!!v)} className="mt-0.5" />
              The client consented to a credit bureau check (Data Protection Act 2019).
            </label>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => run(false)} disabled={!consent || running || !provider}
                      className="bg-brand-primary hover:bg-brand-primary/90 text-white">
                {running ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <FileSearch className="h-4 w-4 mr-2" />}
                Run CRB check
              </Button>
              {recentReused && (
                <Button variant="outline" onClick={() => run(true)} disabled={!consent || running}>
                  <RefreshCw className="h-4 w-4 mr-2" /> Get a fresh report
                </Button>
              )}
            </div>
            <p className="text-[11px] text-muted-foreground">
              A report from the same bureau in the last {status.reuse_days} days is reused, so you aren't charged twice.
            </p>
          </div>
        ) : (
          <p className="px-4 py-4 text-xs text-muted-foreground">You can see CRB results but not run checks. An admin can grant "Run credit bureau (CRB) checks".</p>
        )}
      </Card>

      {latest && (
        <Card title="Latest result" icon={latest.listing === "negative" ? ShieldAlert : ShieldCheck}>
          <LatestResult check={latest} fmt={fmt} fmtDate={fmtDate} />
        </Card>
      )}

      {checks.length > 1 && (
        <Card title="Check history" icon={History}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-brand-primary text-white">
                  {["Date", "Bureau", "Score", "Listing", "Result", "By"].map((h) => (
                    <th key={h} className="px-3 py-2 text-left text-xs font-semibold whitespace-nowrap">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {checks.map((c) => (
                  <tr key={c.id} className="hover:bg-muted/50">
                    <td className="px-3 py-2 text-xs whitespace-nowrap">{fmtDate(c.created_at)}</td>
                    <td className="px-3 py-2 text-xs">{c.provider_name}{c.source === "manual" && " (manual)"}</td>
                    <td className="px-3 py-2 text-xs font-semibold">{c.score ?? "—"}</td>
                    <td className="px-3 py-2 text-xs">{c.listing_label || "—"}</td>
                    <td className="px-3 py-2 text-xs">{c.status_label}</td>
                    <td className="px-3 py-2 text-xs">{c.requested_by_name || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <ManualDialog open={manualOpen} onOpenChange={setManualOpen} onSave={saveManual} saving={saving} />
    </div>
  );
}
