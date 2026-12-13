import { useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ChevronRight,
  CreditCard,
  Clock,
  CheckCircle2,
  AlertCircle,
  Loader2,
} from "lucide-react";
import MemberPortalService from "@/services/api/MemberPortalService";
import { useCurrency } from "@/hooks/useCurrency";

// ── Status config — keyed to Django loan_status values ───────────────────────
const statusConfig = {
  Approved:   { label: "Active",  className: "bg-emerald-50 text-emerald-700 border-emerald-200", icon: Clock },
  Disbursed:  { label: "Active",  className: "bg-emerald-50 text-emerald-700 border-emerald-200", icon: Clock },
  Disbursing: { label: "Active",  className: "bg-emerald-50 text-emerald-700 border-emerald-200", icon: Clock },
  Closed:     { label: "Closed",  className: "bg-muted text-muted-foreground border-border",      icon: CheckCircle2 },
  Defaulted:  { label: "Overdue", className: "bg-red-50 text-red-700 border-red-200",             icon: AlertCircle },
  Written_Off: { label: "Overdue", className: "bg-red-50 text-red-700 border-red-200",            icon: AlertCircle },
  Pending:    { label: "Pending", className: "bg-amber-50 text-amber-700 border-amber-200",       icon: Clock },
};

const isActive = (s) => ["Approved", "Disbursed", "Disbursing"].includes(s);
const isClosed = (s) => s === "Closed";

const Skeleton = ({ className }) => (
  <div className={`bg-muted rounded animate-pulse ${className}`} />
);

