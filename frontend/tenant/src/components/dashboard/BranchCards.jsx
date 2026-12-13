/**
 * "Branches this month" strip for the business-admin dashboard, shown only
 * while viewing All Branches. One card per branch from the Branch
 * Performance report (same numbers as Reports → Branch Performance);
 * clicking a card switches the whole app to that branch. Collapsed by
 * default (the dashboard already has two rows of cards); the admin's
 * open/closed choice is remembered, and figures load only when opened.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import ReportService from "@/services/api/ReportService";
import { useBranchFilter } from "@/contexts/branchFilter/BranchFilterContext";
import { ALL_BRANCHES } from "@/services/storage/branchFilter";
import { useCurrency } from "@/hooks/useCurrency";
import { Card, CardContent } from "@/components/ui/card";
import { Building2, ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

const iso = (d) => d.toLocaleDateString("en-CA");
const OPEN_KEY = "dashboard.branchCards.open";

export default function BranchCards() {
  const { branches, activeBranchId, setActiveBranchId, canSwitch } = useBranchFilter();
  const { fmt } = useCurrency();
  const [rows, setRows] = useState(null);
  const [open, setOpen] = useState(() => localStorage.getItem(OPEN_KEY) === "1");
  const show = canSwitch && activeBranchId === ALL_BRANCHES && branches.length > 1;

  const toggle = () => {
    setOpen((o) => {
      localStorage.setItem(OPEN_KEY, o ? "0" : "1");
      return !o;
    });
  };

  useEffect(() => {
    if (!show || !open || rows) return;
    const today = new Date();
    ReportService.getReportPack("branches", {
      start_date: iso(new Date(today.getFullYear(), today.getMonth(), 1)),
      end_date: iso(today),
    })
      .then((data) => setRows(data.rows || []))
      .catch(() => setRows([]));
  }, [show, open, rows]);

  if (!show || (rows && !rows.length)) return null;

  // Report rows carry the display name ("X (Main)"); match back to branch ids for switching.
  const idFor = (label) => branches.find((b) => label === b.name || label.startsWith(`${b.name} (`))?.id;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <button type="button" onClick={toggle} aria-expanded={open}
          className="flex items-center gap-1.5 text-sm font-semibold text-foreground hover:text-brand-primary">
          <ChevronDown className={cn("h-4 w-4 transition-transform", !open && "-rotate-90")} />
          Branches this month
          <span className="font-normal text-muted-foreground">({branches.length})</span>
        </button>
        <Link to="/reports/pack/branches" className="text-xs text-brand-primary hover:underline">Compare in detail →</Link>
      </div>
      {open && rows && <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {rows.map((r) => {
          const par = Number(r.par30_pct || 0);
          const id = idFor(r.branch);
          return (
            <button key={r.branch} type="button" disabled={!id} onClick={() => id && setActiveBranchId(id)}
              className="text-left" title={id ? `Switch to ${r.branch}` : undefined}>
              <Card className="border-border h-full transition-shadow hover:shadow-brand">
                <CardContent className="p-4 space-y-2">
                  <p className="flex items-center gap-1.5 text-sm font-semibold truncate">
                    <Building2 className="h-4 w-4 text-brand-primary shrink-0" /> {r.branch}
                  </p>
                  <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
                    <span className="text-muted-foreground">Collected</span>
                    <span className="text-right font-semibold tabular-nums">{fmt(r.collected)}</span>
                    <span className="text-muted-foreground">Outstanding</span>
                    <span className="text-right tabular-nums">{fmt(r.outstanding)}</span>
                    <span className="text-muted-foreground">Released</span>
                    <span className="text-right tabular-nums">{r.loans_released} · {fmt(r.principal)}</span>
                    <span className="text-muted-foreground">PAR30</span>
                    <span className={cn("text-right font-semibold tabular-nums",
                      par >= 10 ? "text-red-600" : par >= 5 ? "text-amber-600" : "text-emerald-600")}>
                      {par.toFixed(1)}%
                    </span>
                  </div>
                </CardContent>
              </Card>
            </button>
          );
        })}
      </div>}
    </div>
  );
}
