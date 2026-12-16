import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Search, ChevronLeft, Trash2, Smartphone, Wallet, Landmark, CircleCheck, Info, X, Layers,
} from "lucide-react";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import IntegrationsService from "@/services/api/IntegrationsService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { useCountries } from "@/hooks/useCountries";

const ACCOUNT_TYPES = [
  { value: "merchant", label: "Merchant code" },
  { value: "phone", label: "Phone number" },
  { value: "bank_account", label: "Account number" },
];

const GROUPS = [
  { kind: "mobile_money", label: "Mobile money", icon: Smartphone },
  { kind: "bank", label: "Banks", icon: Landmark },
  { kind: "aggregator", label: "Payment aggregators", icon: Layers },
  { kind: "wallet", label: "Wallets", icon: Wallet },
  { kind: "other", label: "Other", icon: Landmark },
];
// Catch-alls ("Other mobile money") sit under Other. Banks, mobile money APIs and
// aggregators with a setup_route open Integrations → Bank (live) or a request to connect them.
const groupOf = (p) => (!p.countries.length ? "other" : p.kind);
const iconOf = (p) => (p.kind === "bank" ? Landmark : p.kind === "wallet" ? Wallet : p.kind === "aggregator" ? Layers : Smartphone);

const selectCls = "flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm";

/**
 * Add a payment provider (pick from the catalogue, then enter the account) or
 * edit one (`existing`). Payment instructions only: there's no API link, so
 * the dialog says payments are recorded or uploaded.
 */
