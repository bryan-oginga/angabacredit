import { useEffect, useState } from "react";
import { useAuth } from "@/hooks/auth/useAuth";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  TrendingUp,
  ArrowUpRight,
  ArrowDownRight,
  CreditCard,
  ChevronRight,
  Calendar,
  ShieldCheck,
  Loader2,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import MemberPortalService from "@/services/api/MemberPortalService";
import { useCurrency } from "@/hooks/useCurrency";

// ── Dynamic greeting ──────────────────────────────────────────────────────────
const getGreeting = () => {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
};

// ── Credit score arc (0–100) ──────────────────────────────────────────────────
const CreditScoreArc = ({ score, max = 100 }) => {
  const pct = Math.min(Math.max(score / max, 0), 1);
  const circumference = Math.PI * 54;
  const offset = circumference * (1 - pct);
  const color = score >= 70 ? "var(--brand-primary)" : score >= 50 ? "#d97706" : "#dc2626";
  const label = score >= 70 ? "Excellent" : score >= 50 ? "Fair" : "Poor";

  return (
    <div className="flex flex-col items-center">
      <svg width="140" height="80" viewBox="0 0 140 80">
        <path d="M 10 76 A 60 60 0 0 1 130 76" fill="none" stroke="hsl(var(--border))" strokeWidth="10" strokeLinecap="round" />
        <path
          d="M 10 76 A 60 60 0 0 1 130 76"
          fill="none"
          stroke={color}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          style={{ transition: "stroke-dashoffset 1.2s ease" }}
        />
        <text
          x="70" y="68"
          textAnchor="middle"
          fontSize="22"
          fontWeight="800"
          fill="hsl(var(--foreground))"
          fontFamily="inherit"
        >
          {score}
        </text>
      </svg>
      <p className="text-xs font-bold uppercase tracking-widest mt-1" style={{ color }}>{label}</p>
      <p className="text-xs text-muted-foreground mt-0.5">out of {max}</p>
    </div>
  );
};

// ── Pulse skeleton ────────────────────────────────────────────────────────────
const Skeleton = ({ className }) => (
  <div className={`bg-muted rounded animate-pulse ${className}`} />
);