export default function MemberLoansPage() {
  const { fmt, sym } = useCurrency();
  const [loans, setLoans]     = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError]     = useState(null);
  const [tab, setTab]         = useState("all");

  useEffect(() => {
    (async () => {
      try {
        const data = await MemberPortalService.listMyLoans();
        setLoans(Array.isArray(data) ? data : []);
      } catch {
        setError("Unable to load loans. Please try again.");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  // Derived summary values
  const activeLoans    = loans.filter((l) => isActive(l.status));
  const totalBalance   = activeLoans.reduce((s, l) => s + Number(l.balance ?? 0), 0);
  const totalRepayment = activeLoans.reduce((s, l) => s + Number(l.monthly_payment ?? 0), 0);

  const filtered =
    tab === "active" ? loans.filter((l) => isActive(l.status)) :
    tab === "closed" ? loans.filter((l) => isClosed(l.status)) :
    loans;

  if (loading) {
    return (
      <div className="min-h-screen bg-background p-6 md:p-10">
        <div className="max-w-6xl mx-auto space-y-6">
          <div className="space-y-2 pb-5 border-b border-border">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="h-7 w-40" />
          </div>
          <div className="grid grid-cols-3 gap-4">
            {[...Array(3)].map((_, i) => (
              <Card key={i} className="border-border bg-card shadow-sm">
                <CardContent className="p-5 space-y-2">
                  <Skeleton className="h-3 w-24" />
                  <Skeleton className="h-7 w-32" />
                </CardContent>
              </Card>
            ))}
          </div>
          <div className="flex justify-center py-16">
            <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
          </div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="text-center space-y-4">
          <p className="text-muted-foreground font-medium">{error}</p>
          <Button
            onClick={() => window.location.reload()}
            className="bg-brand-primary text-white hover:bg-brand-primary/90"
          >
            Retry
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="max-w-6xl mx-auto space-y-6">

        {/* Header */}
        <div className="border-b border-border pb-5">
          <p className="text-xs font-semibold uppercase tracking-widest text-brand-primary mb-1">
            Client Portal
          </p>
          <h1
            className="text-2xl font-bold text-foreground"
            style={{ fontFamily: "'Playfair Display', Georgia, serif" }}
          >
            My Loans
          </h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Track your loan accounts and repayments
          </p>
        </div>

        {/* Summary */}
        <div className="grid grid-cols-3 gap-4">
          {[
            { label: "Outstanding Balance",  value: fmt(totalBalance),   color: "#b45309" },
            { label: "Monthly Repayment",    value: fmt(totalRepayment), color: "var(--brand-primary)" },
            { label: "Active Loans",         value: activeLoans.length,                       color: "#1e40af" },
          ].map((item) => (
            <Card key={item.label} className="border-border bg-card shadow-sm">
              <CardContent className="p-5">
                <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">
                  {item.label}
                </p>
                <p
                  className="text-2xl font-bold"
                  style={{ color: item.color, fontFamily: "'Playfair Display', Georgia, serif" }}
                >
                  {item.value}
                </p>
              </CardContent>
            </Card>
          ))}
        </div>

        {/* Tabs */}
        <div className="flex items-center gap-1 bg-muted rounded-lg p-1 w-fit">
          {["all", "active", "closed"].map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-4 py-1.5 rounded-md text-sm font-medium capitalize transition-all ${
                tab === t
                  ? "bg-card text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {t}
            </button>
          ))}
        </div>

        {/* Empty state */}
        {filtered.length === 0 ? (
          <div className="flex flex-col items-center py-20 text-center">
            <CreditCard className="h-12 w-12 text-muted-foreground/40 mb-3" />
            <p className="text-sm font-medium text-muted-foreground">No loans found</p>
            <p className="text-xs text-muted-foreground mt-1">
              {tab !== "all"
                ? `No ${tab} loans on your account`
                : "You have no loan history yet"}
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            {filtered.map((loan) => {
              const status   = statusConfig[loan.status] ?? statusConfig.Pending;
              const active   = isActive(loan.status);
              const closed   = isClosed(loan.status);
              const principal = Number(loan.loan_amount ?? 0);
              const balance   = Number(loan.balance ?? 0);
              const progress  = principal > 0
                ? Math.round(((principal - balance) / principal) * 100)
                : 0;

              return (
                <Card
                  key={loan.id}
                  className="border-border bg-card shadow-sm"
                >
                  <CardContent className="p-6">
                    {/* Card header row */}
                    <div className="flex items-start justify-between mb-4">
                      <div className="flex items-center gap-3">
                        <CreditCard className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                        <div>
                          <h3 className="font-semibold text-foreground">
                            {loan.loan_product_name ?? "Loan"}
                          </h3>
                          <p className="text-xs font-mono text-muted-foreground">
                            {loan.application_ref}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge
                          variant="outline"
                          className={`gap-1 font-medium text-xs ${status.className}`}
                        >
                          <status.icon className="h-3 w-3" />
                          {status.label}
                        </Badge>
                        <ChevronRight className="h-4 w-4 text-muted-foreground" />
                      </div>
                    </div>

                    {/* Figures */}
                    <div className="grid grid-cols-4 gap-4 mb-4">
                      <div>
                        <p className="text-xs text-muted-foreground mb-1">Principal</p>
                        <p className="text-sm font-semibold text-foreground font-mono">
                          {fmt(principal)}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs text-muted-foreground mb-1">Balance</p>
                        <p className="text-sm font-semibold text-foreground font-mono">
                          {fmt(balance)}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs text-muted-foreground mb-1">Monthly</p>
                        <p className="text-sm font-semibold text-foreground font-mono">
                          {fmt(loan.monthly_payment)}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs text-muted-foreground mb-1">Rate</p>
                        <p className="text-sm font-semibold text-foreground">
                          {loan.interest_rate}% p.a.
                        </p>
                      </div>
                    </div>

                    {/* Active: progress bar */}
                    {active && (
                      <>
                        <div className="flex items-center justify-between text-xs text-muted-foreground mb-1.5">
                          <span>Repayment progress</span>
                          <span className="font-semibold">{progress}%</span>
                        </div>
                        <div className="h-1.5 bg-muted rounded-full overflow-hidden">
                          <div
                            className="h-full bg-brand-primary rounded-full"
                            style={{ width: `${progress}%` }}
                          />
                        </div>
                        <div className="flex items-center justify-between mt-3 text-xs text-muted-foreground">
                          <span>
                            Applied{" "}
                            {new Date(loan.created_at).toLocaleDateString("en-KE", {
                              day: "numeric", month: "short", year: "numeric",
                            })}
                          </span>
                          {loan.next_due && (
                            <span className="text-amber-700 font-medium">
                              Next due:{" "}
                              {new Date(loan.next_due).toLocaleDateString("en-KE", {
                                day: "numeric", month: "short", year: "numeric",
                              })}
                            </span>
                          )}
                        </div>
                      </>
                    )}

                    {/* Closed: fully repaid */}
                    {closed && (
                      <div className="flex items-center gap-2 mt-2">
                        <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                        <span className="text-sm text-emerald-700 font-medium">
                          Fully repaid
                        </span>
                        <span className="text-muted-foreground text-xs">
                          · Applied{" "}
                          {new Date(loan.created_at).toLocaleDateString("en-KE", {
                            day: "numeric", month: "short", year: "numeric",
                          })}
                        </span>
                      </div>
                    )}
                  </CardContent>
                </Card>
              );
            })}
          </div>
        )}

      </div>
    </div>
  );
}