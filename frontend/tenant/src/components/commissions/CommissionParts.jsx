// Shared pieces for the commission pages (staff Commissions, My Commissions, client portal).
import React, { useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Copy, Check, Share2 } from "lucide-react";
import { cn } from "@/lib/utils";

export const STATUS_STYLES = {
  pending:  "bg-amber-100 text-amber-700 border-amber-200",
  partial:  "bg-blue-100 text-blue-700 border-blue-200",
  paid:     "bg-brand-primary/10 text-brand-primary border-brand-primary/20",
  reversed: "bg-muted text-muted-foreground border-border line-through",
};

export function StatusPill({ status, label }) {
  return (
    <span className={cn("inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold", STATUS_STYLES[status])}>
      {label || status}
    </span>
  );
}

export function StatTile({ label, value, icon: Icon, hint, tone = "default" }) {
  return (
    <div className="rounded-xl border border-border bg-card px-4 py-3.5">
      <div className="mb-1.5 flex items-center gap-2">
        {Icon && <Icon className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />}
        <p className="text-[11px] font-bold capitalize tracking-wide text-muted-foreground">{label}</p>
      </div>
      <p className={cn("text-xl font-bold tabular-nums",
        tone === "amber" ? "text-amber-600" : tone === "brand" ? "text-brand-primary dark:text-brand-secondary" : "text-foreground")}>
        {value}
      </p>
      {hint && <p className="mt-0.5 text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

export const thisMonth = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};

export function shiftMonth(month, delta) {
  const [y, m] = month.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export const monthLabel = (month, short = false) =>
  new Date(`${month}-01T00:00:00`).toLocaleDateString("en-US", { month: short ? "short" : "long", year: "numeric" });

export const fmtDate = (dt) =>
  dt ? new Date(dt).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—";

// The earner's personal sign-up link: copy, or share on WhatsApp.
export function InviteLinkCard({ link, code, amountText, codeLabel = "Your referral code" }) {
  const [copied, setCopied] = useState(false);
  if (!link) return null;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch { /* clipboard blocked; the link is still selectable */ }
  };
  const share = `https://wa.me/?text=${encodeURIComponent(`Join using my link: ${link}`)}`;
  return (
    <Card className="border-border shadow-sm">
      <CardContent className="space-y-3 pt-5">
        <div>
          <p className="text-sm font-semibold text-foreground">Invite new clients</p>
          <p className="text-xs text-muted-foreground">
            Share your link. When someone signs up with it you're credited{amountText ? ` and earn ${amountText}` : ""}.
          </p>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input readOnly value={link} className="h-9 font-mono text-xs" onFocus={(e) => e.target.select()} />
          <div className="flex gap-2">
            <Button type="button" variant="outline" className="h-9 gap-1.5" onClick={copy}>
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "Copied" : "Copy"}
            </Button>
            <Button asChild className="h-9 gap-1.5 bg-brand-primary text-white hover:bg-brand-primary/90">
              <a href={share} target="_blank" rel="noreferrer"><Share2 className="h-3.5 w-3.5" /> WhatsApp</a>
            </Button>
          </div>
        </div>
        {code && (
          <p className="text-xs text-muted-foreground">
            {codeLabel}: <span className="font-mono font-semibold text-foreground">{code}</span>. People can also type it in "Who referred you?".
          </p>
        )}
      </CardContent>
    </Card>
  );
}
