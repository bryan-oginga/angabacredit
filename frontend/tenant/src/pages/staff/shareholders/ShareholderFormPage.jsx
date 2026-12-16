// Add or edit a shareholder: who they are, how often they're paid and where.
import React, { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ArrowLeft, Loader2, UserPlus } from "lucide-react";
import ShareholderService from "@/services/api/ShareholderService";
import {
  ErrorLine, FREQ_HINT, Loading, PageHeader, brandButton, errText, selectClass, today, useMoney,
} from "@/components/shareholders/ShareParts";

const BLANK = {
  kind: "individual", name: "", contact_person: "", phone: "", email: "", id_number: "", tin: "", address: "",
  joined_on: today(), payout_frequency: "", next_payout_date: "", payment_method: "bank", bank_name: "",
  bank_branch: "", bank_account_name: "", bank_account_no: "", mobile_money_phone: "", notes: "",
  initial_shares: "", price_per_share: "", method: "bank", certificate_no: "",
};

function F({ label, optional, children, className = "" }) {
  return (
    <div className={`space-y-1.5 ${className}`}>
      <Label>{label} {optional && <span className="font-normal text-muted-foreground">(optional)</span>}</Label>
      {children}
    </div>
  );
}

export default function ShareholderFormPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const money = useMoney();
  const [form, setForm] = useState(id ? null : BLANK);
  const [options, setOptions] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    ShareholderService.options().then((o) => {
      setOptions(o);
      if (!id) setForm((f) => ({ ...f, payout_frequency: o.settings.default_frequency, price_per_share: o.settings.par_value }));
    }).catch((err) => setError(errText(err)));
    if (id) ShareholderService.holder(id).then((h) => setForm({ ...BLANK, ...h })).catch((err) => setError(errText(err)));
  }, [id]);

  if (!form || !options) return error ? <div className="p-6"><ErrorLine>{error}</ErrorLine></div> : <Loading />;
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const company = form.kind === "company";

  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError(null);
    const body = { ...form };
    if (!body.next_payout_date) delete body.next_payout_date;
    try {
      const h = id ? await ShareholderService.updateHolder(id, body) : await ShareholderService.addHolder(body);
      navigate(`/shareholders/${h.id}`);
    } catch (err) { setError(errText(err, "Couldn't save.")); setBusy(false); }
  };

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <form onSubmit={submit} className="mx-auto max-w-3xl space-y-5">
        <Link to={id ? `/shareholders/${id}` : "/shareholders"} className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-brand-primary">
          <ArrowLeft className="h-3.5 w-3.5" />{id ? form.name : "Shareholders"}
        </Link>
        <PageHeader icon={UserPlus} title={id ? `Edit ${form.name}` : "Add a shareholder"}
                    subtitle={id ? form.holder_no : `Gets number ${options.next_number}`} />

        <Card className="border-border shadow-sm"><CardContent className="grid gap-3 pt-5 sm:grid-cols-2">
          <F label="Shareholder is">
            <select className={selectClass} value={form.kind} onChange={set("kind")}>
              {options.kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
            </select>
          </F>
          <F label={company ? "Registered name" : "Full name"}><Input value={form.name} onChange={set("name")} required maxLength={200} /></F>
          {company && <F label="Contact person" optional><Input value={form.contact_person} onChange={set("contact_person")} /></F>}
          <F label="Phone" optional><Input value={form.phone} onChange={set("phone")} placeholder="+2567…" /></F>
          <F label="Email" optional><Input type="email" value={form.email} onChange={set("email")} /></F>
          <F label={company ? "Registration number" : "National ID / passport"} optional><Input value={form.id_number} onChange={set("id_number")} /></F>
          <F label="TIN" optional><Input value={form.tin} onChange={set("tin")} /></F>
          <F label="Address" optional className="sm:col-span-2"><Input value={form.address} onChange={set("address")} /></F>
          <F label="Shareholder since"><Input type="date" value={form.joined_on} onChange={set("joined_on")} required /></F>
        </CardContent></Card>

        {!id && (
          <Card className="border-border shadow-sm"><CardContent className="space-y-3 pt-5">
            <div><h2 className="text-sm font-semibold">Shares on joining</h2>
              <p className="text-xs text-muted-foreground">Leave at 0 to add shares later (issue, or transfer from another owner).
                {options.settings.min_purchase > 1 && ` The minimum purchase is ${options.settings.min_purchase.toLocaleString()} shares.`}</p></div>
            <div className="grid gap-3 sm:grid-cols-3">
              <F label="Shares"><Input type="number" min="0" step="1" value={form.initial_shares} onChange={set("initial_shares")} /></F>
              <F label="Price per share"><Input type="number" min="0" step="0.01" value={form.price_per_share} onChange={set("price_per_share")} /></F>
              <F label="Paid into">
                <select className={selectClass} value={form.method} onChange={set("method")}>
                  {options.methods.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
                </select>
              </F>
              <F label="Certificate no." optional><Input value={form.certificate_no} onChange={set("certificate_no")} /></F>
            </div>
            {Number(form.initial_shares) > 0 && (
              <p className="text-sm">They pay <b>{money(Number(form.initial_shares) * Number(form.price_per_share || 0))}</b> for {Number(form.initial_shares).toLocaleString()} shares.</p>
            )}
          </CardContent></Card>
        )}

        <Card className="border-border shadow-sm"><CardContent className="space-y-3 pt-5">
          <div><h2 className="text-sm font-semibold">Dividends</h2>
            <p className="text-xs text-muted-foreground">How often they want what they're owed paid out, and where to send it.</p></div>
          <div className="grid gap-3 sm:grid-cols-2">
            <F label="Paid">
              <select className={selectClass} value={form.payout_frequency} onChange={set("payout_frequency")}>
                {options.frequencies.map((f) => <option key={f.value} value={f.value}>{f.label} ({FREQ_HINT[f.value]})</option>)}
              </select>
            </F>
            <F label="Next payout date" optional>
              <Input type="date" value={form.next_payout_date || ""} onChange={set("next_payout_date")} />
            </F>
            <F label="Pay by">
              <select className={selectClass} value={form.payment_method} onChange={set("payment_method")}>
                {options.methods.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
              </select>
            </F>
            {form.payment_method === "bank" && <>
              <F label="Bank"><Input value={form.bank_name} onChange={set("bank_name")} /></F>
              <F label="Branch" optional><Input value={form.bank_branch} onChange={set("bank_branch")} /></F>
              <F label="Account name" optional><Input value={form.bank_account_name} onChange={set("bank_account_name")} /></F>
              <F label="Account number"><Input value={form.bank_account_no} onChange={set("bank_account_no")} /></F>
            </>}
            {["mobile_money", "airtel"].includes(form.payment_method) && (
              <F label="Mobile money number"><Input value={form.mobile_money_phone} onChange={set("mobile_money_phone")} placeholder={form.phone || "+2567…"} /></F>
            )}
          </div>
          {!id && !form.next_payout_date && <p className="text-[11px] text-muted-foreground">Left empty, the first payout is one period from today.</p>}
        </CardContent></Card>

        <Card className="border-border shadow-sm"><CardContent className="pt-5">
          <F label="Notes" optional><Textarea rows={3} value={form.notes} onChange={set("notes")} /></F>
        </CardContent></Card>

        <ErrorLine>{error}</ErrorLine>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={() => navigate(-1)}>Cancel</Button>
          <Button type="submit" disabled={busy} className={brandButton}>{busy && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}{id ? "Save" : "Add shareholder"}</Button>
        </div>
      </form>
    </div>
  );
}
