import React, { useState, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { usePermissions } from '@/hooks/permissions/usePermissions';
import { useAuth } from '@/hooks/auth/useAuth';
import { useCurrency } from "@/hooks/useCurrency";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { formatTransactionDate } from "@/utils/localization";
import AgentHome from './AgentHome';
import DashboardService from '@/services/api/DashboardService';
import BranchCards from '@/components/dashboard/BranchCards';
import MyCollectionsCard from '@/components/dashboard/MyCollectionsCard';
import { useFeatures } from '@/contexts/features/FeaturesContext';
import { useTheme } from '@/contexts/theme/ThemeContext';
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import TransactionTypePill from "@/components/finance/TransactionTypePill";
import TransactionStatusPill from "@/components/finance/TransactionStatusPill";
import {
  TrendingUp,
  CheckCircle2,
  ClipboardCheck,
  Activity,
  Loader2,
  Calendar,
  FileText,
  Users,
  AlertTriangle,
  Wallet,
  ShieldAlert,
  CalendarX,
  Gauge,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import {
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';

// ── Brand colours ──────────────────────────────────────────────
// Charts are SVG and need real hex values, so they read the organisation's
// brand (Settings → Branding) from the theme rather than CSS classes.
// mix('#194335', '#ffffff', 0.4) → 40% of the way to white.
const mix = (a, b, t) => {
  const ch = (hex) => {
    const h = (hex || '').replace('#', '');
    const f = h.length === 3 ? h.split('').map((c) => c + c).join('') : h.slice(0, 6);
    return [0, 2, 4].map((i) => parseInt(f.slice(i, i + 2), 16) || 0);
  };
  const [x, y] = [ch(a), ch(b)];
  return '#' + x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, '0')).join('');
};

// Pie slices: primary, secondary, then lighter/blended shades of the two.
const pieColors = (p, s) => [p, s, mix(s, '#ffffff', 0.35), mix(s, '#ffffff', 0.6), mix(p, s, 0.5)];

const PERIODS = [
  { label: '7D', value: '7d' },
  { label: '1M', value: '1m' },
  { label: '3M', value: '3m' },
  { label: '6M', value: '6m' },
  { label: '1Y', value: '1y' },
];

const PERIOD_SLICE = { '7d': 1, '1m': 1, '3m': 3, '6m': 6, '1y': 12 };

// ── Custom area-chart tooltip ──────────────────────────────────
const CustomTooltip = ({ active, payload, label, fmt }) => {
  if (!active || !payload?.length) return null;
  return (
    <div style={{
      background: 'hsl(var(--card))',
      border: '1px solid hsl(var(--border))',
      borderRadius: 10,
      padding: '10px 14px',
      boxShadow: '0 4px 16px -2px rgba(0,0,0,0.13)',
      fontSize: 13,
      minWidth: 160,
    }}>
      <p style={{ fontWeight: 600, color: 'hsl(var(--foreground))', marginBottom: 8, fontSize: 12, textTransform: 'capitalize', letterSpacing: '0.05em' }}>{label}</p>
      {payload.map((entry) => (
        <div key={entry.dataKey} style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
          <span style={{ width: 8, height: 8, borderRadius: '50%', background: entry.color, display: 'inline-block', flexShrink: 0 }} />
          <span style={{ color: 'hsl(var(--muted-foreground))', flex: 1 }}>{entry.name}</span>
          <span style={{ fontWeight: 600, color: 'hsl(var(--foreground))' }}>{fmt(entry.value)}</span>
        </div>
      ))}
    </div>
  );
};

// ── Pie: % label rendered inside each slice ────────────────────
const RADIAN = Math.PI / 180;
const renderPieLabel = ({ cx, cy, midAngle, innerRadius, outerRadius, percent }) => {
  if (percent < 0.07) return null;
  const r = innerRadius + (outerRadius - innerRadius) * 0.55;
  return (
    <text
      x={cx + r * Math.cos(-midAngle * RADIAN)}
      y={cy + r * Math.sin(-midAngle * RADIAN)}
      fill="white"
      textAnchor="middle"
      dominantBaseline="central"
      fontSize={11}
      fontWeight={700}
    >
      {`${(percent * 100).toFixed(0)}%`}
    </text>
  );
};

// ── Helper: ordinal suffix ─────────────────────────────────────
const pluralise = (n, singular, plural) => `${n} ${n === 1 ? singular : (plural || singular + 's')}`;

// ── Stat card grid: a card with `to` opens the list behind its figure ─────────────────────────────────────────────
const StatGrid = ({ cards }) => (
  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
    {cards.map((stat, i) => {
      const Icon = stat.icon;
      return (
        <Card key={i} className={`relative border-border shadow-brand hover:shadow-brand-lg transition-shadow ${stat.to ? 'hover:border-brand-primary/40 focus-within:ring-2 focus-within:ring-brand-primary/40' : ''}`}>
          {stat.to && (
            <Link to={stat.to} aria-label={`${stat.title}: see the list`} className="absolute inset-0 rounded-[inherit] focus:outline-none" />
          )}
          <CardContent className="p-6">
            <div className="flex items-start justify-between gap-3">
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-muted-foreground truncate">{stat.title}</p>
                <p className="text-xs text-muted-foreground mt-0.5">{stat.subtitle}</p>
                <h3 className="text-2xl font-bold text-foreground mt-2 truncate">{stat.value}</h3>
                {/* Customer count context instead of % trend */}
                <p className="text-xs text-muted-foreground mt-1.5">
                  {stat.subvalueLabel && (
                    <span className="text-muted-foreground mr-1">{stat.subvalueLabel}</span>
                  )}
                  {stat.subTo ? (
                    <Link to={stat.subTo} aria-label={`${stat.subvalueLabel} ${stat.subvalue}: see the list`}
                      className="relative font-semibold text-brand-primary underline underline-offset-2 dark:text-brand-secondary">{stat.subvalue}</Link>
                  ) : (
                    <span className="font-semibold text-brand-primary dark:text-brand-secondary">{stat.subvalue}</span>
                  )}
                </p>
              </div>
              <Icon className="h-7 w-7 flex-shrink-0 text-brand-primary dark:text-brand-secondary" />
            </div>
          </CardContent>
        </Card>
      );
    })}
  </div>
);

// Optional sections an admin can switch on or off for the whole workspace.
const LAYOUT_DEFAULTS = { book_cards: false, portfolio_cards: false, recent_transactions: true };
const LAYOUT_OPTIONS = [
  { key: 'book_cards', label: 'Loan book and client cards', desc: 'Active balances, overdue loans, active and reactivated clients.' },
  { key: 'portfolio_cards', label: 'Portfolio cards', desc: 'Outstanding balance, portfolio at risk, arrears and collection rate.' },
  { key: 'recent_transactions', label: 'Recent transactions', desc: 'The latest money movements, at the bottom.' },
];

// Inline panel under the header (not a modal): ticks apply at once, for everyone.
const CustomizePanel = ({ layout, onChange, onClose, saving }) => (
  <Card className="border-brand-primary/40">
    <CardContent className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-foreground">Customize dashboard</p>
          <p className="text-xs text-muted-foreground">
            For everyone in this workspace. The four Today cards and the charts always show.
          </p>
        </div>
        <button type="button" onClick={onClose} className="text-muted-foreground hover:text-foreground" aria-label="Close">
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        {LAYOUT_OPTIONS.map((o) => (
          <label key={o.key} className="flex cursor-pointer items-start gap-2 rounded-lg border border-border px-3 py-2">
            <input type="checkbox" className="mt-0.5 accent-[var(--brand-primary,#14532d)]" disabled={saving}
              checked={!!layout[o.key]} onChange={(e) => onChange(o.key, e.target.checked)} />
            <span>
              <span className="block text-sm font-medium text-foreground">{o.label}</span>
              <span className="block text-xs text-muted-foreground">{o.desc}</span>
            </span>
          </label>
        ))}
      </div>
    </CardContent>
  </Card>
);

function DashboardPage() {
  const { user } = useAuth();
  const { fmt } = useCurrency();
  const localization = useLocalization();
  const { label } = useFeatures();
  const membersLabel = label('members', 'Members');
  const { brand } = useTheme();
  const BRAND_PRIMARY = brand?.primary || '#194335';
  const BRAND_SECONDARY = brand?.secondary || '#9AD147';
  const PIE_COLORS = pieColors(BRAND_PRIMARY, BRAND_SECONDARY);

  const [loading, setLoading]                 = useState(true);
  const [dashboardOverView, setDashboardOverview] = useState(null);
  const [recentTransactions, setRecentTransactions] = useState([]);
  const [dashboardCharts, setDashboardCharts] = useState(null);
  const [activePeriod, setActivePeriod]       = useState('3m');
  // Sections whose request failed — shown as an error banner, so a failed
  // load never passes for "no data yet" (KSh 0.00 everywhere).
  const [failed, setFailed]                   = useState([]);
  const [layout, setLayout]                   = useState(LAYOUT_DEFAULTS);
  const [customizing, setCustomizing]         = useState(false);
  const [savingLayout, setSavingLayout]       = useState(false);
  const isAdmin = user?.role === 'business_admin';
  const { hasPermission } = usePermissions();

  useEffect(() => {
    DashboardService.getLayout().then((l) => setLayout({ ...LAYOUT_DEFAULTS, ...l })).catch(() => {});
  }, []);

  const changeLayout = async (key, value) => {
    const previous = layout;
    setLayout({ ...layout, [key]: value });
    setSavingLayout(true);
    try { setLayout({ ...LAYOUT_DEFAULTS, ...(await DashboardService.updateLayout({ [key]: value })) }); }
    catch { setLayout(previous); }
    finally { setSavingLayout(false); }
  };

  const loadAll = () => {
    setFailed([]);
    fetchDashboardOverview();
    fetchRecentTransactions();
    fetchDashboardCharts();
  };

  useEffect(() => { loadAll(); }, []);

  // Live figures: refresh the cards every 2 minutes, quietly (no spinner).
  useEffect(() => {
    const id = setInterval(async () => {
      if (document.hidden) return;
      try { setDashboardOverview(await DashboardService.dashboardOverView()); } catch { /* keep last figures */ }
    }, 120000);
    return () => clearInterval(id);
  }, []);

  const markFailed = (section, e) => {
    console.error(e);
    setFailed((prev) => [...new Set([...prev, section])]);
  };

  const fetchRecentTransactions = async () => {
    try { setRecentTransactions(await DashboardService.recentTransactions()); }
    catch (e) { markFailed('recent transactions', e); }
  };

  const fetchDashboardOverview = async () => {
    try {
      setLoading(true);
      setDashboardOverview(await DashboardService.dashboardOverView());
    } catch (e) { markFailed('summary figures', e); }
    finally { setLoading(false); }
  };

  const fetchDashboardCharts = async () => {
    try { setDashboardCharts(await DashboardService.dashBoardCharts()); }
    catch (e) { markFailed('charts', e); }
  };

  // ── Pie data ────────────────────────────────────────────────
  const memberPieData = (dashboardCharts?.member_summary || []).map((item, i) => ({
    name:  item.month,
    value: item.active_members,
    color: PIE_COLORS[i % PIE_COLORS.length],
  }));

  // ── Area-chart data ─────────────────────────────────────────
  const allLoanData = useMemo(() =>
    (dashboardCharts?.loan_summary || []).map(item => ({
      month:     item.month,
      disbursed: parseFloat(item.disbursed)  || 0,
      collected: parseFloat(item.collected)  || 0,
    })),
  [dashboardCharts]);

  const loanData = useMemo(() => {
    const n = PERIOD_SLICE[activePeriod] ?? 3;
    return allLoanData.slice(-n);
  }, [allLoanData, activePeriod]);

  // ── Stat cards ──────────────────────────────────────────────
  // Backend should provide: today_disbursed, today_disbursed_count,
  //   today_due, today_due_count, today_collected, today_collected_count,
  //   total_overdue, total_overdue_count
  const ov = dashboardOverView || {};

  // Where each card leads: the list behind its figure, if this person may open it.
  const link = (perm, to) => (hasPermission(perm) ? to : undefined);
  const loansCard = (key) => link('loans.view', `/loan-applications?card=${key}`);
  const todayOnly = ov.today ? `?date_from=${ov.today}&date_to=${ov.today}` : '';

  const stats = [
    {
      title:    'Approved Loans',
      subtitle: 'Today',
      value:    fmt(ov.today_approved    ?? 0),
      subvalue: pluralise(ov.today_approved_count    ?? 0, 'client'),
      subvalueLabel: 'From',
      icon:     ClipboardCheck,
      to:       loansCard('approved_today'),
    },
    {
      title:    'Loans Disbursed',
      subtitle: 'Today',
      value:    fmt(ov.today_disbursed   ?? ov.total_disbursed   ?? 0),
      subvalue: pluralise(ov.today_disbursed_count   ?? ov.disbursed_count   ?? 0, 'client'),
      subvalueLabel: 'To',
      icon:     TrendingUp,
      to:       link('finance.view_disbursements', `/finance/disbursements${todayOnly}`),
    },
    {
      title:    'Loans Due',
      subtitle: 'Today',
      value:    fmt(ov.today_due         ?? ov.outstanding_balance ?? 0),
      subvalue: pluralise(ov.today_due_count         ?? ov.due_count         ?? 0, 'client'),
      subvalueLabel: 'From',
      icon:     Calendar,
      to:       loansCard('due_today'),
    },
    {
      title:    'Total Collected',
      subtitle: 'Today',
      value:    fmt(ov.today_collected   ?? ov.total_repaid       ?? 0),
      subvalue: pluralise(ov.today_collected_count   ?? ov.collected_count   ?? 0, 'client'),
      subvalueLabel: 'From',
      icon:     CheckCircle2,
      to:       link('finance.view_repayments', `/finance/repayments${todayOnly}`),
    },
  ];

  // ── The running book and clients (Customize → Loan book and client cards) ──────────────
  const bookStats = [
    { title: 'Active Balances', subtitle: 'Owed on running loans', value: fmt(ov.olb ?? 0),
      subvalue: pluralise(ov.olb_loans ?? 0, 'loan'), subvalueLabel: 'Across', icon: Wallet, to: loansCard('running') },
    { title: 'Overdue Loans', subtitle: 'Full balance of each', value: fmt(ov.overdue_loans_balance ?? 0),
      subvalue: pluralise(ov.overdue_loans_count ?? 0, 'loan'), subvalueLabel: 'On', icon: CalendarX, to: loansCard('overdue') },
    { title: `Active ${membersLabel}`, subtitle: 'Can take a loan', value: (ov.clients_active ?? 0).toLocaleString(),
      subvalue: (ov.clients_inactive ?? 0).toLocaleString(), subvalueLabel: 'Inactive:', icon: Users,
      to: link('members.view', '/members?status=Active'), subTo: link('members.view', '/members?status=Inactive') },
    { title: `Reactivated ${membersLabel}`, subtitle: 'This month', value: (ov.clients_reactivated ?? 0).toLocaleString(),
      subvalue: '', icon: CheckCircle2, to: link('members.view', '/members?reactivated=month') },
  ];

  // ── Portfolio cards (second row) ────────────────────────────
  const pct = (v) => (v === null || v === undefined ? '—' : `${Number(v).toFixed(1)}%`);
  const portfolioStats = [
    {
      title:    'Outstanding Loan Balance',
      subtitle: 'OLB · open loans',
      value:    fmt(ov.olb ?? ov.outstanding_balance ?? 0),
      subvalue: pluralise(ov.olb_loans ?? 0, 'loan'),
      subvalueLabel: 'Across',
      icon:     Wallet,
      to:       loansCard('running'),
    },
    {
      title:    'Portfolio at Risk',
      subtitle: 'PAR 30 · over 30 days late',
      value:    pct(ov.par30_pct ?? 0),
      subvalue: pct(ov.par1_pct ?? 0),
      subvalueLabel: 'PAR 1:',
      icon:     ShieldAlert,
      to:       loansCard('par30'),
    },
    {
      title:    'Total Arrears',
      subtitle: 'Past-due, unpaid',
      value:    fmt(ov.total_arrears ?? 0),
      subvalue: pluralise(ov.arrears_loans ?? 0, 'loan'),
      subvalueLabel: 'On',
      icon:     CalendarX,
      to:       loansCard('arrears'),
    },
    {
      title:    'Collection Rate',
      subtitle: 'Today · of amount due',
      value:    pct(ov.collection_rate_today),
      subvalue: pct(ov.collection_rate_month),
      subvalueLabel: 'This month:',
      icon:     Gauge,
      to:       link('reports.collections', '/reports/collections?view=expected&preset=today'),
    },
  ];

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary dark:text-brand-secondary" />
      </div>
    );
  }

  const periodLabel = {
    '7d': 'Last 7 days', '1m': 'Last month', '3m': 'Last 3 months',
    '6m': 'Last 6 months', '1y': 'Last 12 months',
  }[activePeriod];

  const chartBucketTotal = memberPieData.reduce((s, d) => s + d.value, 0);
  const pieTotals = dashboardCharts?.total_members ?? chartBucketTotal;

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="max-w-[1172px] mx-auto space-y-6">

        {/* ── Header ── */}
        <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-3xl font-bold text-brand-primary dark:text-brand-secondary">Dashboard</h1>
            <p className="text-muted-foreground mt-1">
              Welcome back, {user?.first_name || 'User'}! Here's what's happening today.
            </p>
          </div>
          {isAdmin && (
            <button type="button" onClick={() => setCustomizing((v) => !v)}
              className="flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-sm font-medium text-foreground hover:bg-accent">
              <SlidersHorizontal className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
              Customize
            </button>
          )}
        </div>

        {isAdmin && customizing && (
          <CustomizePanel layout={layout} onChange={changeLayout} onClose={() => setCustomizing(false)} saving={savingLayout} />
        )}

        {failed.length > 0 && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-3 text-sm text-destructive">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span className="flex-1 min-w-0">
              Couldn't load the dashboard {failed.join(', ')} — the figures below may be incomplete.
            </span>
            <button type="button" onClick={loadAll} className="font-semibold underline underline-offset-2">
              Retry
            </button>
          </div>
        )}

        {/* ── Stat Cards ── */}
        <StatGrid cards={stats} />

        {layout.book_cards && <StatGrid cards={bookStats} />}

        {/* ── Portfolio: OLB, PAR, arrears, collection rate ── */}
        {layout.portfolio_cards && <StatGrid cards={portfolioStats} />}

        {/* ── The staffer's own collections (field staff, not org-wide roles) ── */}
        {!['business_admin', 'auditor', 'investor'].includes(user?.role) && <MyCollectionsCard />}

        {/* ── Branches side by side (business admin, All Branches view) ── */}
        <BranchCards />

        {/* ── Charts Row ── */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">

          {/* ── Area Chart ── */}
          <Card className="lg:col-span-2 border-border">
            <CardHeader className="pb-2">
              <div className="flex items-start justify-between flex-wrap gap-3">
                <div>
                  <CardTitle className="flex items-center gap-2 text-lg">
                    <Activity className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                    Loan Disbursement & Collection Trends
                  </CardTitle>
                  <p className="text-xs text-muted-foreground mt-1">{periodLabel}</p>
                </div>
                {/* Period pills */}
                <div className="flex items-center gap-1 bg-muted rounded-lg p-1">
                  {PERIODS.map((p) => (
                    <button
                      key={p.value}
                      onClick={() => setActivePeriod(p.value)}
                      className={`px-3 py-1.5 rounded-md text-xs font-semibold transition-all focus:outline-none ${
                        activePeriod === p.value
                          ? 'bg-brand-primary text-white shadow-sm'
                          : 'text-muted-foreground hover:text-foreground hover:bg-card'
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              </div>
            </CardHeader>

            <CardContent>
              {loanData.length > 0 ? (
                <>
                  {/* Legend */}
                  <div className="flex items-center gap-5 mb-4">
                    {[
                      { label: 'Disbursed', color: BRAND_PRIMARY },
                      { label: 'Collected', color: BRAND_SECONDARY },
                    ].map(({ label, color }) => (
                      <span key={label} className="flex items-center gap-2 text-xs text-muted-foreground">
                        <span style={{ width: 12, height: 12, borderRadius: 3, background: color, display: 'inline-block' }} />
                        {label}
                      </span>
                    ))}
                  </div>

                  {/* The area chart — SVG gradients need hex, so these use the brand from the theme */}
                  <ResponsiveContainer width="100%" height={280}>
                    <AreaChart data={loanData} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                      <defs>
                        <linearGradient id="gradDisb" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%"   stopColor={BRAND_PRIMARY}   stopOpacity={0.25} />
                          <stop offset="100%" stopColor={BRAND_PRIMARY}   stopOpacity={0.03} />
                        </linearGradient>
                        <linearGradient id="gradColl" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%"   stopColor={BRAND_SECONDARY} stopOpacity={0.35} />
                          <stop offset="100%" stopColor={BRAND_SECONDARY} stopOpacity={0.03} />
                        </linearGradient>
                      </defs>

                      <CartesianGrid strokeDasharray="4 4" stroke="hsl(var(--border))" vertical={false} />
                      <XAxis
                        dataKey="month"
                        tick={{ fill: 'hsl(var(--muted-foreground))', fontSize: 12 }}
                        axisLine={false} tickLine={false} dy={6}
                      />
                      <YAxis
                        tick={{ fill: 'hsl(var(--muted-foreground))', fontSize: 11 }}
                        axisLine={false} tickLine={false}
                        tickFormatter={(v) => v >= 1000 ? `${(v / 1000).toFixed(0)}K` : v}
                        width={42}
                      />
                      <Tooltip content={<CustomTooltip fmt={fmt} />} />

                      {/* Collected behind so disbursed overlay is visible on top */}
                      <Area
                        type="monotone"
                        dataKey="collected"
                        name="Collected"
                        stroke={BRAND_SECONDARY}
                        strokeWidth={2.5}
                        fill="url(#gradColl)"
                        dot={{ r: 4, fill: 'white', stroke: BRAND_SECONDARY, strokeWidth: 2 }}
                        activeDot={{ r: 6, fill: BRAND_SECONDARY, strokeWidth: 0 }}
                        connectNulls
                      />
                      <Area
                        type="monotone"
                        dataKey="disbursed"
                        name="Disbursed"
                        stroke={BRAND_PRIMARY}
                        strokeWidth={2.5}
                        fill="url(#gradDisb)"
                        dot={{ r: 4, fill: 'white', stroke: BRAND_PRIMARY, strokeWidth: 2 }}
                        activeDot={{ r: 6, fill: BRAND_PRIMARY, strokeWidth: 0 }}
                        connectNulls
                      />
                    </AreaChart>
                  </ResponsiveContainer>

                  {loanData.length === 1 && (
                    <p className="text-xs text-center text-muted-foreground mt-2">
                      Only one month of data — select a wider period once more data is recorded.
                    </p>
                  )}
                </>
              ) : (
                <div className="h-[320px] flex flex-col items-center justify-center text-muted-foreground gap-2">
                  <Activity className="h-10 w-10 opacity-30" />
                  <p className="text-sm">No disbursement or collection data yet</p>
                  <p className="text-xs">Data appears once loans are disbursed or repayments recorded</p>
                </div>
              )}
            </CardContent>
          </Card>

          {/* ── Clients Distribution (donut) ── */}
          <Card className="border-border">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-lg">
                <Users className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
                {membersLabel} Distribution
              </CardTitle>
            </CardHeader>
            <CardContent>
              {memberPieData.length > 0 ? (
                <>
                  <div className="relative">
                    <ResponsiveContainer width="100%" height={220}>
                      <PieChart>
                        <Pie
                          data={memberPieData}
                          cx="50%" cy="50%"
                          innerRadius={62} outerRadius={96}
                          paddingAngle={2}
                          dataKey="value"
                          labelLine={false}
                          label={renderPieLabel}
                          startAngle={90} endAngle={-270}
                        >
                          {memberPieData.map((entry, i) => (
                            <Cell key={i} fill={entry.color} />
                          ))}
                        </Pie>
                        <Tooltip
                          contentStyle={{
                            backgroundColor: 'hsl(var(--card))',
                            border: '1px solid hsl(var(--border))',
                            borderRadius: 8,
                            boxShadow: '0 4px 6px -1px rgba(0,0,0,0.1)',
                            fontSize: 13,
                            color: 'hsl(var(--foreground))',
                          }}
                          formatter={(v, name) => [v, name]}
                        />
                      </PieChart>
                    </ResponsiveContainer>

                    {/* Centre total */}
                    <div style={{
                      position: 'absolute', top: '50%', left: '50%',
                      transform: 'translate(-50%, -50%)',
                      textAlign: 'center', pointerEvents: 'none',
                    }}>
                      <p className="text-2xl font-bold text-foreground">{pieTotals}</p>
                      <p className="text-xs text-muted-foreground leading-tight">Total<br />{membersLabel}</p>
                    </div>
                  </div>

                  {/* Legend rows with progress bar */}
                  <div className="mt-3 space-y-2.5">
                    {memberPieData.map((item, i) => {
                      const pct = pieTotals ? Math.round((item.value / pieTotals) * 100) : 0;
                      return (
                        <div key={i} className="flex items-center gap-3">
                          <div className="h-3 w-3 rounded-full flex-shrink-0" style={{ backgroundColor: item.color }} />
                          <span className="text-sm text-muted-foreground flex-1">{item.name}</span>
                          <div className="w-20 bg-muted rounded-full h-1.5 overflow-hidden">
                            <div className="h-1.5 rounded-full" style={{ width: `${pct}%`, backgroundColor: item.color }} />
                          </div>
                          <span className="text-xs text-muted-foreground w-8 text-right">{pct}%</span>
                          <span className="text-sm font-semibold text-foreground w-4 text-right">{item.value}</span>
                        </div>
                      );
                    })}
                  </div>
                </>
              ) : (
                <div className="h-[280px] flex items-center justify-center text-muted-foreground">
                  <p className="text-sm">No client data available</p>
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* ── Recent Transactions ── */}
        {layout.recent_transactions && <Card className="border-border">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-lg">
              <Activity className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
              Recent Transactions
            </CardTitle>
          </CardHeader>
          <CardContent>
            {recentTransactions.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="bg-brand-primary">
                      {['Date', 'Type', 'Amount', 'Description', 'Reference', 'Status'].map(h => (
                        <th key={h} className="text-left py-3 px-4 text-sm font-semibold text-white">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {recentTransactions.map((tx) => (
                      <tr key={tx.id} className="border-b border-border hover:bg-accent transition-colors">
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-3">
                            <Calendar className="h-4 w-4 flex-shrink-0 text-brand-primary dark:text-brand-secondary" />
                            {(() => {
                              const { date, time } = formatTransactionDate(tx.transaction_date, localization);
                              return (
                                <div className="leading-tight">
                                  <p className="text-sm font-medium text-foreground whitespace-nowrap">{date}</p>
                                  {time && <p className="text-xs text-muted-foreground">{time}</p>}
                                </div>
                              );
                            })()}
                          </div>
                        </td>
                        <td className="py-3 px-4">
                          <TransactionTypePill type={tx.transaction_type} />
                        </td>
                        <td className="py-3 px-4">
                          <span className="text-sm font-semibold text-foreground">{fmt(tx.amount)}</span>
                        </td>
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-2">
                            <FileText className="h-4 w-4 text-muted-foreground" />
                            <span className="text-sm text-muted-foreground">{tx.description || '—'}</span>
                          </div>
                        </td>
                        <td className="py-3 px-4">
                          <span className="text-sm font-mono text-muted-foreground">{tx.reference || '—'}</span>
                        </td>
                        <td className="py-3 px-4">
                          {/* Ledger entries are recorded money movements, so always completed. */}
                          <TransactionStatusPill status="completed" />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="py-8 text-center text-muted-foreground">
                <Activity className="w-8 mx-auto mb-2 opacity-50" />
                <p className="text-sm">No recent transactions</p>
              </div>
            )}
          </CardContent>
        </Card>}

      </div>
    </div>
  );
}

// Field agents get their own home — the organisation-wide totals below are
// refused to them by the backend (IsStaff excludes agents).
export default function StaffDashboardPage() {
  const { user } = useAuth();
  return user?.role === "agent" ? <AgentHome /> : <DashboardPage />;
}
