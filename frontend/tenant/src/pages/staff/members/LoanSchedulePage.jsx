import { useEffect, useState, useMemo } from "react";
import { useParams, useNavigate } from "react-router-dom";
import MemberService from "@/services/api/MemberService";
import LoanService from "@/services/api/LoanService";
import { useCurrency } from "@/hooks/useCurrency";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import LoanStatusPill from "@/components/loans/LoanStatusPill";
import { HEAD_ROW } from "@/pages/staff/reports/ReportUI";
import {
  Calendar,
  CheckCircle,
  XCircle,
  Loader2,
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Clock,
  TrendingUp,
  HandCoins,
  User,
  CreditCard,
  ChevronLeft,
  ChevronRight,
  Info,
  Send,
  MessageSquareWarning,
} from "lucide-react";
import { cn } from "@/lib/utils";

/* -------------------- HELPERS -------------------- */
const toNumber = (value) => {
  const n = Number(value);
  return Number.isFinite(n) ? n : 0;
};

const formatDate = (value) => {
  if (!value) return "—";
  return new Date(value).toLocaleDateString("en-KE", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
};

/* -------------------- COMPONENT -------------------- */
const LoanScheduleDetail = () => {
  const { fmt } = useCurrency();
  const { member_id, loan_id } = useParams();
  const navigate = useNavigate();

  const [schedules, setSchedules] = useState([]);
  const [loanInfo, setLoanInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [page, setPage] = useState(1);
  const [resendState, setResendState] = useState({}); // { [scheduleId]: { status: 'sending'|'success'|'error', message } }

  const perPage = 10;

  useEffect(() => {
    fetchLoanSchedule();
  }, [member_id, loan_id]);

  const fetchLoanSchedule = async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await MemberService.getLoanDetail(member_id, loan_id);
      setSchedules(res?.repayment_schedule ?? []);
      setLoanInfo(res);
    } catch (err) {
      console.error(err);
      setError("Failed to load loan schedule. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const handleResendReminder = async (scheduleId) => {
    setResendState((prev) => ({ ...prev, [scheduleId]: { status: "sending" } }));
    try {
      await LoanService.resendLoanReminder(member_id, loan_id, scheduleId);
      setResendState((prev) => ({
        ...prev,
        [scheduleId]: { status: "success", message: "Reminder sent" },
      }));
    } catch (err) {
      const message =
        err?.response?.data?.detail || "Failed to send reminder. Please try again.";
      setResendState((prev) => ({ ...prev, [scheduleId]: { status: "error", message } }));
    } finally {
      setTimeout(() => {
        setResendState((prev) => {
          const next = { ...prev };
          delete next[scheduleId];
          return next;
        });
      }, 6000);
    }
  };

  /* -------------------- DERIVED VALUES -------------------- */
  const totalInstallments = schedules.length;
  const paidInstallments = schedules.filter((s) => s.is_paid).length;

  const totalPaid = schedules.reduce(
    (sum, s) => sum + toNumber(s.amount_paid),
    0
  );

  const totalDue = schedules.reduce(
    (sum, s) => sum + toNumber(s.amount_due),
    0
  );

  const totalPenalty = schedules.reduce(
    (sum, s) => sum + toNumber(s.penalty_amount),
    0
  );

  const remaining = totalDue - totalPaid;
  const rowBalance = (s) => (s.outstanding_amount != null
    ? toNumber(s.outstanding_amount)
    : toNumber(s.amount_due) - toNumber(s.amount_paid));
  const totalBalance = schedules.reduce((sum, s) => sum + rowBalance(s), 0);
  const completionPercentage =
    totalInstallments > 0
      ? Math.round((paidInstallments / totalInstallments) * 100)
      : 0;

  // Pagination
  const totalPages = Math.max(1, Math.ceil(schedules.length / perPage));
  const visibleSchedules = useMemo(() => {
    const start = (page - 1) * perPage;
    return schedules.slice(start, start + perPage);
  }, [schedules, page]);

  // Check for overdue installments
  const overdueCount = schedules.filter((s) => {
    if (s.is_paid) return false;
    return new Date(s.due_date) < new Date();
  }).length;

  // Get status badge styling
  const getStatusBadge = (schedule) => {
    if (schedule.is_paid) {
      return { pill: "bg-brand-primary/10 text-brand-primary ring-brand-primary/25 dark:bg-brand-primary/30 dark:text-white", dot: "bg-brand-primary dark:bg-brand-secondary" };
    }
    const dueDate = new Date(schedule.due_date);
    const now = new Date();
    if (dueDate < now) {
      return { pill: "bg-red-50 text-red-700 ring-red-200 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-500/30", dot: "bg-red-500" };
    }
    return { pill: "bg-muted text-muted-foreground ring-border", dot: "bg-muted-foreground/50" };
  };

  const getStatusText = (schedule) => {
    if (schedule.is_paid) {
      return { text: "Paid", icon: CheckCircle };
    }
    const dueDate = new Date(schedule.due_date);
    const now = new Date();
    if (dueDate < now) {
      return { text: "Overdue", icon: AlertTriangle };
    }
    return { text: "Pending", icon: Clock };
  };

  /* -------------------- LOADING & ERROR STATES -------------------- */
  if (loading) {
    return (
      <div className="flex flex-col justify-center items-center min-h-screen bg-background">
        <Loader2 className="animate-spin h-8 w-8 text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading loan schedule...</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen bg-background p-6">
        <Alert variant="destructive" className="max-w-2xl mx-auto">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
        <div className="flex justify-center gap-3 mt-4">
          <Button
            onClick={fetchLoanSchedule}
            className="bg-brand-primary hover:bg-brand-primary/90"
          >
            Retry
          </Button>
          <Button
            variant="outline"
            onClick={() => navigate(`/members/${member_id}/detail`)}
          >
            Back to Client
          </Button>
        </div>
      </div>
    );
  }

  /* -------------------- UI -------------------- */
  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-6xl mx-auto space-y-6">
        {/* Header */}
        <div className="space-y-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigate(`/members/${member_id}/detail`)}
            className="h-8 -ml-2 mb-1 hover:bg-brand-primary/10 hover:text-brand-primary"
          >
            <ArrowLeft className="mr-1.5 h-4 w-4" />
            Back to Client Details
          </Button>
          <div className="flex items-start justify-between">
            <div className="space-y-1">
              <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
                Loan Repayment Schedule
              </h1>
              <p className="text-sm text-muted-foreground">
                Track installment payments and schedule details
              </p>
            </div>

            {loanInfo && (
              <div className="text-right">
                <p className="text-sm text-muted-foreground">Loan Reference</p>
                <p className="font-mono font-semibold text-brand-primary">
                  {loanInfo.application_ref || `LOAN-${loan_id}`}
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Alert for overdue payments */}
        {overdueCount > 0 && (
          <Alert className="border-brand-primary/30 bg-transparent">
            <AlertTriangle className="h-4 w-4 text-brand-primary" />
            <AlertDescription className="text-foreground">
              <strong>{overdueCount}</strong>{" "}
              {overdueCount === 1 ? "installment is" : "installments are"}{" "}
              overdue. Please make payments as soon as possible to avoid
              additional penalties.
            </AlertDescription>
          </Alert>
        )}

        {/* Summary Cards */}
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {/* Progress Card */}
          <Card className="border-0 bg-brand-primary text-white shadow-sm">
            <CardContent className="pt-5 pb-4">
              <div className="flex items-center gap-3 mb-2">
                <p className="text-xs font-semibold text-white/70 uppercase tracking-wide">
                  Progress
                </p>
              </div>
              <p className="text-2xl font-bold text-white tabular-nums">
                {paidInstallments}<span className="text-white/60">/{totalInstallments}</span>
              </p>
              <div className="mt-2">
                <div className="w-full bg-white/20 rounded-full h-2">
                  <div
                    className="bg-brand-secondary h-2 rounded-full transition-all duration-300"
                    style={{ width: `${completionPercentage}%` }}
                  />
                </div>
                <p className="text-xs text-white/70 mt-1">
                  {completionPercentage}% Complete
                </p>
              </div>
            </CardContent>
          </Card>

          {/* Total Paid Card */}
          <Card className="border border-brand-primary/15 bg-brand-primary/5 shadow-none">
            <CardContent className="pt-5 pb-4">
              <div className="flex items-center gap-3 mb-2">
                <p className="text-xs font-semibold text-brand-primary/70 dark:text-brand-secondary uppercase tracking-wide">
                  Total Paid
                </p>
              </div>
              <p className="text-2xl font-bold text-foreground tabular-nums">{fmt(totalPaid)}</p>
              <p className="text-xs text-muted-foreground mt-1">
                of {fmt(totalDue)} total due
              </p>
            </CardContent>
          </Card>

          {/* Outstanding Balance Card */}
          <Card className="border border-brand-primary/15 bg-brand-primary/5 shadow-none">
            <CardContent className="pt-5 pb-4">
              <div className="flex items-center gap-3 mb-2">
                <p className="text-xs font-semibold text-brand-primary/70 dark:text-brand-secondary uppercase tracking-wide">
                  Outstanding
                </p>
              </div>
              <p className={cn("text-2xl font-bold tabular-nums", remaining > 0 ? "text-amber-700 dark:text-amber-400" : "text-foreground")}>{fmt(remaining)}</p>
              <p className="text-xs text-muted-foreground mt-1">Remaining Balance</p>
            </CardContent>
          </Card>

          {/* Penalties Card */}
          <Card className="border border-brand-primary/15 bg-brand-primary/5 shadow-none">
            <CardContent className="pt-5 pb-4">
              <div className="flex items-center gap-3 mb-2">
                <p className="text-xs font-semibold text-brand-primary/70 dark:text-brand-secondary uppercase tracking-wide">
                  Penalties
                </p>
              </div>
              <p className={cn("text-2xl font-bold tabular-nums", totalPenalty > 0 ? "text-red-600 dark:text-red-400" : "text-foreground")}>{fmt(totalPenalty)}</p>
              <p className="text-xs text-muted-foreground mt-1">Total Penalties Accrued</p>
            </CardContent>
          </Card>
        </div>

        {/* Loan Info Card */}
        {loanInfo && (
          <Card className="border border-border shadow-md">
            <CardHeader className="pb-4 bg-brand-primary/5 border-b border-brand-primary/10">
              <CardTitle className="flex items-center gap-2 text-base">
                Loan Information
              </CardTitle>
            </CardHeader>
            <CardContent className="pt-4">
              <div className="grid md:grid-cols-3 gap-6">
                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">
                    Principal Amount
                  </p>
                  <p className="text-lg font-bold text-brand-primary">
                    {fmt(loanInfo.principal_amount)}
                  </p>
                </div>
                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">
                    Interest Rate
                  </p>
                  <p className="text-lg font-bold text-foreground">
                    {Number(loanInfo.interest_rate || 0).toFixed(2)}%
                  </p>
                </div>
                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">
                    Loan Status
                  </p>
                  <LoanStatusPill status={loanInfo.loan_status} />
                </div>
                {/* ── NEW: Application Date ── */}
                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">
                    Application Date
                  </p>
                  <p className="text-sm font-semibold text-foreground flex items-center gap-1.5">
                    <Calendar className="h-4 w-4 text-muted-foreground" />
                    {formatDate(loanInfo.application_date)}
                  </p>
                </div>
                {/* ── NEW: Due Date ── */}
                <div>
                  <p className="text-xs font-semibold text-muted-foreground mb-1 uppercase">
                    Due Date
                  </p>
                  <p className="text-sm font-semibold text-foreground flex items-center gap-1.5">
                    <Calendar className="h-4 w-4 text-muted-foreground" />
                    {formatDate(loanInfo.due_date)}
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Repayment Schedule Table */}
        <Card className="border border-border shadow-md">
          <CardHeader className="pb-4 bg-brand-primary/5 border-b border-brand-primary/10">
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="flex items-center gap-2 text-lg">
                  Installment Schedule
                </CardTitle>
                <CardDescription className="text-xs mt-1">
                  Detailed breakdown of all repayment installments
                </CardDescription>
              </div>
              <Badge variant="outline" className="border-brand-primary/30 text-brand-primary">
                {schedules.length} Installments
              </Badge>
            </div>
          </CardHeader>

          <CardContent className="pt-4">
            {schedules.length === 0 ? (
              <div className="text-center py-12">
                <HandCoins className="h-12 w-12 text-muted-foreground mx-auto mb-3" />
                <p className="text-sm font-medium text-muted-foreground">
                  No repayment schedule found
                </p>
                <p className="text-xs text-muted-foreground mt-1">
                  Schedule will appear here once loan is disbursed
                </p>
              </div>
            ) : (
              <>
                <div className="rounded-lg border border-border overflow-hidden">
                  <Table>
                    <TableHeader>
                      <TableRow className={HEAD_ROW}>
                        <TableHead className="w-12 px-4 text-xs font-semibold">#</TableHead>
                        <TableHead className="px-4 text-xs font-semibold">Due Date</TableHead>
                        <TableHead className="px-4 text-xs font-semibold text-right">Amount Due</TableHead>
                        <TableHead className="px-4 text-xs font-semibold text-right">Amount Paid</TableHead>
                        <TableHead className="px-4 text-xs font-semibold text-right">Balance</TableHead>
                        <TableHead className="px-4 text-xs font-semibold text-right">Penalty</TableHead>
                        <TableHead className="px-4 text-xs font-semibold text-center">Status</TableHead>
                        <TableHead className="px-4 text-xs font-semibold text-right">Reminder</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {visibleSchedules.map((s) => {
                        const statusInfo = getStatusText(s);
                        // outstanding_amount includes the penalty (a migrated penalty row is all penalty).
                        const balance = rowBalance(s);
                        const resend = resendState[s.id];

                        return (
                          <TableRow key={s.id} className="hover:bg-accent">
                            <TableCell className="px-4 font-medium text-muted-foreground tabular-nums">
                              {s.installment_number}
                            </TableCell>

                            <TableCell className="px-4 text-sm text-foreground whitespace-nowrap">
                              {formatDate(s.due_date)}
                              {s.row_type && s.row_type !== "installment" && (
                                <span className="ml-2 rounded bg-muted px-1.5 py-0.5 text-[10px] font-bold uppercase text-muted-foreground">
                                  {s.row_type}
                                </span>
                              )}
                              {s.description && !["Repayment", "Maturity"].includes(s.description) && (
                                <p className="text-[11px] text-muted-foreground whitespace-normal">{s.description}</p>
                              )}
                            </TableCell>

                            <TableCell className="px-4 text-right font-semibold text-foreground tabular-nums whitespace-nowrap">
                              {fmt(s.amount_due)}
                            </TableCell>

                            <TableCell className="px-4 text-right font-semibold text-brand-primary tabular-nums whitespace-nowrap">
                              {fmt(s.amount_paid)}
                            </TableCell>

                            <TableCell className="px-4 text-right font-medium text-foreground tabular-nums whitespace-nowrap">
                              {fmt(balance)}
                            </TableCell>

                            <TableCell className="px-4 text-right tabular-nums whitespace-nowrap">
                              {toNumber(s.penalty_amount) > 0 ? (
                                <span className="font-semibold text-foreground">
                                  {fmt(s.penalty_amount)}
                                </span>
                              ) : (
                                <span className="text-muted-foreground text-sm">—</span>
                              )}
                            </TableCell>

                            <TableCell className="px-4 text-center">
                              <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset", getStatusBadge(s).pill)}>
                                <span className={cn("h-1.5 w-1.5 rounded-full", getStatusBadge(s).dot)} />
                                {statusInfo.text}
                              </span>
                            </TableCell>

                            <TableCell className="px-4 text-right">
                              {s.is_paid ? (
                                <span className="text-muted-foreground text-xs">—</span>
                              ) : (
                                <div className="flex flex-col items-end gap-1">
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    className="h-7 text-xs hover:bg-brand-primary/10 hover:text-brand-primary"
                                    disabled={resend?.status === "sending"}
                                    onClick={() => handleResendReminder(s.id)}
                                  >
                                    {resend?.status === "sending" ? (
                                      <Loader2 className="h-3 w-3 mr-1 animate-spin" />
                                    ) : (
                                      <Send className="h-3 w-3 mr-1" />
                                    )}
                                    Send Reminder
                                  </Button>
                                  {resend?.status === "success" && (
                                    <span className="text-[11px] text-brand-primary flex items-center gap-1">
                                      <CheckCircle className="h-3 w-3" /> Sent
                                    </span>
                                  )}
                                  {resend?.status === "error" && (
                                    <span className="text-[11px] text-muted-foreground flex items-center gap-1 max-w-[220px] text-right">
                                      <MessageSquareWarning className="h-3 w-3 shrink-0" />
                                      {resend.message}
                                    </span>
                                  )}
                                </div>
                              )}
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                    <TableFooter className="border-t-2 border-brand-primary/20 bg-brand-primary/5 hover:bg-brand-primary/5">
                      <TableRow className="hover:bg-transparent">
                        <TableCell colSpan={2} className="px-4 py-3 text-xs font-semibold uppercase tracking-wider text-brand-primary dark:text-brand-secondary">
                          Total · {totalInstallments} installment{totalInstallments === 1 ? "" : "s"}
                        </TableCell>
                        <TableCell className="px-4 py-3 text-right font-bold text-foreground tabular-nums whitespace-nowrap">{fmt(totalDue)}</TableCell>
                        <TableCell className="px-4 py-3 text-right font-bold text-brand-primary tabular-nums whitespace-nowrap">{fmt(totalPaid)}</TableCell>
                        <TableCell className="px-4 py-3 text-right font-bold text-foreground tabular-nums whitespace-nowrap">{fmt(totalBalance)}</TableCell>
                        <TableCell className="px-4 py-3 text-right font-bold text-foreground tabular-nums whitespace-nowrap">{totalPenalty > 0 ? fmt(totalPenalty) : "—"}</TableCell>
                        <TableCell colSpan={2} className="px-4 py-3 text-right text-xs text-muted-foreground">
                          {paidInstallments} paid
                        </TableCell>
                      </TableRow>
                    </TableFooter>
                  </Table>
                </div>

                {/* Pagination */}
                {totalPages > 1 && (
                  <div className="flex items-center justify-between pt-4">
                    <p className="text-xs text-muted-foreground">
                      Showing{" "}
                      {schedules.length === 0 ? 0 : (page - 1) * perPage + 1}–
                      {Math.min(page * perPage, schedules.length)} of{" "}
                      {schedules.length}
                    </p>
                    <div className="flex items-center gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setPage((p) => Math.max(1, p - 1))}
                        disabled={page === 1}
                        className="h-8 hover:bg-brand-primary/10 hover:text-brand-primary"
                      >
                        <ChevronLeft className="h-4 w-4 mr-1" />
                        Previous
                      </Button>
                      <span className="text-xs text-muted-foreground px-2">
                        Page {page} of {totalPages}
                      </span>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          setPage((p) => Math.min(totalPages, p + 1))
                        }
                        disabled={page === totalPages}
                        className="h-8 hover:bg-brand-primary/10 hover:text-brand-primary"
                      >
                        Next
                        <ChevronRight className="h-4 w-4 ml-1" />
                      </Button>
                    </div>
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default LoanScheduleDetail;