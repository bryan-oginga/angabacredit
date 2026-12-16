// src/components/insights/AssignModal.jsx
import { useState, useEffect, useRef } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Loader2, UserCheck, X, User, CheckCircle,
  AlertCircle, Search, Coins,
} from "lucide-react";
import { cn } from "@/lib/utils";
import MemberService from "@/services/api/MemberService";
import { useCurrency } from "@/hooks/useCurrency";
import { AmountInput } from "@/components/ui/amount-input";

/**
 * AssignModal
 *
 * Props:
 *   analysis   — the FinancialAnalysis object from InsightsService
 *   onClose    — () => void
 *   onAssigned — (result: { member_id, member_name, credit_score, loan_limit }) => void
 */
const AssignModal = ({ analysis, onClose, onAssigned }) => {
  const { sym } = useCurrency();

  // ── Fallback for old analyses saved without recommended_loan_limit ────────
  // The backend now sizes the limit from the borrower's income.
  const scoreToLimit = (score) => {
    const s = Number(score) || 0;
    if (s >= 80) return 50000;
    if (s >= 60) return 15000;
    if (s >= 50) return 3000;
    return 0; // Rejected band — still pre-fill 0 so manager sees and can override
  };

  const creditScore = Number(
    analysis?.credit_score ?? analysis?.creditScore ?? 0
  );

  // Use backend value if present; otherwise derive from score
  // recommended_loan_limit of 0 is valid (rejected) — only skip if null/undefined
  const backendLimit = analysis?.recommended_loan_limit;
  const aiLoanLimit  =
    (backendLimit !== null && backendLimit !== undefined)
      ? Number(backendLimit)
      : scoreToLimit(creditScore);

  const [search,    setSearch]    = useState("");
  const [results,   setResults]   = useState([]);
  const [selected,  setSelected]  = useState(null);
  // Always pre-fill — even 0 so manager explicitly sees the AI decision
  const [loanLimit, setLoanLimit] = useState(aiLoanLimit);
  const [searching, setSearching] = useState(false);
  const [saving,    setSaving]    = useState(false);
  const [error,     setError]     = useState("");
  const [showDrop,  setShowDrop]  = useState(false);
  const debounceRef = useRef(null);

  // ── Debounced member search ───────────────────────────────────────────────
  useEffect(() => {
    if (!search.trim() || search.length < 2) {
      setResults([]);
      setShowDrop(false);
      return;
    }
    clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(async () => {
      setSearching(true);
      try {
        const data = await MemberService.searchMembersByName(search);
        setResults(data.slice(0, 8));
        setShowDrop(true);
      } catch {
        setResults([]);
      } finally {
        setSearching(false);
      }
    }, 350);
    return () => clearTimeout(debounceRef.current);
  }, [search]);

  const selectMember = (member) => {
    setSelected(member);
    setSearch(memberName(member));
    setShowDrop(false);
    setError("");
  };

  const clearSelection = () => {
    setSelected(null);
    setSearch("");
    setResults([]);
    setShowDrop(false);
  };

  // ── Assign score + loan limit ─────────────────────────────────────────────
  const handleAssign = async () => {
    if (!selected) { setError("Please select a client first."); return; }
    setSaving(true);
    setError("");
    try {
      const analysisId = analysis.id ?? analysis.analysis_id;

      // 1. Assign credit score
      const scoreResult = await MemberService.assignCreditScore(analysisId, selected.id);

      // 2. Assign loan limit if provided
      if (loanLimit !== "" && loanLimit !== null && loanLimit !== undefined) {
        await MemberService.assignLoanLimit(analysisId, selected.id, loanLimit);
      }

      onAssigned?.({
        ...scoreResult,
        loan_limit:  loanLimit,
        member_name: memberName(selected),
      });
      onClose();
    } catch (err) {
      setError(
        err.response?.data?.error   ||
        err.response?.data?.message ||
        err.message                 ||
        "Assignment failed."
      );
    } finally {
      setSaving(false);
    }
  };

  const memberName = (m) =>
    m?.full_name || `${m?.first_name || ""} ${m?.last_name || ""}`.trim();
  const memberSub  = (m) =>
    m?.membership_number || m?.phone_number || "";

  const fmtLimit = (v) => {
    if (!v && v !== 0) return "—";
    return Number(v).toLocaleString();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
      <Card className="w-full max-w-md shadow-2xl border-slate-200">

        <CardHeader className="pb-3">
          <CardTitle className="flex items-center justify-between text-base font-semibold text-slate-800">
            <div className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-primary">
                <UserCheck className="h-4 w-4 text-white" />
              </div>
              Assign to Client
            </div>
            <button type="button" onClick={onClose}
              className="text-slate-400 hover:text-slate-600 transition-colors">
              <X className="h-4 w-4" />
            </button>
          </CardTitle>

          {/* Score + AI Loan Limit — NO decision/rejected label */}
          <div className="flex gap-2 mt-2">
            <div className="flex-1 rounded-lg bg-brand-primary/5 border border-brand-primary/15 px-3 py-2 text-center">
              <p className="text-[10px] text-slate-500 capitalize tracking-wide">Credit Score</p>
              <p className="text-xl font-bold text-brand-primary">
                {creditScore || "—"}
              </p>
            </div>
            <div className={cn(
              "flex-1 rounded-lg border px-3 py-2 text-center",
              aiLoanLimit > 0 ? "bg-brand-secondary/10 border-brand-secondary/30" : "bg-slate-50 border-slate-200"
            )}>
              <p className="text-[10px] text-slate-500 capitalize tracking-wide flex items-center justify-center gap-1">
                <Coins className="h-3 w-3 text-brand-primary" /> AI Loan Limit
              </p>
              <p className={cn("text-sm font-bold", aiLoanLimit > 0 ? "text-brand-primary" : "text-slate-400")}>
                {sym} {fmtLimit(aiLoanLimit)}
              </p>
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">

          {/* Member search */}
          <div className="space-y-1.5">
            <label className="text-sm font-medium text-slate-700">Search Client</label>
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400 pointer-events-none" />
              <Input
                value={search}
                onChange={e => {
                  setSearch(e.target.value);
                  if (selected) clearSelection();
                }}
                placeholder="Name or membership number…"
                className="h-9 pl-9 pr-8 text-sm"
                autoComplete="off"
              />
              {searching && (
                <Loader2 className="absolute right-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 animate-spin text-slate-400" />
              )}
              {selected && !searching && (
                <button type="button" onClick={clearSelection}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-red-500 transition-colors">
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            {/* Dropdown */}
            {showDrop && results.length > 0 && !selected && (
              <div className="rounded-lg border border-slate-200 bg-white shadow-lg overflow-hidden max-h-48 overflow-y-auto">
                {results.map(m => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => selectMember(m)}
                    className="w-full flex items-center gap-2.5 px-3 py-2.5 hover:bg-brand-primary/5 transition-colors text-left border-b border-slate-50 last:border-0"
                  >
                    <div className="h-7 w-7 shrink-0 rounded-full bg-brand-primary/10 flex items-center justify-center">
                      <User className="h-3.5 w-3.5 text-brand-primary" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-medium text-slate-800 truncate">{memberName(m)}</p>
                      {memberSub(m) && (
                        <p className="text-xs text-slate-400 truncate">{memberSub(m)}</p>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            )}

            {showDrop && results.length === 0 && !searching && !selected && search.length >= 2 && (
              <p className="text-xs text-slate-400 px-1">
                No clients found for &ldquo;{search}&rdquo;
              </p>
            )}
          </div>

          {/* Selected member chip */}
          {selected && (
            <div className="flex items-center gap-2.5 px-3 py-2.5 bg-brand-primary/5 border border-brand-primary/20 rounded-lg">
              <div className="h-8 w-8 shrink-0 rounded-full bg-brand-primary flex items-center justify-center">
                <User className="h-3.5 w-3.5 text-white" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-xs font-semibold text-brand-primary truncate">{memberName(selected)}</p>
                {memberSub(selected) && (
                  <p className="text-xs text-slate-400 truncate">{memberSub(selected)}</p>
                )}
              </div>
              <CheckCircle className="h-4 w-4 text-brand-primary shrink-0" />
            </div>
          )}

          {/* Loan limit — pre-filled from AI, editable */}
          <div className="space-y-1.5">
            <label className="text-sm font-medium text-slate-700 flex items-center gap-1.5">
              Loan Limit
              <span className="text-[10px] font-normal text-brand-primary bg-brand-secondary/20 px-1.5 py-0.5 rounded-full">
                AI recommended
              </span>
            </label>
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-slate-400">
                {sym}
              </span>
              <AmountInput
               
                min={0}
                value={loanLimit}
                onChange={e => setLoanLimit(e.target.value)}
                placeholder="e.g. 50000"
                className="h-9 pl-10 text-sm"
              />
            </div>
            <p className="text-xs text-slate-400">
              Pre-filled from AI analysis — adjust if needed before assigning.
            </p>
          </div>

          {error && (
            <Alert className="border-red-200 bg-red-50 py-2">
              <AlertCircle className="h-3.5 w-3.5 text-red-500" />
              <AlertDescription className="text-xs text-red-700">{error}</AlertDescription>
            </Alert>
          )}

          {/* Actions */}
          <div className="flex gap-2 pt-1">
            <Button
              type="button"
              variant="outline"
              onClick={onClose}
              className="flex-1 h-9 text-xs border-slate-200 text-slate-600"
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={handleAssign}
              disabled={saving || !selected}
              className="flex-1 h-9 text-xs bg-brand-primary hover:bg-brand-primary/90 text-white disabled:opacity-50"
            >
              {saving
                ? <><Loader2 className="mr-1.5 h-3 w-3 animate-spin" /> Assigning…</>
                : <><UserCheck className="mr-1.5 h-3 w-3" /> Assign Score & Limit</>}
            </Button>
          </div>

        </CardContent>
      </Card>
    </div>
  );
};

export default AssignModal;