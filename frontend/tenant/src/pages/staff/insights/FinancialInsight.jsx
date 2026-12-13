// src/pages/staff/insights/FinancialInsight.jsx
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import ReactSpeedometer from "react-d3-speedometer";
import InsightsService from "@/services/api/InsightsService";
import { useCurrency } from "@/hooks/useCurrency";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { formatCurrency } from "@/utils/localization";
import AssignModal from "@/components/insights/AssignModal";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import {
  Upload, FileText, Loader2, CheckCircle, AlertCircle, X,
  ScanSearch, TrendingUp, Eye, EyeOff, ArrowUpRight, ArrowDownRight,
  Coins, Activity, Lock, UserCheck, RefreshCw, Download,
  CheckCircle2, AlertTriangle, XCircle, Info,
} from "lucide-react";
import { cn } from "@/lib/utils";

// ── Helpers ───────────────────────────────────────────────────────────────────

const isPdf = (f) => f?.type === "application/pdf" || f?.name?.toLowerCase().endsWith(".pdf");

const classifyError = (err) => {
  const data = err?.response?.data || {};
  if (data.requires_password)  return { message: data.error, type: "requires_password" };
  if (data.incorrect_password) return { message: data.error, type: "incorrect_password" };
  const msg = (data.error || err?.message || "").toLowerCase();
  if (msg.includes("unavailable") || msg.includes("credit balance"))
    return { message: "AI service temporarily unavailable. Please try again shortly.", type: "error" };
  if (err?.response?.status === 413 || msg.includes("file is too large"))
    return { message: "File too large. Maximum size is 20 MB.", type: "error" };
  if (msg.includes("unsupported")) return { message: "Unsupported file type. Upload a PDF, JPG, or PNG.", type: "error" };
  return { message: data.error || "Analysis failed. Please try again.", type: "error" };
};

// ── Analysis progress ─────────────────────────────────────────────────────────

const STAGES = [
  { id: "upload", label: "Uploading document..."       },
  { id: "parse",  label: "Extracting transactions..."  },
  { id: "score",  label: "Calculating credit score..." },
  { id: "ai",     label: "Generating AI summary..."    },
];

const AnalysisProgress = ({ stage }) => {
  const current = STAGES.findIndex(s => s.id === stage);
  return (
    <div className="py-6 space-y-2.5">
      <div className="flex justify-center mb-4">
        <div className="h-10 w-10 rounded-full bg-brand-primary/10 flex items-center justify-center">
          <Loader2 className="h-5 w-5 text-brand-primary animate-spin" />
        </div>
      </div>
      {STAGES.map((s, i) => {
        const done = i < current, active = i === current;
        return (
          <div key={s.id} className={cn(
            "flex items-center gap-2.5 px-3 py-2 rounded-lg transition-all",
            active && "bg-brand-primary/8 border border-brand-primary/15",
            !active && "opacity-40",
          )}>
            {done
              ? <CheckCircle className="h-3.5 w-3.5 text-green-500 shrink-0" />
              : active
                ? <Loader2 className="h-3.5 w-3.5 text-brand-primary animate-spin shrink-0" />
                : <div className="h-3.5 w-3.5 rounded-full border border-border shrink-0" />}
            <span className={cn("text-xs", active ? "font-medium text-brand-primary" : "text-muted-foreground")}>
              {s.label}
            </span>
          </div>
        );
      })}
    </div>
  );
};

// ── Inline banner ─────────────────────────────────────────────────────────────

const InlineBanner = ({ type, message, onClose }) => {
  if (!type) return null;
  const cfg = {
    requires_password:  { bg: "bg-brand-primary/8 border-brand-primary/25",  icon: Lock,         iconCls: "text-brand-primary", textCls: "text-brand-primary",  title: "Password required" },
    incorrect_password: { bg: "bg-red-50 border-red-200",            icon: XCircle,      iconCls: "text-red-500",   textCls: "text-red-700",    title: "Incorrect passcode" },
    error:              { bg: "bg-red-50 border-red-200",            icon: AlertCircle,  iconCls: "text-red-500",   textCls: "text-red-700",    title: "Error" },
    success:            { bg: "bg-green-50 border-green-200",        icon: CheckCircle2, iconCls: "text-green-600", textCls: "text-green-800",  title: "Success" },
  }[type] || { bg: "bg-muted border-border", icon: Info, iconCls: "text-muted-foreground", textCls: "text-muted-foreground", title: "" };
  const Icon = cfg.icon;
  return (
    <div className={cn("flex items-start gap-2.5 px-3 py-2.5 rounded-lg border text-xs", cfg.bg)}>
      <Icon className={cn("h-3.5 w-3.5 shrink-0 mt-0.5", cfg.iconCls)} />
      <div className="flex-1">
        {cfg.title && <span className={cn("font-semibold mr-1", cfg.textCls)}>{cfg.title}.</span>}
        <span className={cfg.textCls}>{message}</span>
      </div>
      {onClose && (
        <button onClick={onClose} className="text-muted-foreground hover:text-foreground shrink-0">
          <X className="h-3 w-3" />
        </button>
      )}
    </div>
  );
};