export default function PaymentProviderDialog({ open, onClose, existing = null, onSaved }) {
  const { countryCode, countryName } = useLocalization();
  const navigate = useNavigate();
  const countries = useCountries();
  const [catalogue, setCatalogue] = useState([]);
  const [picked, setPicked] = useState(null);       // catalogue entry
  const [scope, setScope] = useState("mine");       // "all" | "mine" (workspace country)
  const [query, setQuery] = useState("");
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open) return;
    setError(null); setQuery(""); setScope(countryCode ? "mine" : "all");
    IntegrationsService.getProviderCatalogue().then(setCatalogue).catch(() => setCatalogue([]));
    if (existing) {
      setForm({ ...existing });
    } else {
      setPicked(null);
      setForm({});
    }
  }, [open, existing]);

  useEffect(() => {
    if (existing && catalogue.length) setPicked(catalogue.find((p) => p.key === existing.provider) || null);
  }, [existing, catalogue]);

  const inMyCountry = (p) => p.countries.includes(countryCode);

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matches = catalogue
      .filter((p) => !p.hidden)
      .filter((p) => scope === "all" || !p.countries.length || inMyCountry(p))
      .filter((p) => !q || p.name.toLowerCase().includes(q))
      // The workspace's own country's providers first.
      .sort((a, b) => Number(inMyCountry(b)) - Number(inMyCountry(a)));
    return GROUPS
      .map((g) => ({ ...g, items: matches.filter((p) => groupOf(p) === g.kind) }))
      .filter((g) => g.items.length);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [catalogue, scope, query, countryCode]);

  const countryList = (isos) => isos.map((iso) => countries.find((c) => c.iso === iso)?.name || iso).join(", ");

  const pick = (p) => {
    // Live integrations (Kopo Kopo) have their own setup page.
    if (p.setup_route) {
      onClose();
      navigate(p.setup_route);
      return;
    }
    setPicked(p);
    setError(null);
    setForm({ provider: p.key, account_type: p.account, account_number: "", account_name: "", display_name: "", is_primary: true, is_active: true });
  };

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));

  const save = async () => {
    setSaving(true); setError(null);
    try {
      const payload = {
        provider: form.provider, display_name: form.display_name || "", account_type: form.account_type,
        account_number: form.account_number, account_name: form.account_name || "",
        is_primary: !!form.is_primary, is_active: form.is_active !== false,
      };
      if (existing) await IntegrationsService.updatePaymentProvider(existing.id, payload);
      else await IntegrationsService.addPaymentProvider(payload);
      onSaved?.();
      onClose();
    } catch (e) {
      const d = e?.response?.data || {};
      setError(d.account_number?.[0] || d.display_name?.[0] || d.non_field_errors?.[0] || d.detail || "Couldn't save the provider.");
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!existing || !window.confirm(`Remove ${existing.name}?`)) return;
    setSaving(true);
    try {
      await IntegrationsService.deletePaymentProvider(existing.id);
      onSaved?.();
      onClose();
    } catch {
      setError("Couldn't remove the provider.");
    } finally {
      setSaving(false);
    }
  };

  const choosing = !existing && !picked;
  const PickedIcon = picked ? iconOf(picked) : Smartphone;
  const typeLabel = ACCOUNT_TYPES.find((t) => t.value === form.account_type)?.label || "Number";
  const preview = form.account_number
    ? `Please pay via ${(picked?.custom_name && form.display_name) || picked?.name || existing?.name || ""} ${typeLabel.toLowerCase()} ${form.account_number}${form.account_name ? ` (${form.account_name})` : ""}.`
    : null;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="grid-cols-[minmax(0,1fr)] gap-0 overflow-hidden p-0 sm:max-w-2xl [&>button]:hidden">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-border px-6 py-4">
          <div className="flex min-w-0 items-start gap-3">
            {!choosing && <PickedIcon className="mt-0.5 h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />}
            <div className="min-w-0">
              <DialogTitle className="truncate text-base font-semibold">
                {existing ? existing.name : picked ? picked.name : "Add payment provider"}
              </DialogTitle>
              <DialogDescription className="mt-0.5 text-xs">
                {choosing
                  ? "Choose how clients pay you: mobile money, a bank or a payment aggregator."
                  : "Enter the account clients pay to. It's quoted in their payment reminders."}
              </DialogDescription>
            </div>
          </div>
          <button type="button" onClick={onClose} className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>

        {choosing ? (
          <>
            {/* Search + scope */}
            <div className="flex flex-col gap-2 border-b border-border px-6 py-3 sm:flex-row sm:items-center">
              <div className="relative min-w-0 flex-1">
                <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <Input autoFocus className="h-9 pl-9" placeholder="Search MTN, Airtel, Centenary, Stanbic…" value={query} onChange={(e) => setQuery(e.target.value)} />
              </div>
              <div className="inline-flex shrink-0 rounded-md border border-border p-0.5 text-xs font-medium">
                {[["all", "All countries"], ["mine", countryName || "My country"]].map(([value, label]) => (
                  <button key={value} type="button" onClick={() => setScope(value)}
                    className={cn("rounded px-3 py-1.5 transition-colors",
                      scope === value ? "bg-brand-primary text-white" : "text-muted-foreground hover:text-foreground")}>
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {/* Provider grid */}
            <div className="max-h-[26rem] min-w-0 space-y-5 overflow-y-auto px-6 py-4">
              {grouped.map((g) => (
                <section key={g.kind} className="space-y-2">
                  <h3 className="text-[11px] font-semibold capitalize tracking-wide text-muted-foreground">{g.label}</h3>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {g.items.map((p) => {
                      const Icon = iconOf(p);
                      return (
                        <button key={p.key} type="button" onClick={() => pick(p)}
                          title={p.countries.length ? countryList(p.countries) : "Any country"}
                          className="group flex min-w-0 items-center gap-3 rounded-lg border border-border px-3 py-2.5 text-left transition-all hover:border-brand-primary hover:shadow-sm">
                          <Icon className="h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" />
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-sm font-medium text-foreground">
                              {p.name}
                              {p.setup_route && (p.live
                                ? <span className="ml-1.5 text-[10px] font-semibold capitalize tracking-wide text-brand-primary dark:text-brand-secondary">Live link</span>
                                : <span className="ml-1.5 text-[10px] font-medium text-muted-foreground">We connect it</span>)}
                            </p>
                            <p className="truncate text-xs text-muted-foreground">
                              {!p.countries.length ? "Any country"
                                : p.countries.length === 1 ? countryList(p.countries)
                                : `${p.countries.length} countries`}
                            </p>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </section>
              ))}
              {!grouped.length && (
                <div className="py-10 text-center">
                  <p className="text-sm font-medium text-foreground">No providers match “{query}”.</p>
                  <p className="mt-1 text-xs text-muted-foreground">Use “Other mobile money” or “Bank account” for any provider not listed.</p>
                </div>
              )}
            </div>
          </>
        ) : (
          <div className="min-w-0 space-y-4 px-6 py-5">
            {(picked?.custom_name || form.display_name) && (
              <div className="space-y-1.5">
                <Label className="text-sm">Name clients know it by</Label>
                <Input value={form.display_name || ""} onChange={set("display_name")}
                  placeholder={picked?.kind === "bank" ? "e.g. Stanbic Bank" : "e.g. Hormuud Sahal"} />
              </div>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label className="text-sm">Type</Label>
                <select className={selectCls} value={form.account_type || "merchant"} onChange={set("account_type")}>
                  {ACCOUNT_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
              </div>
              <div className="space-y-1.5">
                <Label className="text-sm">{typeLabel}</Label>
                <Input autoFocus value={form.account_number || ""} onChange={set("account_number")} placeholder="e.g. 123456" />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label className="text-sm">Account name <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input value={form.account_name || ""} onChange={set("account_name")} placeholder="The name payers see, e.g. your registered business name" />
            </div>

            <div className="flex items-center justify-between gap-4 rounded-lg border border-border px-4 py-3">
              <div>
                <p className="text-sm font-medium text-foreground">Use in client reminders</p>
                <p className="text-xs text-muted-foreground">Quoted in reminder SMS and emails as the main way to pay.</p>
              </div>
              <Switch checked={!!form.is_primary} onCheckedChange={set("is_primary")} />
            </div>

            {preview && form.is_primary && (
              <div className="rounded-lg border border-dashed border-border px-4 py-3">
                <p className="text-[11px] font-semibold capitalize tracking-wide text-muted-foreground">Clients will read</p>
                <p className="mt-1 text-sm text-foreground">“…{preview}{form.account_type === "paybill" ? " Account: <their ID number>." : ""}”</p>
              </div>
            )}

            <p className="flex items-start gap-2 text-xs text-muted-foreground">
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              Payments on this account aren't fetched automatically yet. Record them on the loan or upload a statement.
            </p>
            {error && <p className="text-sm text-red-600">{error}</p>}
          </div>
        )}

        {/* Footer */}
        <div className="flex items-center justify-between gap-2 border-t border-border bg-muted/30 px-6 py-3">
          <div>
            {existing && (
              <Button variant="ghost" size="sm" className="text-red-600 hover:text-red-700" onClick={remove} disabled={saving}>
                <Trash2 className="mr-1 h-4 w-4" /> Remove
              </Button>
            )}
            {!existing && picked && (
              <Button variant="ghost" size="sm" onClick={() => setPicked(null)} disabled={saving}>
                <ChevronLeft className="mr-1 h-4 w-4" /> All providers
              </Button>
            )}
          </div>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={onClose} disabled={saving}>Cancel</Button>
            {!choosing && (
              <Button size="sm" onClick={save} disabled={saving || !form.account_number}>
                <CircleCheck className="mr-1 h-4 w-4" /> {saving ? "Saving…" : existing ? "Save" : "Add provider"}
              </Button>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
