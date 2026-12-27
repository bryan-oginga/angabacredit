/**
 * pages/staff/accounting/books/BooksPages.jsx
 *
 * Financial statements from the double-entry books (Pro, and only once the
 * organisation's books are switched on — see finance/api/views/accounting_views.py).
 *
 *   /accounting/books/accounts            Chart of accounts with balances
 *   /accounting/books/ledger/:code        One account's ledger
 *   /accounting/books/trial-balance
 *   /accounting/books/balance-sheet
 *   /accounting/books/income-statement
 *   /accounting/books/cash-flow
 *   /accounting/books/journal             All entries
 */
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import ReportService from "@/services/api/ReportService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import {
  AlertCircle, BookOpen, CheckCircle2, Landmark, Scale, TrendingUp, Waves, Library, ScrollText,
} from "lucide-react";
import { cn } from "@/lib/utils";
import ReportLayout from "@/pages/staff/reports/ReportLayout";
import { useReportDates, toISO } from "@/pages/staff/reports/useReportDates";
import { fmtMoney, fmtDate, ReportLoading, EmptyState, useExportLoading } from "@/pages/staff/reports/ReportUI";
import { Button } from "@/components/ui/button";
import { EditAccountDialog, NewAccountDialog, removeAccount, useIsBooksAdmin } from "./BooksActions";

// ── Shared ────────────────────────────────────────────────────────────────────

function useStatement(statement, params) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const key = JSON.stringify(params);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      setData(await ReportService.getBooksStatement(statement, JSON.parse(key)));
    } catch (e) {
      setData(null);
      const body = e?.response?.data;
      setError(body?.code === "ledger_disabled"
        ? "disabled"
        : body?.detail || "Could not load this statement.");
    } finally { setLoading(false); }
  }, [statement, key]);

  useEffect(() => { load(); }, [load]);
  return { data, loading, error, reload: load };
}

function useExport(statement, params) {
  const { exporting, startExport, endExport } = useExportLoading();
  const run = async (format) => {
    startExport(format);
    try { await ReportService.downloadBooksStatement(statement, format, params); }
    catch (e) { console.error(e); }
    finally { endExport(format); }
  };
  return {
    onExcelExport: () => run("excel"), onPdfExport: () => run("pdf"),
    excelLoading: exporting.excel, pdfLoading: exporting.pdf,
  };
}

function StatusMessage({ error }) {
  if (!error) return null;
  if (error === "disabled") {
    return (
      <div className="rounded-lg border border-border bg-muted/40 px-4 py-6 text-sm text-muted-foreground">
        <p className="font-semibold text-foreground">Double-entry books aren't switched on for your organisation yet.</p>
        <p className="mt-1">Your existing accounting pages (General Ledger, Profit &amp; Loss, Expenses) keep working as before.
          Contact support to have your history brought into the books.</p>
      </div>
    );
  }
  return (
    <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
      <AlertCircle className="h-4 w-4 shrink-0" /> {error}
    </div>
  );
}

function useMoney() {
  const { currencySymbol } = useLocalization();
  return (n) => fmtMoney(n, currencySymbol);
}

/** Layout for as-at statements: one date instead of a range. */
function AsOfLayout({ title, icon, description, asOf, setAsOf, exportProps, onRefresh, children }) {
  return (
    <ReportLayout title={title} icon={icon} description={description} showDates={false} onRefresh={onRefresh} {...exportProps}>
      <div className="flex items-center gap-2 text-sm">
        <span className="text-muted-foreground">As at</span>
        <Input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value || toISO(new Date()))} className="h-8 w-40 text-xs" />
      </div>
      {children}
    </ReportLayout>
  );
}

function RangeLayout({ title, icon, description, dates, exportProps, onRefresh, children }) {
  return (
    <ReportLayout
      title={title} icon={icon} description={description}
      startDate={dates.startDate} endDate={dates.endDate} preset={dates.preset}
      onPresetChange={dates.applyPreset} onStartChange={dates.setCustomStart} onEndChange={dates.setCustomEnd}
      onRefresh={onRefresh} {...exportProps}
    >
      {children}
    </ReportLayout>
  );
}

function BalancedBadge({ balanced }) {
  return balanced ? (
    <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600"><CheckCircle2 className="h-3.5 w-3.5" /> Balanced</span>
  ) : (
    <span className="inline-flex items-center gap-1 text-xs font-medium text-destructive"><AlertCircle className="h-3.5 w-3.5" /> Out of balance — contact support</span>
  );
}