// ── Page ──────────────────────────────────────────────────────────────────────
export default function MemberDashboardPage() {
  const { fmt, sym } = useCurrency();
  const { user } = useAuth();
  const navigate = useNavigate();

  const [data, setData] = useState(null);
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    (async () => {
      try {
        const [snapshot, recent] = await Promise.all([
          MemberPortalService.getDashboard(),
          // MemberPortalService.getRecentTransactions(5),
        ]);
        setData(snapshot);
        // setTransactions(Array.isArray(recent) ? recent : []);
      } catch {
        setError("Unable to load your dashboard. Please try again.");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  // ── Loading ──
  if (loading) {
    return (
      <div className="min-h-screen bg-background p-6 md:p-10">
        <div className="max-w-6xl mx-auto space-y-6">
          <div className="space-y-2">
            <Skeleton className="h-3 w-28" />
            <Skeleton className="h-7 w-56" />
          </div>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            {[...Array(4)].map((_, i) => (
              <Card key={i} className="border-border bg-card shadow-sm">
                <CardContent className="p-5 space-y-3">
                  <Skeleton className="h-3 w-20" />
                  <Skeleton className="h-6 w-28" />
                  <Skeleton className="h-3 w-16" />
                </CardContent>
              </Card>
            ))}
          </div>
          <div className="flex items-center justify-center py-16">
            <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
          </div>
        </div>
      </div>
    );
  }

  // ── Error ──
  if (error) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="text-center space-y-4">
          <p className="text-muted-foreground font-medium">{error}</p>
          <Button onClick={() => window.location.reload()} className="bg-brand-primary text-white hover:bg-brand-primary/90">
            Retry
          </Button>
        </div>
      </div>
    );
  }

  const score = data.credit_score ?? 0;
  const scoreMax = data.credit_max ?? 100;

  const kpiCards = [
    {
      label: "Loan Balance",
      value: fmt(data.loan_balance ?? 0),
      sub: `${data.active_loans ?? 0} active loan${data.active_loans !== 1 ? "s" : ""}`,
      icon: CreditCard,
    },
    {
      label: "Loan Limit",
      value: fmt(data.loan_limit ?? 0),
      sub: "Available credit",
      icon: TrendingUp,
    },
  ];

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="max-w-6xl mx-auto space-y-6">

        {/* Header */}
        <div className="flex items-start justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-brand-primary dark:text-brand-secondary mb-1">
              Client Portal
            </p>
            <h1 className="text-[1.6rem] font-bold text-foreground leading-tight">
              {getGreeting()}, {user?.first_name || "Client"}.
            </h1>
            <p className="text-sm text-muted-foreground mt-1">
              Here's an overview of your account.
            </p>
          </div>
          <Badge className="bg-brand-primary/10 text-brand-primary border-brand-primary/20 font-semibold">
            <ShieldCheck className="h-3 w-3 mr-1" /> Active
          </Badge>
        </div>

        {/* KPI Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {kpiCards.map((item) => (
            <Card key={item.label} className="border-border bg-card shadow-sm">
              <CardContent className="p-5">
                <div className="flex items-start justify-between mb-3">
                  <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                    {item.label}
                  </p>
                  <item.icon className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                </div>
                <p className="text-xl font-bold text-foreground">
                  {item.value}
                </p>
                <p className="text-xs text-muted-foreground mt-1">{item.sub}</p>
              </CardContent>
            </Card>
          ))}
        </div>

        {/* Middle row */}
        <div className="grid lg:grid-cols-3 gap-6">

          {/* Credit Score */}
          <Card className="border-border bg-card h-fit shadow-sm">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-semibold text-muted-foreground">Credit Score</CardTitle>
            </CardHeader>
            <CardContent className="pt-0 flex flex-col items-center pb-5">
              <CreditScoreArc score={score} max={scoreMax} />
              <Separator className="my-4 w-full" />
              <div className="w-full space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Loan Eligibility</span>
                  <span className="font-semibold text-brand-primary">
                    {score >= 70 ? "High" : score >= 50 ? "Medium" : "Low"}
                  </span>
                </div>
               
              </div>
            </CardContent>
          </Card>

          {/* Upcoming Payment */}
          <Card className={`h-fit shadow-sm ${data.upcoming_payment ? "border-0 bg-brand-primary text-white" : "border-border bg-card"}`}>
            <CardContent className="p-6">
              {data.upcoming_payment ? (
                <div className="flex flex-col gap-6">
                  <div>
                    <div className="flex items-center gap-2 mb-4">
                      <Calendar className="h-4 w-4 text-white/50" />
                      <p className="text-xs font-semibold uppercase tracking-widest text-white/50">
                        Upcoming Payment
                      </p>
                    </div>
                    <p className="text-4xl font-bold mb-2">
                      {fmt(data.upcoming_payment.amount)}
                    </p>
                    <p className="text-white/70 text-sm">
                      Due{" "}
                      {new Date(data.upcoming_payment.due_date).toLocaleDateString("en-KE", {
                        day: "numeric",
                        month: "short",
                        year: "numeric",
                      })}
                    </p>
                    <p className="text-white/40 text-xs mt-1 font-mono">
                      {data.upcoming_payment.loan_ref}
                    </p>
                  </div>
                  <Button
                    onClick={() => navigate("/member/loans")}
                    className="w-full bg-white text-brand-primary hover:bg-white/90 font-semibold h-10"
                  >
                    View Loan Details
                  </Button>
                </div>
              ) : (
                <div className="flex flex-col items-center justify-center py-8 text-center">
                  <Calendar className="h-8 w-8 text-brand-primary dark:text-brand-secondary mb-3" />
                  <p className="text-foreground text-sm font-medium">No upcoming payments</p>
                  <p className="text-muted-foreground text-xs mt-1">You're all caught up</p>
                  <Button
                    onClick={() => navigate("/member/apply")}
                    className="mt-4 bg-brand-primary hover:bg-brand-primary/90 text-white"
                  >
                    Apply for a loan
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Quick Actions */}
          <Card className="border-border bg-card h-fit shadow-sm">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-semibold text-muted-foreground">Quick Actions</CardTitle>
            </CardHeader>
            <CardContent className="pt-0 space-y-0.5 pb-1">
              {[
                { label: "Apply for a Loan", sub: "Submit a new application", path: "/member/apply" },
                { label: "My Loans", sub: "Active & closed loans", path: "/member/loans" },
                { label: "Statement", sub: "Download or print", path: "/member/statement" },
              ].map((item) => (
                <button
                  key={item.label}
                  onClick={() => navigate(item.path)}
                  className="w-full flex items-center justify-between p-3 rounded-lg hover:bg-accent transition-colors text-left group"
                >
                  <div>
                    <p className="text-sm font-semibold text-foreground">{item.label}</p>
                    <p className="text-xs text-muted-foreground">{item.sub}</p>
                  </div>
                  <ChevronRight className="h-4 w-4 text-muted-foreground/60 group-hover:text-brand-primary transition-colors" />
                </button>
              ))}
            </CardContent>
          </Card>
        </div>

        {/* Recent Transactions */}
        <Card className="border-border bg-card shadow-sm">
          <CardHeader className="pb-3 flex flex-row items-center justify-between">
            <CardTitle className="text-base font-semibold text-foreground">
              Recent Transactions
            </CardTitle>
            <Button
              variant="ghost"
              size="sm"
              className="text-brand-primary text-xs"
              onClick={() => navigate("/member/statement")}
            >
              View all <ChevronRight className="h-3 w-3 ml-1" />
            </Button>
          </CardHeader>
      <CardContent className="p-0">
  {!(data?.recent_transactions?.length) ? (
    <div className="py-14 text-center text-sm text-muted-foreground">
      No recent transactions found.
    </div>
  ) : (
    <table className="w-full">
      <thead>
        <tr className="bg-brand-primary">
          <th className="text-left text-xs font-semibold text-white pl-6 py-3">Description</th>
          <th className="text-left text-xs font-semibold text-white py-3">Reference</th>
          <th className="text-left text-xs font-semibold text-white py-3">Date</th>
          <th className="text-right text-xs font-semibold text-white pr-6 py-3">Amount</th>
        </tr>
      </thead>
      <tbody>
        {data.recent_transactions?.map((tx, index) => (
          <tr key={index} className="border-b border-border hover:bg-accent/40 transition-colors">
            <td className="pl-6 py-3.5">
              <div className="flex items-center gap-3">
                {tx.type === "credit"
                  ? <ArrowDownRight className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  : <ArrowUpRight className="h-4 w-4 text-muted-foreground" />}
                <span className="text-sm font-medium text-foreground">{tx.description}</span>
              </div>
            </td>
            <td className="py-3.5 font-mono text-xs text-muted-foreground">{tx.reference}</td>
            <td className="py-3.5 text-sm text-muted-foreground">{tx.date}</td>
            <td className={`pr-6 py-3.5 text-right font-semibold text-sm font-mono ${tx.type === "credit" ? "text-brand-primary dark:text-brand-secondary" : "text-foreground"}`}>
              {tx.type === "credit" ? "+" : "-"}{fmt(tx.amount)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )}
</CardContent>

        </Card>

      </div>
    </div>
  );
}