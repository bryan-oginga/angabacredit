import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { DocumentThumb, isPhoto } from "@/components/collateral/CollateralPhotos";

/* What secures the loan, on the approval screen: each item's value and photos. */
export default function ApprovalCollateral({ loanId, fmt }) {
  const [items, setItems] = useState(null);
  const [docs, setDocs] = useState([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    LoanService.listLoanCollateral(loanId).then(setItems).catch(() => setFailed(true));
    LoanService.listDocuments("loan", loanId).then(setDocs).catch(() => {});
  }, [loanId]);

  if (failed) return <p className="text-xs text-destructive">Couldn't load the collateral. Check the Collateral tab before approving.</p>;
  if (items === null) return <p className="text-xs text-muted-foreground">Loading collateral…</p>;
  if (items.length === 0) return <p className="text-xs text-muted-foreground">No collateral recorded on this loan.</p>;

  return (
    <div className="space-y-2">
      <p className="text-[10px] font-bold uppercase tracking-widest text-muted-foreground">Collateral</p>
      {items.map((c) => {
        const photos = docs.filter((d) => d.collateral === c.id && isPhoto(d));
        return (
          <div key={c.id} className="space-y-2 rounded-xl border border-border px-4 py-2.5 text-sm">
            <div className="flex justify-between gap-3">
              <span className="font-semibold text-foreground">{c.name}</span>
              <span className="tabular-nums text-foreground">{c.valuation != null ? fmt(c.valuation) : "Not valued"}</span>
            </div>
            {c.forced_sale_value != null && (
              <p className="text-xs text-muted-foreground">Forced-sale value {fmt(c.forced_sale_value)}</p>
            )}
            {photos.length > 0
              ? <div className="flex flex-wrap gap-2">{photos.map((d) => <DocumentThumb key={d.id} doc={d} />)}</div>
              : <p className="text-xs text-muted-foreground">No photos</p>}
          </div>
        );
      })}
    </div>
  );
}
