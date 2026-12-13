import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Loader2, ScrollText } from "lucide-react";

/* The clauses printed on this product's loan agreements. Blank uses the
   built-in default clauses (loans.services.agreement.DEFAULT_TERMS). */

/* Without a productId (the Add Loan Product wizard) the clauses go to
   onDraftChange and are sent with the create request. */
export default function AgreementTermsSection({ productId, draft, onDraftChange, onDirtyChange }) {
  const isDraft = !productId;
  const [terms, setTerms] = useState(isDraft ? draft ?? "" : null);
  const [saved, setSaved] = useState("");
  const [help, setHelp] = useState({ placeholders: {}, default_terms: "" });
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    if (!isDraft) {
      LoanService.getLoanProduct(productId)
        .then((p) => { setTerms(p.agreement_terms || ""); setSaved(p.agreement_terms || ""); })
        .catch(() => setTerms(""));
    }
    LoanService.getAgreementPlaceholders().then(setHelp).catch(() => {});
  }, [productId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (isDraft) onDraftChange?.(terms); }, [terms]); // eslint-disable-line react-hooks/exhaustive-deps

  // Unsaved clause edits (saved products only), so the page's main Save can warn.
  const isDirty = !isDraft && terms !== null && terms !== saved;
  useEffect(() => { onDirtyChange?.(isDirty); }, [isDirty]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    setSaving(true); setMessage(null);
    try {
      await LoanService.updateLoanProduct(productId, { agreement_terms: terms });
      setSaved(terms); setMessage({ ok: true, text: "Agreement clauses saved." });
    } catch (err) {
      const d = err?.response?.data;
      setMessage({ ok: false, text: d && typeof d === "object" ? Object.values(d).flat().join(" ") : "Could not save." });
    } finally { setSaving(false); }
  };

  const insert = (key) => setTerms((t) => `${t || ""}{${key}}`);

  return (
    <div className="rounded-2xl border border-border bg-card p-5 space-y-4">
      <div className="flex items-start gap-3">
        <ScrollText className="h-5 w-5 text-brand-primary/60 mt-0.5" />
        <div>
          <h3 className="text-sm font-semibold">Loan agreement clauses</h3>
          <p className="text-xs text-muted-foreground">
            Printed on every loan agreement for this product, below the loan details, schedule and collateral.
            Leave blank to use the standard clauses. Have your lawyer review the wording you use.
          </p>
        </div>
      </div>

      {terms === null ? <p className="text-xs text-muted-foreground">Loading…</p> : (
        <>
          <Textarea rows={12} value={terms} onChange={(e) => setTerms(e.target.value)}
            placeholder={help.default_terms || "1. ..."} className="font-mono text-xs" />
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(help.placeholders || {}).map(([k, label]) => (
              <button key={k} type="button" title={label} onClick={() => insert(k)}
                className="rounded-md border border-border bg-muted/50 px-2 py-0.5 text-[11px] font-mono text-muted-foreground hover:text-brand-primary">
                {`{${k}}`}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {!isDraft && (
              <Button size="sm" onClick={save} disabled={saving || terms === saved}>
                {saving && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}Save clauses
              </Button>
            )}
            {!terms && help.default_terms && (
              <Button size="sm" variant="outline" onClick={() => setTerms(help.default_terms)}>Start from the standard clauses</Button>
            )}
            {message && <span className={`text-xs ${message.ok ? "text-brand-primary" : "text-destructive"}`}>{message.text}</span>}
          </div>
        </>
      )}
    </div>
  );
}
