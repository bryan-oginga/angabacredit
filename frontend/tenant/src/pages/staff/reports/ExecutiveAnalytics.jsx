/**
 * pages/staff/reports/ExecutiveAnalytics.jsx
 *
 * Route: /reports/executive
 * The open loan book at a glance (loans/reports/executive/): four headline
 * figures, what is owed and the portfolio's status, monthly releases, one
 * ranking (officers / branches / products / clients) and PAR. The full pack —
 * PAR by group, schedule completion, loan cycles and every loan's figures —
 * is the PDF.
 *
 * Charts use the organisation's brand colours (Settings → Branding); orange
 * and red are kept for penalties and overdue. Every chart has a legend with
 * its figures, so no value depends on colour alone.
 */

import { useCallback, useEffect, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { AlertCircle, PieChart as PieIcon } from "lucide-react";
import ReportService from "@/services/api/ReportService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { BRAND_DEFAULTS, useTheme } from "@/contexts/theme/ThemeContext";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { OfficerFilterSelect } from "@/components/reports/OfficerFilterSelect";
import { cn } from "@/lib/utils";
import ReportLayout from "./ReportLayout";
import { EmptyState, ReportLoading, fmtMoney, HEAD_ROW, useExportLoading } from "./ReportUI";

const PARTS = ["principal", "interest", "fees", "penalties"];
const LABEL = { principal: "Principal", interest: "Interest", fees: "Fees", penalties: "Penalties" };
const WARN = { orange: "#eb6834", red: "#d03b3b" };

const num = (v) => Number(v || 0);
const short = (v) => {
  const n = num(v);
  for (const [d, s] of [[1e9, "B"], [1e6, "M"], [1e3, "K"]]) if (Math.abs(n) >= d) return `${+(n / d).toFixed(1)}${s}`;
  return n.toLocaleString();
};
const pct = (v) => `${num(v).toFixed(2)}%`;

// hex mixed toward white (share 1 = the colour, 0 = white)
const tint = (hex, share) => {
  const h = (hex || "#194335").replace("#", "");
  const c = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  return `#${c.map((v) => Math.round(255 - (255 - v) * share).toString(16).padStart(2, "0")).join("")}`;
};

function Tile({ label, value, sub, accent }) {
  return (
    <div className={cn("rounded-xl border px-5 py-4", accent ? "bg-brand-primary border-brand-primary" : "bg-card border-border")}>
      <p className={cn("text-[11px] font-bold uppercase tracking-wider", accent ? "text-white/70" : "text-muted-foreground")}>{label}</p>
      <p className={cn("mt-1.5 text-2xl font-bold tabular-nums", accent ? "text-white" : "text-brand-primary dark:text-brand-secondary")}>{value}</p>
      {sub && <p className={cn("mt-0.5 text-xs", accent ? "text-white/60" : "text-muted-foreground")}>{sub}</p>}
    </div>
  );
}

function Section({ title, sub, children, right }) {
  return (
    <Card className="border border-border shadow-sm">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base text-foreground">{title}</CardTitle>
            {sub && <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p>}
          </div>
          {right}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">{children}</CardContent>
    </Card>
  );
}

function Legend({ items, total, format }) {
  return (
    <ul className="space-y-2 text-sm">
      {items.map((it) => (
        <li key={it.label} className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: it.color }} />
          <span className="flex-1 text-foreground">{it.label}</span>
          <span className="tabular-nums text-foreground">{format(it.value)}</span>
          {total > 0 && <span className="w-14 text-right tabular-nums text-muted-foreground">{((it.value / total) * 100).toFixed(1)}%</span>}
        </li>
      ))}
    </ul>
  );
}

function ChartTip({ active, payload, label, format }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-border bg-popover px-3 py-2 text-xs shadow-md">
      {label != null && <p className="mb-1 font-semibold text-foreground">{label}</p>}
      {payload.map((p) => (
        <p key={p.dataKey ?? p.name} className="flex items-center gap-2 text-foreground">
          <span className="h-2 w-2 rounded-sm" style={{ background: p.color || p.payload?.fill }} />
          {p.name}: <span className="tabular-nums">{format(p.value)}</span>
        </p>
      ))}
    </div>
  );
}

function Donut({ items, centre, format }) {
  const live = items.filter((i) => i.value > 0);
  return (
    <div className="relative h-40 w-40 shrink-0">
      <ResponsiveContainer>
        <PieChart>
          <Pie data={live} dataKey="value" nameKey="label" innerRadius="64%" outerRadius="100%"
               stroke="var(--color-card, #fff)" strokeWidth={2} isAnimationActive={false}>
            {live.map((i) => <Cell key={i.label} fill={i.color} />)}
          </Pie>
          <Tooltip content={<ChartTip format={format} />} />
        </PieChart>
      </ResponsiveContainer>
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-sm font-bold text-foreground">{centre}</div>
    </div>
  );
}