// ── Credit score gauge ────────────────────────────────────────────────────────

const CreditScoreGauge = ({ score }) => {
  const getSD = (s) => {
    if (s >= 80) return { label: "EXCELLENT", bg: "bg-green-600" };
    if (s >= 70) return { label: "VERY GOOD", bg: "bg-lime-600" };
    if (s >= 60) return { label: "GOOD",      bg: "bg-yellow-600" };
    if (s >= 50) return { label: "FAIR",      bg: "bg-orange-600" };
    return             { label: "POOR",       bg: "bg-red-600" };
  };
  const sd = getSD(score);
  return (
    <div className="flex flex-col items-center py-2">
      <ReactSpeedometer
        maxValue={100} minValue={0} value={score}
        needleColor="var(--brand-primary)" startColor="#DC2626" segments={5} endColor="#16A34A"
        needleTransitionDuration={2000} needleTransition="easeElastic"
        currentValueText={`${score}/100`}
        customSegmentLabels={[
          { text: "Poor",      position: "INSIDE", color: "#fff", fontSize: "10px" },
          { text: "Fair",      position: "INSIDE", color: "#fff", fontSize: "10px" },
          { text: "Good",      position: "INSIDE", color: "#fff", fontSize: "10px" },
          { text: "V.Good",    position: "INSIDE", color: "#fff", fontSize: "10px" },
          { text: "Excellent", position: "INSIDE", color: "#fff", fontSize: "10px" },
        ]}
        ringWidth={40} width={240} height={150} textColor="var(--brand-primary)"
        valueTextFontSize="16px" valueTextFontWeight="700"
      />
      <Badge className={cn("mt-1 px-3 py-1 text-white border-0 text-xs font-bold", sd.bg)}>
        {sd.label}
      </Badge>
    </div>
  );
};

// ── Risk factor row ───────────────────────────────────────────────────────────

const RiskRow = ({ rf }) => {
  const cfg = {
    positive: { bg: "bg-green-50",  border: "border-green-100",  icon: CheckCircle2,  iconCls: "text-green-600",  textCls: "text-green-800" },
    warning:  { bg: "bg-yellow-50", border: "border-yellow-100", icon: AlertTriangle, iconCls: "text-yellow-600", textCls: "text-yellow-800" },
    negative: { bg: "bg-red-50",    border: "border-red-100",    icon: XCircle,       iconCls: "text-red-500",    textCls: "text-red-800" },
  }[rf.type] || { bg: "bg-muted", border: "border-border", icon: Info, iconCls: "text-muted-foreground", textCls: "text-muted-foreground" };
  const Icon = cfg.icon;
  return (
    <div className={cn("flex items-start gap-2 px-2.5 py-2 rounded-lg border text-xs font-medium", cfg.bg, cfg.border)}>
      <Icon className={cn("h-3.5 w-3.5 shrink-0 mt-0.5", cfg.iconCls)} />
      <span className={cfg.textCls}>{rf.text}</span>
    </div>
  );
};

// ── Main component ────────────────────────────────────────────────────────────