/** Sectioned statement (balance sheet, income statement). */
function Sections({ sections, fmt, footer }) {
  return (
    <Card className="border border-border shadow-sm">
      <CardContent className="p-0">
        <Table>
          <TableBody>
            {sections.map((s) => (
              <SectionRows key={s.title} section={s} fmt={fmt} />
            ))}
            {footer}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function SectionRows({ section, fmt }) {
  return (
    <>
      <TableRow className="bg-muted/60 hover:bg-muted/60">
        <TableCell colSpan={3} className="px-4 py-2 text-xs font-bold capitalize text-muted-foreground">{section.title}</TableCell>
      </TableRow>
      {section.rows.length === 0 && (
        <TableRow><TableCell colSpan={3} className="px-4 py-2 text-sm text-muted-foreground">—</TableCell></TableRow>
      )}
      {section.rows.map((r) => (
        <TableRow key={`${r.code}-${r.name}`} className="hover:bg-accent">
          <TableCell className="w-20 px-4 py-2 font-mono text-xs text-muted-foreground">
            {r.code ? <Link className="hover:text-brand-primary hover:underline" to={`/accounting/books/ledger/${r.code}`}>{r.code}</Link> : ""}
          </TableCell>
          <TableCell className="px-4 py-2 text-sm">{r.name}</TableCell>
          <TableCell className="px-4 py-2 text-right text-sm tabular-nums">{fmt(r.amount)}</TableCell>
        </TableRow>
      ))}
      <TableRow className="border-b-2 border-border">
        <TableCell />
        <TableCell className="px-4 py-2 text-sm font-semibold">Total {section.title}</TableCell>
        <TableCell className="px-4 py-2 text-right text-sm font-semibold tabular-nums">{fmt(section.total)}</TableCell>
      </TableRow>
    </>
  );
}

function TotalRow({ label, value, fmt, strong }) {
  return (
    <TableRow className={cn(strong && "bg-brand-primary/5")}>
      <TableCell />
      <TableCell className="px-4 py-3 text-sm font-bold">{label}</TableCell>
      <TableCell className="px-4 py-3 text-right text-sm font-bold tabular-nums">{fmt(value)}</TableCell>
    </TableRow>
  );
}

// ── Pages ─────────────────────────────────────────────────────────────────────

export function BooksTrialBalance() {
  const fmt = useMoney();
  const [asOf, setAsOf] = useState(toISO(new Date()));
  const params = { as_of: asOf };
  const { data, loading, error, reload } = useStatement("trial-balance", params);
  return (
    <AsOfLayout title="Trial Balance" icon={Scale} asOf={asOf} setAsOf={setAsOf}
      exportProps={useExport("trial-balance", params)} onRefresh={reload}
      description="Every account's balance — debits must equal credits">
      <StatusMessage error={error} />
      {loading ? <ReportLoading /> : data && (
        <Card className="border border-border shadow-sm">
          <CardHeader className="pb-3 border-b border-border bg-muted/60 flex-row items-center justify-between">
            <CardTitle className="text-base">{data.rows.length} accounts</CardTitle>
            <BalancedBadge balanced={data.balanced} />
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/50 hover:bg-muted/50">
                  <TableHead className="px-4">Code</TableHead><TableHead className="px-4">Account</TableHead>
                  <TableHead className="px-4 text-right">Debit</TableHead><TableHead className="px-4 text-right">Credit</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.rows.map((r) => (
                  <TableRow key={r.code} className="hover:bg-accent">
                    <TableCell className="px-4 py-2 font-mono text-xs">
                      <Link className="hover:text-brand-primary hover:underline" to={`/accounting/books/ledger/${r.code}`}>{r.code}</Link>
                    </TableCell>
                    <TableCell className="px-4 py-2 text-sm">{r.name}</TableCell>
                    <TableCell className="px-4 py-2 text-right text-sm tabular-nums">{Number(r.debit) ? fmt(r.debit) : ""}</TableCell>
                    <TableCell className="px-4 py-2 text-right text-sm tabular-nums">{Number(r.credit) ? fmt(r.credit) : ""}</TableCell>
                  </TableRow>
                ))}
                <TableRow className="bg-muted/60 font-bold">
                  <TableCell /><TableCell className="px-4 py-3">Total</TableCell>
                  <TableCell className="px-4 py-3 text-right tabular-nums">{fmt(data.total_debit)}</TableCell>
                  <TableCell className="px-4 py-3 text-right tabular-nums">{fmt(data.total_credit)}</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </AsOfLayout>
  );
}

export function BooksBalanceSheet() {
  const fmt = useMoney();
  const [asOf, setAsOf] = useState(toISO(new Date()));
  const params = { as_of: asOf };
  const { data, loading, error, reload } = useStatement("balance-sheet", params);
  return (
    <AsOfLayout title="Balance Sheet" icon={Landmark} asOf={asOf} setAsOf={setAsOf}
      exportProps={useExport("balance-sheet", params)} onRefresh={reload}
      description="What the organisation owns, owes, and its equity">
      <StatusMessage error={error} />
      {loading ? <ReportLoading /> : data && (
        <>
          <BalancedBadge balanced={data.balanced} />
          <Sections sections={data.sections} fmt={fmt} footer={<>
            <TotalRow label="Total assets" value={data.total_assets} fmt={fmt} strong />
            <TotalRow label="Total liabilities & equity" value={data.total_liabilities_and_equity} fmt={fmt} strong />
          </>} />
        </>
      )}
    </AsOfLayout>
  );
}

export function BooksIncomeStatement() {
  const fmt = useMoney();
  const dates = useReportDates("month");
  const params = { start_date: dates.startDate, end_date: dates.endDate };
  const { data, loading, error, reload } = useStatement("income-statement", params);
  return (
    <RangeLayout title="Profit & Loss" icon={TrendingUp} dates={dates}
      exportProps={useExport("income-statement", params)} onRefresh={reload}
      description="Income collected and expenses paid in the period (cash basis)">
      <StatusMessage error={error} />
      {loading ? <ReportLoading /> : data && (
        <Sections sections={data.sections} fmt={fmt}
          footer={<TotalRow label="Net profit" value={data.net_profit} fmt={fmt} strong />} />
      )}
    </RangeLayout>
  );
}

export function BooksCashFlow() {
  const fmt = useMoney();
  const dates = useReportDates("month");
  const [monthly, setMonthly] = useState(false);
  const params = { start_date: dates.startDate, end_date: dates.endDate, ...(monthly ? { monthly: 1 } : {}) };
  const { data, loading, error, reload } = useStatement("cash-flow", params);
  const cols = data?.periods || [];

  const Row = ({ label, values, bold, muted }) => (
    <TableRow className={cn(bold && "bg-muted/40")}>
      <TableCell className={cn("px-4 py-2 text-sm whitespace-nowrap", bold && "font-semibold", muted && "pl-8")}>{label}</TableCell>
      {values.map((v, i) => (
        <TableCell key={i} className={cn("px-4 py-2 text-right text-sm tabular-nums whitespace-nowrap", bold && "font-semibold",
          Number(v) < 0 && "text-red-600")}>{fmt(v)}</TableCell>
      ))}
    </TableRow>
  );

  return (
    <RangeLayout title="Cash Flow Statement" icon={Waves} dates={dates}
      exportProps={useExport("cash-flow", params)} onRefresh={reload}
      description="Money in and out of cash, mobile money and bank accounts">
      <label className="flex items-center gap-2 text-sm text-muted-foreground">
        <input type="checkbox" checked={monthly} onChange={(e) => setMonthly(e.target.checked)} /> Month by month
      </label>
      <StatusMessage error={error} />
      {loading ? <ReportLoading /> : data && (
        <Card className="border border-border shadow-sm">
          <CardContent className="p-0 overflow-x-auto">
            <Table>
              {monthly && (
                <TableHeader>
                  <TableRow className="bg-muted/50 hover:bg-muted/50">
                    <TableHead className="px-4" />
                    {cols.map((p) => <TableHead key={p} className="px-4 text-right">{p}</TableHead>)}
                  </TableRow>
                </TableHeader>
              )}
              <TableBody>
                <Row label="Opening cash" values={data.opening_cash} bold />
                {data.sections.map((s) => (
                  <SectionCashRows key={s.title} section={s} Row={Row} />
                ))}
                <Row label="Net change in cash" values={data.net_change} bold />
                <Row label="Closing cash" values={data.closing_cash} bold />
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </RangeLayout>
  );
}

function SectionCashRows({ section, Row }) {
  return (
    <>
      <TableRow className="hover:bg-transparent">
        <TableCell colSpan={99} className="px-4 pt-4 pb-1 text-xs font-bold capitalize text-muted-foreground">{section.title}</TableCell>
      </TableRow>
      {section.rows.map((r) => <Row key={r.name} label={r.name} values={r.amounts} muted />)}
      <Row label={`Net ${section.title.toLowerCase()}`} values={section.totals} bold />
    </>
  );
}

export function BooksAccounts() {
  const fmt = useMoney();
  const [asOf, setAsOf] = useState(toISO(new Date()));
  const [search, setSearch] = useState("");
  const params = { as_of: asOf };
  const { data, loading, error, reload } = useStatement("accounts", params);
  const isAdmin = useIsBooksAdmin();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [notice, setNotice] = useState(null);
  const q = search.trim().toLowerCase();
  const accounts = (data?.accounts || []).filter((a) => !q || `${a.code} ${a.name}`.toLowerCase().includes(q));
  return (
    <AsOfLayout title="Chart of Accounts" icon={Library} asOf={asOf} setAsOf={setAsOf}
      exportProps={useExport("accounts", params)} onRefresh={reload}
      description="Every account in your books — open one to see its ledger">
      <StatusMessage error={error} />
      {notice && <p className="text-sm text-muted-foreground">{notice}</p>}
      <NewAccountDialog open={adding} onOpenChange={setAdding} onSaved={reload} />
      <EditAccountDialog account={editing} onOpenChange={(v) => !v && setEditing(null)} onSaved={reload} />
      {loading ? <ReportLoading /> : data && (
        <Card className="border border-border shadow-sm">
          <CardHeader className="pb-3 border-b border-border bg-muted/60 flex-row items-center justify-between gap-3">
            <CardTitle className="text-base">{accounts.length} accounts</CardTitle>
            <div className="flex items-center gap-2">
              <Input placeholder="Search…" value={search} onChange={(e) => setSearch(e.target.value)} className="h-8 w-44 text-xs" />
              {isAdmin && <Button size="sm" className="h-8" onClick={() => setAdding(true)}>New account</Button>}
            </div>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/50 hover:bg-muted/50">
                  <TableHead className="px-4">Code</TableHead><TableHead className="px-4">Account</TableHead>
                  <TableHead className="px-4">Type</TableHead><TableHead className="px-4 text-right">Balance</TableHead>
                  {isAdmin && <TableHead className="px-4" />}
                </TableRow>
              </TableHeader>
              <TableBody>
                {accounts.map((a) => (
                  <TableRow key={a.code} className={cn("hover:bg-accent", a.is_active === false && "opacity-50")}>
                    <TableCell className="px-4 py-2 font-mono text-xs">{a.code}</TableCell>
                    <TableCell className="px-4 py-2 text-sm">
                      <Link className="font-medium hover:text-brand-primary hover:underline" to={`/accounting/books/ledger/${a.code}`}>{a.name}</Link>
                      {a.is_system && <span className="ml-2 text-[10px] capitalize tracking-wide text-muted-foreground">system</span>}
                      {a.is_active === false && <span className="ml-2 text-[10px] capitalize tracking-wide text-muted-foreground">inactive</span>}
                    </TableCell>
                    <TableCell className="px-4 py-2 text-xs capitalize text-muted-foreground">{a.type}</TableCell>
                    <TableCell className="px-4 py-2 text-right text-sm tabular-nums">{fmt(a.balance)}</TableCell>
                    {isAdmin && (
                      <TableCell className="px-4 py-2 text-right whitespace-nowrap">
                        <button className="text-xs text-brand-primary hover:underline" onClick={() => setEditing(a)}>Edit</button>
                        {!a.is_system && a.is_active !== false && (
                          <button className="ml-3 text-xs text-destructive hover:underline" onClick={async () => {
                            try {
                              const res = await removeAccount(a);
                              if (res) { setNotice(`${a.code} ${res.result}.`); reload(); }
                            } catch (e) { setNotice(e?.response?.data?.detail || "Could not remove the account."); }
                          }}>Remove</button>
                        )}
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </AsOfLayout>
  );
}

export function BooksLedger() {
  const { code } = useParams();
  const fmt = useMoney();
  const dates = useReportDates("month");
  const params = { start_date: dates.startDate, end_date: dates.endDate };
  const statement = `ledger/${code}`;
  const { data, loading, error, reload } = useStatement(statement, params);
  const title = data ? `${data.account.code} ${data.account.name}` : `Account ${code}`;
  return (
    <RangeLayout title={title} icon={BookOpen} dates={dates} exportProps={useExport(statement, params)} onRefresh={reload}
      description="Account ledger with running balance">
      <StatusMessage error={error} />
      {loading ? <ReportLoading /> : data && (
        <Card className="border border-border shadow-sm">
          <CardContent className="p-0 overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/50 hover:bg-muted/50">
                  {["Date", "Description", "Reference", "Loan", "Debit", "Credit", "Balance"].map((h, i) => (
                    <TableHead key={h} className={cn("px-4", i >= 4 && "text-right")}>{h}</TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                <TableRow className="bg-muted/40">
                  <TableCell colSpan={6} className="px-4 py-2 text-sm font-semibold">Opening balance</TableCell>
                  <TableCell className="px-4 py-2 text-right text-sm font-semibold tabular-nums">{fmt(data.opening_balance)}</TableCell>
                </TableRow>
                {data.rows.map((r, i) => (
                  <TableRow key={i} className="hover:bg-accent">
                    <TableCell className="px-4 py-2 text-xs whitespace-nowrap">{fmtDate(r.date)}</TableCell>
                    <TableCell className="px-4 py-2 text-sm">{r.memo}{r.member && <span className="text-muted-foreground"> · {r.member}</span>}</TableCell>
                    <TableCell className="px-4 py-2 text-xs text-muted-foreground">{r.reference}</TableCell>
                    <TableCell className="px-4 py-2 font-mono text-xs">{r.loan_ref}</TableCell>
                    <TableCell className="px-4 py-2 text-right text-sm tabular-nums">{Number(r.debit) ? fmt(r.debit) : ""}</TableCell>
                    <TableCell className="px-4 py-2 text-right text-sm tabular-nums">{Number(r.credit) ? fmt(r.credit) : ""}</TableCell>
                    <TableCell className="px-4 py-2 text-right text-sm tabular-nums">{fmt(r.balance)}</TableCell>
                  </TableRow>
                ))}
                <TableRow className="bg-muted/60">
                  <TableCell colSpan={6} className="px-4 py-3 text-sm font-bold">Closing balance</TableCell>
                  <TableCell className="px-4 py-3 text-right text-sm font-bold tabular-nums">{fmt(data.closing_balance)}</TableCell>
                </TableRow>
              </TableBody>
            </Table>
            {data.truncated && <p className="px-4 py-2 text-xs text-amber-600">Showing the first 2,000 lines — narrow the date range to see the rest.</p>}
          </CardContent>
        </Card>
      )}
    </RangeLayout>
  );
}

const SOURCE_LABELS = {
  disbursement: "Disbursement", repayment: "Repayment", loan_close: "Loan close-out",
  rollover: "Rollover", expense: "Expense", manual: "Manual journal",
  transfer: "Transfer", capital: "Capital / drawing",
};
const STAFF_SOURCES = new Set(["manual", "transfer", "capital"]);

// Automatic entries (payouts, repayments, expenses…) the books couldn't record, with a button to record them again.
function PostingFailuresBanner({ onDone }) {
  const [failures, setFailures] = useState([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const load = useCallback(async () => {
    try { setFailures((await ReportService.getBooksStatement("posting-failures")).failures || []); }
    catch { setFailures([]); }
  }, []);
  useEffect(() => { load(); }, [load]);
  if (!failures.length && !message) return null;
  const retry = async () => {
    setBusy(true); setMessage(null);
    try {
      const res = await ReportService.sendBooks("post", "posting-failures/retry/");
      setMessage(res.still_failing.length
        ? `${res.posted} recorded. ${res.still_failing.length} still can't be: ${res.still_failing.map((f) => `${f.kind} #${f.source_id} (${f.error})`).join("; ")}`
        : `Done: ${res.posted} recorded in the books.`);
      await load(); onDone?.();
    } catch (e) { setMessage(e?.response?.data?.detail || "Could not record them."); }
    finally { setBusy(false); }
  };
  return (
    <div className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-500/10 dark:text-amber-200">
      {failures.length > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <span className="flex-1">
            {failures.length} automatic {failures.length === 1 ? "entry" : "entries"} couldn't be recorded in the books
            ({[...new Set(failures.map((f) => f.kind))].join(", ")}).
          </span>
          <button className="rounded-md bg-amber-600 px-3 py-1 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
            onClick={retry} disabled={busy}>{busy ? "Recording…" : "Record them now"}</button>
        </div>
      )}
      {message && <p className="mt-1 text-xs">{message}</p>}
    </div>
  );
}

export function BooksJournal() {
  const fmt = useMoney();
  const dates = useReportDates("month");
  const [sourceType, setSourceType] = useState("");
  const params = { start_date: dates.startDate, end_date: dates.endDate, ...(sourceType ? { source_type: sourceType } : {}) };
  const { data, loading, error, reload } = useStatement("journal", params);
  const isAdmin = useIsBooksAdmin();
  const [actionError, setActionError] = useState(null);
  const navigate = useNavigate();
  // Delete: a reversal on the entry's own date, so it drops out of every report and balance.
  // Reverse: a reversal dated today (the entry stays in the books up to today).
  const reverseEntry = async (e, deleting) => {
    const ask = deleting
      ? `Delete JE${e.id} "${e.memo}"? It will be cancelled on its own date (${fmtDate(e.date)}) and no longer count in any report or balance.`
      : `Reverse JE${e.id} "${e.memo}" as of today? A mirror-image entry dated today will be posted; the original stays for the record.`;
    if (!window.confirm(ask)) return;
    setActionError(null);
    try { await ReportService.sendBooks("post", `journal/${e.id}/reverse/`, deleting ? { on_original_date: true } : {}); reload(); }
    catch (err) { setActionError(err?.response?.data?.detail || "Could not change the entry."); }
  };
  return (
    <RangeLayout title="Journal" icon={ScrollText} dates={dates} exportProps={useExport("journal", params)} onRefresh={reload}
      description="Every entry in the books, newest first">
      <select value={sourceType} onChange={(e) => setSourceType(e.target.value)}
        className="h-8 w-48 rounded-md border border-input bg-background px-2 text-sm">
        <option value="">All entry types</option>
        {Object.entries(SOURCE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      {isAdmin && <PostingFailuresBanner onDone={reload} />}
      <StatusMessage error={error || actionError} />
      {loading ? <ReportLoading /> : data && (data.entries.length === 0 ? <EmptyState /> : (
        <div className="space-y-3">
          {data.entries.map((e) => (
            <Card key={e.id} className={cn("border border-border shadow-sm", e.is_reversed && "opacity-60")}>
              <CardHeader className="py-2 px-4 border-b border-border bg-muted/40 flex-row items-center justify-between gap-2">
                <div className="text-sm">
                  <span className="font-semibold">{fmtDate(e.date)}</span> · {e.memo}
                  {e.reference && <span className="text-muted-foreground"> · {e.reference}</span>}
                </div>
                <span className="text-xs text-muted-foreground">
                  {SOURCE_LABELS[e.source_type] || e.source_type}{e.reversal_of ? " · reversal" : ""}{e.is_reversed ? " · reversed" : ""} · JE{e.id}
                  {isAdmin && STAFF_SOURCES.has(e.source_type) && !e.reversal_of && !e.is_reversed && (
                    <>
                      <button className="ml-3 text-brand-primary hover:underline"
                        onClick={() => navigate("/accounting/books/manual-journal", { state: { edit: e } })}>Edit</button>
                      <button className="ml-3 text-destructive hover:underline" onClick={() => reverseEntry(e, true)}>Delete</button>
                      <button className="ml-3 text-muted-foreground hover:underline" onClick={() => reverseEntry(e, false)}>Reverse</button>
                    </>
                  )}
                </span>
              </CardHeader>
              <CardContent className="p-0">
                <Table>
                  <TableBody>
                    {e.lines.map((l, i) => (
                      <TableRow key={i} className="hover:bg-accent">
                        <TableCell className={cn("px-4 py-1.5 text-sm", Number(l.credit) && "pl-10")}>
                          <Link className="font-mono text-xs text-muted-foreground hover:underline" to={`/accounting/books/ledger/${l.code}`}>{l.code}</Link> {l.account}
                          {l.memo && <span className="text-xs text-muted-foreground"> · {l.memo}</span>}
                          {l.loan_ref && <span className="text-xs text-muted-foreground"> · {l.loan_ref}</span>}
                        </TableCell>
                        <TableCell className="w-36 px-4 py-1.5 text-right text-sm tabular-nums">{Number(l.debit) ? fmt(l.debit) : ""}</TableCell>
                        <TableCell className="w-36 px-4 py-1.5 text-right text-sm tabular-nums">{Number(l.credit) ? fmt(l.credit) : ""}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          ))}
          {data.truncated && <p className="text-xs text-amber-600">Showing the latest 500 entries — narrow the date range to see the rest.</p>}
        </div>
      ))}
    </RangeLayout>
  );
}