function DataTable({ columns, rows }) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow className={HEAD_ROW}>
            {columns.map((c) => (
              <TableHead key={c.label} className={cn("px-3 py-2 text-[11px] font-semibold uppercase tracking-wider whitespace-nowrap", c.num && "text-right")}>{c.label}</TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r, i) => (
            <TableRow key={i} className="border-b border-border hover:bg-accent">
              {columns.map((c) => (
                <TableCell key={c.label} className={cn("px-3 py-2.5 text-sm whitespace-nowrap", c.num && "text-right tabular-nums")}>{c.get(r)}</TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

const RANKINGS = [
  ["officers", "Officers", "Officer"], ["branches", "Branches", "Branch"],
  ["products", "Products", "Product"], ["clients", "Top clients", "Client"],
];

export default function ExecutiveAnalytics() {
  const { currencySymbol: symbol } = useLocalization();
  const { brand = BRAND_DEFAULTS, isDarkMode } = useTheme() || {};
  const primary = brand?.primary || BRAND_DEFAULTS.primary;
  const secondary = brand?.secondary || BRAND_DEFAULTS.secondary;
  // A dark brand colour is lifted a little on the dark surface so the marks stay visible.
  const main = isDarkMode ? tint(primary, 0.7) : primary;
  const colors = { principal: main, interest: secondary, fees: tint(primary, 0.45), penalties: WARN.orange };
  const statusColor = { Current: main, Overdue: WARN.red, Overpaid: secondary };
  const money = (v) => fmtMoney(v, symbol);

  const [officerId, setOfficerId] = useState("");
  const [ranking, setRanking] = useState("officers");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const { exporting, startExport, endExport } = useExportLoading();
  const params = officerId ? { officer_id: officerId } : {};
  const paramsKey = JSON.stringify(params);

  const fetchData = useCallback(async () => {
    setLoading(true); setError(null);
    try { setData(await ReportService.getExecutiveAnalytics(JSON.parse(paramsKey))); }
    catch (e) { setData(null); setError(e?.response?.data?.detail || "Could not load the analytics."); }
    finally { setLoading(false); }
  }, [paramsKey]);
  useEffect(() => { fetchData(); }, [fetchData]);

  const handleExport = async (format) => {
    startExport(format);
    try { await ReportService.downloadExecutiveAnalytics(params, format); }
    catch (e) { console.error(e); setError(`${format === "pdf" ? "PDF" : "Excel"} download failed.`); }
    finally { endExport(format); }
  };

  const k = data?.kpis;
  const total = data?.total;
  const owed = total ? PARTS.map((p) => ({ label: LABEL[p], value: num(total[`out_${p}`]), color: colors[p] })) : [];
  const status = (data?.status || []).map((s) => ({ label: s.name, value: s.loans, color: statusColor[s.name] || main }));
  const months = (data?.monthly || []).map((m) => ({ name: m.name, recorded: num(m.recorded) }));
  const [key, , label] = RANKINGS.find(([r]) => r === ranking) || RANKINGS[0];
  const rows = data?.[key] || [];
  const top = rows.slice(0, 6).map((r) => ({ name: r.name, ...Object.fromEntries(PARTS.map((p) => [p, num(r[`out_${p}`])])) }));
  const axis = { tick: { fontSize: 11 }, stroke: "currentColor", className: "text-muted-foreground" };

  return (
    <ReportLayout
      title="Executive Analytics"
      icon={PieIcon}
      description={data ? `Open loan book as at ${data.as_of} · amounts in ${data.currency}` : "Open loan book snapshot"}
      showDates={false}
      onRefresh={fetchData}
      onExcelExport={() => handleExport("excel")}
      onPdfExport={() => handleExport("pdf")}
      excelLoading={exporting.excel}
      pdfLoading={exporting.pdf}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <OfficerFilterSelect value={officerId} onChange={(e) => setOfficerId(e.target.value)} />
        <p className="text-xs text-muted-foreground">
          The PDF has the full pack: PAR by branch, officer and product, schedule completion, loan cycles and every loan. Excel has the loan register.
        </p>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          <AlertCircle className="h-4 w-4 shrink-0" /> {error}
        </div>
      )}

      {loading ? <ReportLoading /> : !data ? null : data.kpis.loans === 0 ? (
        <EmptyState message="No open loans" sub="The analytics cover loans that are active or disbursed." />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="Outstanding" value={money(k.outstanding)} sub="Principal, interest, fees, penalties" accent />
            <Tile label="Open loans" value={k.loans.toLocaleString()} sub={`${money(k.recorded)} released`} />
            <Tile label="Overdue" value={money(k.overdue)} sub={`${k.overdue_loans} loans with a missed instalment`} />
            <Tile label="PAR 30" value={pct(k.par30_pct)} sub={`Schedule completion ${pct(k.completion_pct)}`} />
          </div>

          {data.reconciliation && (
            <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
              {data.reconciliation}
            </p>
          )}

          <div className="grid gap-6 lg:grid-cols-2">
            <Section title="What is owed" sub="Outstanding by component.">
              <div className="flex flex-col items-center gap-6 sm:flex-row">
                <Donut items={owed} centre={short(k.outstanding)} format={money} />
                <div className="w-full flex-1"><Legend items={owed} total={num(k.outstanding)} format={money} /></div>
              </div>
            </Section>
            <Section title="Portfolio status" sub="Current, overdue (an instalment missed) and overpaid loans.">
              <div className="flex flex-col items-center gap-6 sm:flex-row">
                <Donut items={status} centre={`${k.loans} loans`} format={(v) => `${v} loans`} />
                <div className="w-full flex-1"><Legend items={status} total={k.loans} format={(v) => `${v} loans`} /></div>
              </div>
            </Section>
          </div>

          <Section title="Monthly releases" sub="Principal of today's open loans, by the month they were released.">
            <div className="h-60">
              <ResponsiveContainer>
                <BarChart data={months} margin={{ top: 8, right: 8 }}>
                  <CartesianGrid vertical={false} stroke="var(--color-border, #e4e7e5)" strokeWidth={0.6} />
                  <XAxis dataKey="name" {...axis} />
                  <YAxis tickFormatter={short} {...axis} />
                  <Tooltip content={<ChartTip format={money} />} cursor={{ fill: "rgba(127,127,127,0.08)" }} />
                  <Bar dataKey="recorded" name="Recorded principal" fill={main} radius={[4, 4, 0, 0]} maxBarSize={40} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Section>

          <Section
            title="Who holds the book"
            sub="Ranked by recorded principal; bars show what is still owed. Exposure, not a performance score."
            right={(
              <div className="flex flex-wrap gap-1.5">
                {RANKINGS.map(([r, name]) => (
                  <button key={r} type="button" onClick={() => setRanking(r)}
                          className={cn("rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
                            ranking === r ? "bg-brand-primary text-white" : "bg-muted text-muted-foreground hover:bg-accent")}>
                    {name}
                  </button>
                ))}
              </div>
            )}
          >
            {top.length > 0 && (
              <div style={{ height: 40 + 36 * top.length }}>
                <ResponsiveContainer>
                  <BarChart data={top} layout="vertical" margin={{ left: 8, right: 16 }} barCategoryGap={8}>
                    <CartesianGrid horizontal={false} stroke="var(--color-border, #e4e7e5)" strokeWidth={0.6} />
                    <XAxis type="number" tickFormatter={short} {...axis} />
                    <YAxis type="category" dataKey="name" width={150} {...axis} />
                    <Tooltip content={<ChartTip format={money} />} cursor={{ fill: "rgba(127,127,127,0.08)" }} />
                    {PARTS.map((p, i) => (
                      <Bar key={p} dataKey={p} name={LABEL[p]} stackId="o" fill={colors[p]} stroke="var(--color-card, #fff)" strokeWidth={1}
                           radius={i === PARTS.length - 1 ? [0, 4, 4, 0] : 0} isAnimationActive={false} />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
            <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
              {PARTS.map((p) => (
                <span key={p} className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-sm" style={{ background: colors[p] }} />{LABEL[p]}
                </span>
              ))}
            </div>
            <DataTable
              columns={[{ label, get: (r) => r.name }, { label: "Loans", num: true, get: (r) => r.loans },
                { label: "Recorded principal", num: true, get: (r) => money(r.recorded) },
                { label: "Outstanding", num: true, get: (r) => money(r.outstanding) },
                { label: "Overdue", num: true, get: (r) => money(r.overdue) },
                { label: "Completion", num: true, get: (r) => pct(r.completion_pct) }]}
              rows={rows.slice(0, 10)}
            />
          </Section>

          <Section title="Portfolio at risk" sub={data.risk_summary}>
            <DataTable
              columns={[{ label: "Threshold", get: (r) => `PAR ${r}` },
                { label: "At-risk loans", num: true, get: (r) => `${total[`par${r}_loans`]} / ${total.loans}` },
                { label: "Principal at risk", num: true, get: (r) => money(total[`par${r}_principal`]) },
                { label: "Principal PAR", num: true, get: (r) => pct(total[`par${r}_principal_pct`]) },
                { label: "Full PAR", num: true, get: (r) => pct(total[`par${r}_full_pct`]) }]}
              rows={[1, 30, 60, 90]}
            />
          </Section>

          <p className="text-xs text-muted-foreground">
            Filters: branch — {data.filters.branch}; loan officer — {data.filters.officer}. {data.filters.scope}
          </p>
        </div>
      )}
    </ReportLayout>
  );
}