const FinancialInsight = () => {
  const { register, handleSubmit, reset } = useForm();
  const { fmt: fmtHome, code: homeCurrency } = useCurrency();
  const loc = useLocalization();

  const [file,           setFile]          = useState(null);
  const [analyzing,      setAnalyzing]     = useState(false);
  const [stage,          setStage]         = useState(null);
  const [analysis,       setAnalysis]      = useState(null);
  const [banner,         setBanner]        = useState(null);
  const [showPassword,   setShowPassword]  = useState(false);
  const [passwordState,  setPasswordState] = useState(null);
  const [showAssign,     setShowAssign]    = useState(false);
  const [assigned,       setAssigned]      = useState(null);
  const [generatingPdf,  setGeneratingPdf] = useState(false); // ← new

  // Amounts are in the statement's own currency (a Kenyan M-Pesa statement is
  // KES even in a Ugandan workspace); the workspace's when it doesn't say.
  const stmtCurrency = analysis?.currency;
  const fmt = (v, opts) => (stmtCurrency && stmtCurrency !== homeCurrency
    ? formatCurrency(v, { ...loc, currencyCode: stmtCurrency, currencySymbol: stmtCurrency }, opts)
    : fmtHome(v, opts));
  const kenyan = (stmtCurrency || homeCurrency) === "KES" && loc.countryCode === "KE";

  // Dev only: ?preview=1 (short statement) or ?preview=month (3 months) shows
  // the results page with sample data — no statement or AI key needed.
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    const mode = new URLSearchParams(window.location.search).get("preview");
    if (!mode) return;
    import("./financialInsightSample").then((s) => setAnalysis(mode === "month" ? s.SAMPLE_MONTHS : s.SAMPLE_SHORT));
  }, []);

  const showBanner = (type, message, duration = 6000) => {
    setBanner({ type, message });
    if (duration) setTimeout(() => setBanner(null), duration);
  };

  const clearFile = () => {
    setFile(null);
    setPasswordState(null);
    setBanner(null);
    reset({ password: "" });
  };

  const onSubmit = async (data) => {
    if (!file) return;
    setAnalyzing(true);
    setBanner(null);
    setAssigned(null);
    try {
      setStage("upload"); await new Promise(r => setTimeout(r, 300));
      setStage("parse");
      const result = await InsightsService.analyzeFinancial(file, data.password || "");
      setStage("score"); await new Promise(r => setTimeout(r, 200));
      setStage("ai");    await new Promise(r => setTimeout(r, 200));
      setAnalysis(result);
    } catch (err) {
      const { message, type } = classifyError(err);
      if (type === "requires_password") {
        setPasswordState("required");
        showBanner("requires_password", message, 0);
      } else if (type === "incorrect_password") {
        setPasswordState("incorrect");
        showBanner("incorrect_password", message, 0);
        reset({ password: "" });
      } else {
        showBanner("error", message);
      }
    } finally {
      setAnalyzing(false);
      setStage(null);
    }
  };

  const handleAssigned = (result) => {
    setShowAssign(false);
    setAssigned(result);
    showBanner(
      "success",
      `Credit score & loan limit assigned to ${result.member_name || result.member_id} successfully.`
    );
  };

  // ── Generate Report handler ────────────────────────────────────────────────
  const handleGenerateReport = async () => {
    if (generatingPdf) return;
    setGeneratingPdf(true);
    setBanner(null);
    try {
      await InsightsService.generateReport(analysisId);
      showBanner("success", "Report downloaded successfully.");
    } catch (err) {
      // Blob responses carry the server's JSON error as a Blob.
      let detail = err?.code === "ECONNABORTED" ? "The report took too long to generate." : "";
      if (!detail && err?.response?.data instanceof Blob) {
        try { detail = JSON.parse(await err.response.data.text())?.detail || ""; } catch { /* not JSON */ }
      }
      showBanner("error", `Could not generate the report. ${detail || "Please try again."}`);
    } finally {
      setGeneratingPdf(false);
    }
  };

  const pwdRequired  = passwordState === "required";
  const pwdIncorrect = passwordState === "incorrect";
  const pwdActive    = pwdRequired || pwdIncorrect;

  // ── Upload view ───────────────────────────────────────────────────────────
  if (!analysis) return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-5xl mx-auto space-y-6">

        {/* Header — matches other pages' header pattern */}
        <div className="space-y-1.5">
          <h1 className="text-3xl font-bold text-brand-primary">Financial Insight AI</h1>
          <p className="text-sm text-muted-foreground">Statement analysis & credit scoring</p>
        </div>

        <div className="grid gap-5 lg:grid-cols-5">

          {/* Upload card */}
          <Card className="lg:col-span-3 shadow-brand border-border">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm font-bold text-foreground">Upload Statement</CardTitle>
              <p className="text-xs text-muted-foreground">Bank or mobile money statement, PDF/JPG/PNG</p>
            </CardHeader>

            <CardContent className="space-y-3">
              {analyzing && stage ? <AnalysisProgress stage={stage} /> : (
                <>
                  {banner && (
                    <InlineBanner type={banner.type} message={banner.message} onClose={() => setBanner(null)} />
                  )}

                  <div className="space-y-1.5">
                    <Label className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                      Statement Document
                    </Label>

                    {file ? (
                      <div className={cn(
                        "flex items-center gap-3 p-3 border rounded-lg",
                        pwdIncorrect ? "border-red-200 bg-red-50"
                        : pwdRequired ? "border-brand-primary/30 bg-brand-primary/5"
                        : "border-border bg-muted",
                      )}>
                        <div className={cn(
                          "h-8 w-8 shrink-0 rounded-md flex items-center justify-center",
                          pwdIncorrect ? "bg-red-500" : "bg-brand-primary",
                        )}>
                          {pwdActive
                            ? <Lock className="h-4 w-4 text-white" />
                            : <FileText className="h-4 w-4 text-white" />}
                        </div>
                        <div className="flex-1 min-w-0">
                          <p className="text-xs font-medium text-foreground truncate">{file.name}</p>
                          <p className={cn("text-xs",
                            pwdIncorrect ? "text-red-500"
                            : pwdRequired ? "text-brand-primary/70"
                            : "text-muted-foreground",
                          )}>
                            {pwdIncorrect ? "Incorrect passcode — try again"
                             : pwdRequired ? "Password protected"
                             : `${(file.size / 1024).toFixed(1)} KB`}
                          </p>
                        </div>
                        <button onClick={clearFile} className="text-muted-foreground hover:text-red-400 transition-colors">
                          <X className="h-4 w-4" />
                        </button>
                      </div>
                    ) : (
                      <label className="flex flex-col items-center justify-center h-32 border-2 border-dashed border-border rounded-lg cursor-pointer hover:border-brand-primary/40 hover:bg-brand-primary/3 transition-all group">
                        <Upload className="h-7 w-7 text-muted-foreground mb-2 group-hover:text-brand-primary/50" />
                        <span className="text-xs font-medium text-muted-foreground group-hover:text-brand-primary/60">Click to upload</span>
                        <span className="text-xs text-muted-foreground mt-0.5">PDF, JPG, PNG · Max 20 MB</span>
                        <input
                          type="file"
                          className="hidden"
                          accept=".pdf,.jpg,.jpeg,.png"
                          onChange={e => {
                            const f = e.target.files[0];
                            if (f) { setFile(f); setPasswordState(null); setBanner(null); }
                          }}
                        />
                      </label>
                    )}
                  </div>

                  {file && isPdf(file) && (
                    <div className="space-y-1.5">
                      <Label className={cn(
                        "text-xs font-semibold uppercase tracking-wide flex items-center gap-1.5",
                        pwdIncorrect ? "text-red-600" : pwdRequired ? "text-brand-primary" : "text-muted-foreground",
                      )}>
                        <Lock className="h-3 w-3" />
                        Passcode
                        {pwdIncorrect && (
                          <span className="ml-1 px-1.5 py-0.5 text-white bg-red-500 rounded text-xs font-bold normal-case tracking-normal">Wrong</span>
                        )}
                        {pwdRequired && !pwdIncorrect && (
                          <span className="ml-1 px-1.5 py-0.5 text-white bg-brand-primary rounded text-xs font-bold normal-case tracking-normal">Required</span>
                        )}
                        {!pwdActive && (
                          <span className="text-muted-foreground font-normal normal-case tracking-normal">(if protected)</span>
                        )}
                      </Label>
                      <div className="relative">
                        <Input
                          type={showPassword ? "text" : "password"}
                          placeholder={pwdActive ? "Enter the code sent to you" : "Enter if document is protected"}
                          className={cn(
                            "h-9 text-sm pr-9",
                            pwdIncorrect && "border-red-300 bg-red-50 focus-visible:ring-red-300",
                            pwdRequired && !pwdIncorrect && "border-brand-primary/40 bg-brand-primary/5 focus-visible:ring-brand-primary/30",
                          )}
                          autoFocus={pwdActive}
                          {...register("password")}
                        />
                        <button
                          type="button"
                          onClick={() => setShowPassword(!showPassword)}
                          className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                        >
                          {showPassword ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                        </button>
                      </div>
                    </div>
                  )}

                  <Button
                    onClick={handleSubmit(onSubmit)}
                    disabled={!file || analyzing}
                    className="w-full h-9 text-sm font-semibold bg-brand-primary hover:bg-brand-primary/90 text-white"
                  >
                    {pwdActive
                      ? <><Lock className="mr-1.5 h-3.5 w-3.5" />Analyze with Passcode</>
                      : "Analyze Statement"}
                  </Button>
                </>
              )}
            </CardContent>
          </Card>

          {/* How it works */}
          <Card className="lg:col-span-2 shadow-brand border-border bg-card">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm font-bold text-foreground">How it works</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {[
                { icon: Upload,    text: "Upload a bank or mobile money statement — PDF, JPG, or PNG." },
                { icon: ScanSearch, text: "AI extracts transactions and computes a credit score and risk summary." },
                { icon: UserCheck, text: "Assign the result to a client to set their credit score and loan limit." },
              ].map((step, i) => (
                <div key={i} className="flex items-start gap-3">
                  <div className="h-7 w-7 shrink-0 rounded-full bg-brand-primary/8 flex items-center justify-center">
                    <step.icon className="h-3.5 w-3.5 text-brand-primary" />
                  </div>
                  <p className="text-xs text-muted-foreground leading-relaxed pt-1">{step.text}</p>
                </div>
              ))}
            </CardContent>
          </Card>

        </div>
      </div>
    </div>
  );

  // ── Results view ──────────────────────────────────────────────────────────
  const analysisId = analysis.analysis_id ?? analysis.id;

  return (
    <div className="min-h-screen bg-background p-4 md:p-6">

      {showAssign && (
        <AssignModal
          analysis={{ ...analysis, id: analysisId }}
          onClose={() => setShowAssign(false)}
          onAssigned={handleAssigned}
        />
      )}

      <div className="max-w-5xl mx-auto space-y-4">

        {/* Header */}
        <div className="flex items-center gap-3">
          <div>
            <h1 className="text-base font-bold text-brand-primary leading-none">Financial Insight AI</h1>
            <p className="text-xs text-muted-foreground mt-0.5">
              {analysis.bank_name || "Statement"} · {analysis.period}
              {assigned && (
                <span className="ml-2 text-green-600 font-medium">
                  · Assigned to {assigned.member_name || assigned.member_id}
                </span>
              )}
            </p>
          </div>
        </div>

        {banner && (
          <InlineBanner type={banner.type} message={banner.message} onClose={() => setBanner(null)} />
        )}

        {/* Score + Summary */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Card className="border-border shadow-brand">
            <CardHeader className="pb-1 pt-3 px-4">
              <CardTitle className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
                <TrendingUp className="h-3.5 w-3.5 text-brand-primary" /> Credit Score
              </CardTitle>
            </CardHeader>
            <CardContent className="px-4 pb-3 flex justify-center">
              <CreditScoreGauge score={analysis.creditScore ?? analysis.credit_score ?? 0} />
            </CardContent>
          </Card>

          <Card className="border-border shadow-brand">
            <CardHeader className="pb-1 pt-3 px-4">
              <CardTitle className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
                Assessment
              </CardTitle>
            </CardHeader>
            <CardContent className="px-4 pb-4">
              <p className="text-xs text-muted-foreground leading-relaxed">{analysis.summary}</p>
              {analysis.loan_amount && (
                <div className="mt-3 rounded-lg border border-brand-secondary/30 bg-brand-secondary/8 px-3 py-2 flex items-center gap-2">
                  <Coins className="h-3.5 w-3.5 text-brand-primary shrink-0" />
                  <div>
                    <p className="text-[10px] text-muted-foreground uppercase tracking-wide">AI Loan Recommendation</p>
                    <p className="text-xs font-semibold text-brand-primary">{analysis.loan_amount}</p>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Metrics */}
        {/* Four equal cards; Turnover (all money in) leads in brand green.
            analysis.turnover is missing on analyses made before it existed. */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {(() => {
            const t = analysis.turnover || {};
            const totals = analysis.totals || {};
            const days = t.days ? `over ${t.days} day${t.days === 1 ? "" : "s"}` : "this statement";
            return [
              { label: "Turnover", icon: RefreshCw, lead: true,
                val: fmt(t.total ?? totals.totalIncome),
                note: t.monthly != null ? `≈ ${fmt(t.monthly)} / month` : `All money in, ${days}` },
              { label: "Income", icon: ArrowUpRight,
                val: fmt(t.real_income ?? totals.totalIncome),
                note: t.real_income_monthly != null ? `≈ ${fmt(t.real_income_monthly)} / month`
                  : t.real_income != null ? (t.source === "bank" ? `Excl. loans & ${kenyan ? "M-Pesa" : "mobile money"} top-ups` : `Excl. loans & ${kenyan ? "Fuliza" : "overdrafts"}`) : "Money in" },
              { label: "Expenses", icon: ArrowDownRight, val: fmt(totals.totalExpenses), note: "All money out" },
              { label: "Net Flow", icon: Coins, val: fmt(totals.netFlow), note: "In minus out" },
            ];
          })().map((item, i) => (
            <div key={i} className={cn(
              "flex min-h-[96px] min-w-0 flex-col justify-between rounded-xl border p-3.5 shadow-sm",
              item.lead
                ? "border-brand-primary bg-brand-primary text-white"
                : "border-brand-primary/15 bg-card dark:border-brand-secondary/20",
            )}>
              <div className="flex items-center gap-1.5">
                <item.icon className={cn("h-3.5 w-3.5 shrink-0",
                  item.lead ? "text-brand-secondary" : "text-brand-primary dark:text-brand-secondary")} />
                <span className={cn("text-[11px] font-semibold uppercase tracking-wide",
                  item.lead ? "text-white/80" : "text-muted-foreground")}>{item.label}</span>
              </div>
              <p className={cn("mt-1 truncate text-base font-bold tabular-nums",
                item.lead ? "text-white" : "text-brand-primary dark:text-white")} title={String(item.val)}>
                {item.val}
              </p>
              <p className={cn("truncate text-[11px]", item.lead ? "text-white/70" : "text-muted-foreground")}
                 title={item.note}>{item.note}</p>
            </div>
          ))}
        </div>

        {/* Risk factors */}
        {analysis.riskFactors?.length > 0 && (
          <Card className="border-border shadow-brand">
            <CardHeader className="pb-2 pt-3 px-4">
              <CardTitle className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                Risk Factors
              </CardTitle>
            </CardHeader>
            <CardContent className="px-4 pb-3">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
                {analysis.riskFactors.map((rf, i) => <RiskRow key={i} rf={rf} />)}
                {/* Odd count: the statement summary fills the empty slot. */}
                {analysis.riskFactors.length % 2 === 1 && (
                  <div className="hidden md:flex items-start gap-2 px-2.5 py-2 rounded-lg border border-brand-primary/15 bg-brand-primary/5 text-xs font-medium dark:border-brand-secondary/20 dark:bg-brand-secondary/10">
                    <Activity className="h-3.5 w-3.5 shrink-0 mt-0.5 text-brand-primary dark:text-brand-secondary" />
                    <span className="text-brand-primary dark:text-brand-secondary">
                      {analysis.totals?.transactionCount ?? "—"} transactions
                      {analysis.turnover?.days ? ` over ${analysis.turnover.days} day${analysis.turnover.days === 1 ? "" : "s"}` : ""}
                      {analysis.period ? ` · ${analysis.period}` : ""}
                    </span>
                  </div>
                )}
              </div>
            </CardContent>
          </Card>
        )}

        {/* Actions */}
        <div className="grid grid-cols-3 gap-3">
          <Button
            variant="outline"
            onClick={() => { setAnalysis(null); clearFile(); reset(); setAssigned(null); }}
            className="h-9 text-xs border-border text-muted-foreground hover:text-brand-primary hover:border-brand-primary/30 hover:bg-brand-primary/5"
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> New Analysis
          </Button>

          <Button
            onClick={() => setShowAssign(true)}
            disabled={!!assigned}
            className="h-9 text-xs bg-brand-primary hover:bg-brand-primary/90 text-white disabled:opacity-60"
          >
            <UserCheck className="mr-1.5 h-3.5 w-3.5" />
            {assigned ? `Assigned to ${assigned.member_name || assigned.member_id}` : "Assign to Client"}
          </Button>

          {/* ── Generate Report — with loading state. Before assignment the PDF
              uses the name, phone and email printed on the statement. ── */}
          <Button
            onClick={handleGenerateReport}
            disabled={generatingPdf}
            className="h-9 text-xs bg-brand-primary hover:bg-brand-primary/90 text-white font-semibold disabled:opacity-70"
          >
            {generatingPdf ? (
              <>
                <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                Generating…
              </>
            ) : (
              <>
                <Download className="mr-1.5 h-3.5 w-3.5" />
                Generate Report
              </>
            )}
          </Button>
        </div>

      </div>
    </div>
  );
};

export default FinancialInsight;