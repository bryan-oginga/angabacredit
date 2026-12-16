// What a staff member (My Commissions) or a client (portal → Commissions) sees of
// their own earnings. Same API shape for both: commissions/mine/ and portal/commissions/.
import React, { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Loader2, AlertCircle, Handshake, Wallet, CheckCircle2, Users, Target, Gift, Share2, UserPlus, BadgeCheck, Coins } from "lucide-react";
import { useCurrency } from "@/hooks/useCurrency";
import { InviteLinkCard, StatTile, StatusPill, fmtDate, monthLabel } from "./CommissionParts";

const WAITING_TEXT = {
  first_loan: "Waiting for their first loan",
  activation: "Waiting for activation",
};

// The headline offer: what they earn, and how in three steps.
function EarnBanner({ amount, isStaff, trigger, perTarget }) {
  const paidWhen = trigger === "activation" ? "Their account is approved" : "They get their first loan";
  const steps = [
    { icon: Share2, title: "Share your link", text: isStaff ? "Or register them yourself" : "WhatsApp, SMS, anywhere" },
    { icon: UserPlus, title: "They sign up", text: "Using your link or code" },
    { icon: BadgeCheck, title: paidWhen, text: perTarget ? `Every ${perTarget} earns ${amount}` : `You earn ${amount}` },
  ];
  return (
    <div className="rounded-2xl bg-gradient-to-br from-brand-primary to-brand-accent px-5 py-4 text-white shadow-sm sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <p className="flex items-center gap-1.5 text-[11px] font-bold capitalize text-brand-secondary">
            <Gift className="h-3.5 w-3.5" /> Invite &amp; earn
          </p>
          <h2 className="text-base font-bold sm:text-lg">
            Earn <span className="text-brand-secondary">{amount}</span> for every{" "}
            {perTarget ? `${perTarget} ${isStaff ? "new clients" : "friends"}` : isStaff ? "new client" : "friend"} you bring in
          </h2>
        </div>
      </div>

      {/* Three-step graphic: numbered rings joined by a dashed line. */}
      <ol className="relative mt-4 grid grid-cols-3">
        <span aria-hidden className="absolute left-[16.67%] right-[16.67%] top-4 border-t-2 border-dashed border-white/30" />
        {steps.map(({ icon: Icon, title, text }, i) => (
          <li key={title} className="relative flex flex-col items-center px-1 text-center">
            <span className="flex h-8 w-8 items-center justify-center rounded-full border-2 border-brand-secondary bg-brand-primary text-sm font-extrabold text-brand-secondary">
              {i + 1}
            </span>
            <p className="mt-2 flex items-center gap-1 text-xs font-semibold sm:text-sm">
              <Icon className="hidden h-3.5 w-3.5 shrink-0 text-brand-secondary sm:block" />{title}
            </p>
            <p className="text-[11px] text-white/65">{text}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function OwnCommissions({ load, audience }) {
  const { fmt } = useCurrency();
  const money = (v) => fmt(v, { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const isStaff = audience === "staff";

  useEffect(() => {
    load().then(setData).catch(() => setError("Couldn't load your commissions. Please try again."));
  }, [load]);

  if (error) {
    return (
      <Card className="border-red-200"><CardContent className="flex items-center gap-2 pt-6 text-red-600">
        <AlertCircle className="h-5 w-5" />{error}
      </CardContent></Card>
    );
  }
  if (!data) {
    return <div className="flex h-[50vh] items-center justify-center"><Loader2 className="h-7 w-7 animate-spin text-brand-primary" /></div>;
  }

  const s = data.settings;
  // New-client commission (with its banner, target and invite link), and for
  // staff the separate loan-cleared commission. Either can be on alone.
  const enabled = isStaff ? s.staff_enabled : s.client_enabled;
  const clearedOn = isStaff && !!s.loan_cleared_enabled;
  const interestOn = isStaff && !!s.interest_enabled && Number(s.interest_percent) > 0;
  const perLoanLabel = s.loan_cleared_type === "percent"
    ? `${Number(s.loan_cleared_amount)}% of the loan`
    : money(s.loan_cleared_amount);
  const perClient = isStaff ? s.staff_amount : s.client_amount;
  const perClientType = isStaff ? s.staff_type : s.client_type;
  const perClientLabel = perClientType === "percent"
    ? `${Number(perClient)}% of their first loan`
    : money(perClient);
  const target = isStaff ? s.staff_target : 0;
  // Referral target: the amount is paid once per this many new clients (0 = per client).
  const perTarget = (isStaff ? s.staff_per_target : s.client_per_target) || 0;
  const progress = data.target_progress ?? 0;
  const monthClients = data.this_month?.clients ?? 0;
  const monthCleared = data.this_month?.loans_cleared ?? 0;
  const monthHint = [
    enabled || monthClients ? `${monthClients} new client${monthClients === 1 ? "" : "s"}` : null,
    clearedOn || monthCleared ? `${monthCleared} loan${monthCleared === 1 ? "" : "s"} cleared` : null,
  ].filter(Boolean).join(" · ");

  return (
    <div className="space-y-5">
      {enabled ? (
        <EarnBanner
          amount={perClientLabel}
          isStaff={isStaff}
          trigger={s.trigger}
          perTarget={perTarget}
        />
      ) : !clearedOn && !interestOn && (
        <p className="text-sm text-muted-foreground">Commissions are switched off right now. What you already earned is below.</p>
      )}

      {clearedOn && (
        <Card className="border-border shadow-sm">
          <CardContent className="flex items-center gap-3 py-4">
            <BadgeCheck className="h-6 w-6 shrink-0 text-brand-primary dark:text-brand-secondary" />
            <div>
              <p className="text-sm font-semibold text-foreground">
                Earn {perLoanLabel} for every loan cleared
              </p>
              <p className="text-xs text-muted-foreground">
                Follow up the loans assigned to you. When the client fully repays, the commission is yours.
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      {interestOn && (
        <Card className="border-border shadow-sm">
          <CardContent className="flex items-center gap-3 py-4">
            <Coins className="h-6 w-6 shrink-0 text-brand-primary dark:text-brand-secondary" />
            <div>
              <p className="text-sm font-semibold text-foreground">
                Earn {Number(s.interest_percent)}% of the interest your loans collect
              </p>
              <p className="text-xs text-muted-foreground">
                Every time a client on a loan assigned to you pays, your share of the interest is credited to you at once.
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="This month" value={money(data.this_month?.earned)} icon={Handshake} tone="brand"
          hint={monthHint} />
        <StatTile label="Total earned" value={money(data.totals.earned)} icon={Wallet} />
        <StatTile label="Paid to you" value={money(data.totals.paid)} icon={CheckCircle2} />
        <StatTile label="Still owed" value={money(data.totals.pending)} icon={Wallet} tone="amber" />
      </div>

      {enabled && perTarget > 0 && (
        <Card className="border-border shadow-sm">
          <CardContent className="space-y-2 pt-5">
            <div className="flex items-center justify-between">
              <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
                <Target className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                Next {perClientLabel}
              </p>
              <span className="text-sm font-bold tabular-nums">{progress} / {perTarget}</span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
              <div className="h-full rounded-full bg-brand-primary transition-all" style={{ width: `${(progress / perTarget) * 100}%` }} />
            </div>
            <p className="text-xs text-muted-foreground">
              {perTarget - progress} more new {perTarget - progress === 1 ? "client" : "clients"} to earn {perClientLabel}.
            </p>
          </CardContent>
        </Card>
      )}

      {isStaff && enabled && target > 0 && (
        <Card className="border-border shadow-sm">
          <CardContent className="space-y-2 pt-5">
            <div className="flex items-center justify-between">
              <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
                <Target className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                {monthLabel(data.period)} target
              </p>
              <span className="text-sm font-bold tabular-nums">{Math.min(monthClients, target)} / {target}</span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
              <div className="h-full rounded-full bg-brand-primary transition-all" style={{ width: `${Math.min(100, (monthClients / target) * 100)}%` }} />
            </div>
            <p className="text-xs text-muted-foreground">
              {monthClients >= target ? "Target met. Your bonus has been added." : `${target - monthClients} more to earn the bonus.`}
            </p>
          </CardContent>
        </Card>
      )}

      {enabled && (
        <InviteLinkCard link={data.registration_link} code={data.code} amountText={money(perClient)}
          codeLabel={isStaff ? "Your staff code" : "Your referral code"} />
      )}

      {!isStaff && data.referred?.length > 0 && (
        <Card className="border-border shadow-sm">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base"><Users className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />People you referred</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader><TableRow className="bg-brand-primary hover:bg-brand-primary">
                <TableHead className="text-white">Name</TableHead>
                <TableHead className="text-white">Joined</TableHead>
                <TableHead className="text-white">Commission</TableHead>
              </TableRow></TableHeader>
              <TableBody>
                {data.referred.map((r, i) => (
                  <TableRow key={i}>
                    <TableCell className="font-medium">{r.name}</TableCell>
                    <TableCell>{fmtDate(r.joined_at)}</TableCell>
                    <TableCell className="text-xs">
                      {r.commission === "earned" ? <StatusPill status="paid" label="Earned" />
                        : r.commission === "counted" ? <StatusPill status="paid" label="Counted" />
                        : r.commission === "cancelled" ? <StatusPill status="reversed" label="Cancelled" />
                        : <span className="text-muted-foreground">{WAITING_TEXT[s.trigger] || "Waiting"}</span>}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <Card className="border-border shadow-sm">
        <CardHeader className="pb-2"><CardTitle className="text-base">Commissions</CardTitle></CardHeader>
        <CardContent className="p-0">
          {data.commissions.length === 0 ? (
            <div className="flex flex-col items-center gap-2 py-10 text-center">
              <Handshake className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
              <p className="text-sm text-muted-foreground">Nothing earned yet.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader><TableRow className="bg-brand-primary hover:bg-brand-primary">
                  <TableHead className="text-white">Date</TableHead>
                  <TableHead className="text-white">For</TableHead>
                  <TableHead className="text-right text-white">Amount</TableHead>
                  <TableHead className="text-right text-white">Paid</TableHead>
                  <TableHead className="text-white">Status</TableHead>
                </TableRow></TableHeader>
                <TableBody>
                  {data.commissions.map((c) => (
                    <TableRow key={c.id}>
                      <TableCell className="whitespace-nowrap">{fmtDate(c.created_at)}</TableCell>
                      <TableCell>
                        {c.kind === "target_bonus" || c.kind === "referral_target" ? c.note || c.kind_display : c.referred_member?.name}
                        {c.kind === "referral" && Number(c.amount) === 0 && c.note && <span className="ml-1 text-[11px] text-muted-foreground">· {c.note.toLowerCase()}</span>}
                        {c.kind === "loan_cleared" && <span className="ml-1 text-[11px] text-muted-foreground">· loan cleared</span>}
                        {c.kind === "interest" && <span className="ml-1 text-[11px] text-muted-foreground">· {c.note || "interest collected"}</span>}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{money(c.amount)}</TableCell>
                      <TableCell className="text-right tabular-nums">{money(c.paid_amount)}</TableCell>
                      <TableCell>{c.kind === "referral" && Number(c.amount) === 0
                        ? (c.status === "reversed" ? <StatusPill status="reversed" label={c.status_display} /> : <StatusPill status="paid" label="Counted" />)
                        : <StatusPill status={c.status} label={c.status_display} />}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      {data.payouts.length > 0 && (
        <Card className="border-border shadow-sm">
          <CardHeader className="pb-2"><CardTitle className="text-base">Payments received</CardTitle></CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader><TableRow className="bg-brand-primary hover:bg-brand-primary">
                <TableHead className="text-white">Date</TableHead>
                <TableHead className="text-white">Method</TableHead>
                <TableHead className="text-white">Reference</TableHead>
                <TableHead className="text-right text-white">Amount</TableHead>
              </TableRow></TableHeader>
              <TableBody>
                {data.payouts.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell>{fmtDate(p.paid_at)}</TableCell>
                    <TableCell>{p.method}</TableCell>
                    <TableCell className="font-mono text-xs">{p.reference || "—"}</TableCell>
                    <TableCell className="text-right tabular-nums">{money(p.amount)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
