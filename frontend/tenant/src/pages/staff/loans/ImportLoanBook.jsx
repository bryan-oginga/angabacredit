import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { ArrowRight, CalendarClock, CreditCard, FileText, HandCoins, Users } from "lucide-react";
import BulkUploadMembersDialog from "@/pages/staff/members/BulkUploadMembersDialog";
import LoanImportDialog from "./LoanImportDialog";
import LoandiskMigrationDialog from "./LoandiskMigrationDialog";
import BulkDocumentsDialog from "./BulkDocumentsDialog";

const STEPS = [
  {
    key: "members", icon: Users, title: "Borrowers",
    body: "Import every borrower first — loans are matched to them by phone, membership number or ID number.",
  },
  {
    key: "loans", icon: CreditCard, title: "Loans",
    body: "Open, fully paid and pending loans. Fully paid loans come in closed; their payment history stays in the old system.",
  },
  {
    key: "schedules", icon: CalendarClock, title: "Repayment schedules", optional: true,
    body: "The exact installments from your old system. Skip this to keep the evenly split schedule created with each loan.",
  },
  {
    key: "repayments", icon: HandCoins, title: "Repayments",
    body: "Payments received on open loans. Balances, arrears and closures update exactly like payments recorded here.",
  },
];

/* Admin-only migration wizard: borrowers → loans → schedules → repayments. */
export default function ImportLoanBook() {
  const navigate = useNavigate();
  const [openKind, setOpenKind] = useState(null);
  const [done, setDone] = useState({});

  const markDone = (kind, count) => setDone((d) => ({ ...d, [kind]: (d[kind] || 0) + count }));

  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="space-y-1.5">
          <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
            Import Loan Book
          </h1>
          <p className="text-sm text-muted-foreground">
            Import loans from another system.
          </p>
        </div>

        <div className="flex flex-col gap-3 rounded-xl border border-brand-primary/30 bg-brand-primary/5 p-4 sm:flex-row sm:items-center">
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold">Moving from another system?</p>
            <p className="text-xs text-muted-foreground">
              Upload your old system's exports as downloaded — everything in one step, with full repayment history and a
              reconciliation report against its own figures.
            </p>
          </div>
          <Button size="sm" className="gap-1.5 shrink-0" onClick={() => setOpenKind("loandisk")}>
            Start <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>

        <p className="text-xs font-medium capitalize tracking-wide text-muted-foreground">Or import step by step</p>
        <ol className="space-y-3">
          {STEPS.map((step, i) => {
            const Icon = step.icon;
            return (
              <li key={step.key} className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4 sm:flex-row sm:items-center">
                <Icon className="h-6 w-6 shrink-0 text-brand-primary dark:text-brand-secondary" />
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-semibold">
                    {i + 1}. {step.title}
                    {step.optional && <span className="ml-2 text-xs font-normal text-muted-foreground">optional</span>}
                    {done[step.key] > 0 && (
                      <span className="ml-2 text-xs font-normal text-emerald-600">{done[step.key]} imported</span>
                    )}
                  </p>
                  <p className="text-xs text-muted-foreground">{step.body}</p>
                </div>
                <Button variant="outline" size="sm" className="gap-1.5 shrink-0" onClick={() => setOpenKind(step.key)}>
                  Upload <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </li>
            );
          })}
        </ol>

        <div className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4 sm:flex-row sm:items-center">
          <FileText className="h-6 w-6 shrink-0 text-brand-primary dark:text-brand-secondary" />
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold">Documents <span className="ml-2 text-xs font-normal text-muted-foreground">optional, after the loans</span></p>
            <p className="text-xs text-muted-foreground">Logbook scans, title deeds, IDs — matched to loans and clients by file or folder name.</p>
          </div>
          <Button variant="outline" size="sm" className="gap-1.5 shrink-0" onClick={() => setOpenKind("documents")}>
            Upload <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>

        <div className="rounded-lg border border-border bg-muted/40 p-4 text-xs text-muted-foreground space-y-1">
          <p><span className="font-medium text-foreground">Before you start:</span> create your loan products (names should match the old system's), branches and staff accounts.</p>
          <p><span className="font-medium text-foreground">Afterwards:</span> compare the Loan Book report's outstanding totals against your old system's before switching over.</p>
        </div>

        <Button variant="ghost" onClick={() => navigate("/loan-applications")}>Go to Loans</Button>
      </div>

      <BulkUploadMembersDialog
        open={openKind === "members"}
        onOpenChange={(v) => !v && setOpenKind(null)}
        onImported={(count) => markDone("members", count)}
      />
      <LoandiskMigrationDialog
        open={openKind === "loandisk"}
        onOpenChange={(v) => !v && setOpenKind(null)}
        onImported={(summary) => {
          if (summary?.borrowers) markDone("members", summary.borrowers);
          if (summary?.loans) markDone("loans", summary.loans);
        }}
      />
      <BulkDocumentsDialog open={openKind === "documents"} onOpenChange={(v) => !v && setOpenKind(null)} />
      {openKind && !["members", "loandisk", "documents"].includes(openKind) && (
        <LoanImportDialog
          kind={openKind}
          open
          onOpenChange={(v) => !v && setOpenKind(null)}
          onImported={markDone}
        />
      )}
    </div>
  );
}
