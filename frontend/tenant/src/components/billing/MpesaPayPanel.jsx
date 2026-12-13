import React, { useEffect, useRef, useState } from "react";
import { Smartphone, Building2, Copy, Check, Loader2, CheckCircle2, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import BillingService from "@/services/api/BillingService";

const PROMPT_POLL_MS = 4000;
const PROMPT_MAX_POLLS = 30; // 2 minutes
const PAYBILL_POLL_MS = 7000;

function CopyRow({ label, value, big }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(String(value));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked — the value is on screen anyway */
    }
  };
  return (
    <div className="flex items-center justify-between gap-3 py-3 border-b border-border last:border-b-0">
      <span className="text-sm text-muted-foreground">{label}</span>
      <div className="flex items-center gap-2">
        <span className={cn("font-mono font-bold text-foreground tracking-wide", big ? "text-lg" : "text-sm")}>
          {value}
        </span>
        <button
          type="button"
          onClick={copy}
          title={`Copy ${label.toLowerCase()}`}
          className="text-muted-foreground hover:text-brand-primary transition-colors"
        >
          {copied ? <Check className="h-4 w-4 text-brand-primary" /> : <Copy className="h-4 w-4" />}
        </button>
      </div>
    </div>
  );
}

/**
 * Pay one invoice by M-Pesa: an STK prompt to a phone, or the paybill with the
 * lender's account number. Either way it waits for the payment to land and
 * calls onPaid(). The prompt is always for the full balance (no part
 * payments). If a short amount still lands via the paybill, it's shown with
 * what's left and onPaid() refreshes the page.
 *
 * props: invoice { id, invoice_number, amount_due, amount_paid?, balance_due? }, paybill,
 *        accountNumber, stkEnabled, defaultPhone, sym, onPaid
 */
export default function MpesaPayPanel({ invoice, paybill, accountNumber, stkEnabled, defaultPhone, sym = "KSh", onPaid }) {
  const [tab, setTab] = useState(stkEnabled ? "prompt" : "paybill");
  const [phone, setPhone] = useState(defaultPhone || "");
  const [state, setState] = useState("idle"); // idle | sending | waiting | failed | paid | part
  const [message, setMessage] = useState(null);
  const [checking, setChecking] = useState(false);
  const paidRef = useRef(false);
  const pollRef = useRef(null);

  useEffect(() => () => clearInterval(pollRef.current), []);

  const fmt = (n) => `${sym} ${Number(n || 0).toLocaleString("en-KE", { maximumFractionDigits: 2 })}`;
  const total = Number(invoice?.amount_due || 0);
  const alreadyPaid = Number(invoice?.amount_paid || 0);
  const balance = invoice?.balance_due != null ? Number(invoice.balance_due) : total;
  // Always the full balance, in whole shillings — subscriptions aren't paid in parts.
  const amount = Math.ceil(balance);
  const amountValid = amount >= 1;
  const amountText = fmt(amount);
  const [partResult, setPartResult] = useState(null); // { paid, balance } after a part payment
  const paidSoFarRef = useRef(alreadyPaid);

  const markPaid = () => {
    if (paidRef.current) return;
    paidRef.current = true;
    setState("paid");
    setTimeout(() => onPaid?.(), 1600);
  };

  const markPart = (paid, left) => {
    paidSoFarRef.current = paid;
    setPartResult({ paid, balance: left });
    setState("part");
    setTimeout(() => onPaid?.(), 4000);
  };

  // true = paid in full; "part" = a new part payment landed (shown); false = nothing yet.
  const invoicePaid = async () => {
    try {
      const inv = (await BillingService.getInvoice(invoice.id)).data?.data;
      if (inv?.is_paid) return true;
      const paid = Number(inv?.amount_paid || 0);
      if (paid > paidSoFarRef.current + 0.5) {
        markPart(paid, Number(inv?.balance_due || 0));
        return "part";
      }
      return false;
    } catch {
      return false;
    }
  };

  // Paybill: watch the invoice while this tab is open — the payment applies itself.
  useEffect(() => {
    if (tab !== "paybill" || state === "paid" || state === "part") return;
    const id = setInterval(async () => {
      if ((await invoicePaid()) === true) markPaid();
    }, PAYBILL_POLL_MS);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, state, invoice?.id]);

  const sendPrompt = async () => {
    setState("sending");
    setMessage(null);
    try {
      const res = await BillingService.sendMpesaPrompt(invoice.id, phone.trim(), amount);
      const checkoutId = res.data?.data?.checkout_request_id;
      setState("waiting");
      let polls = 0;
      clearInterval(pollRef.current);
      const id = setInterval(async () => {
        polls += 1;
        try {
          const st = (await BillingService.checkMpesaStatus(checkoutId)).data?.data;
          if (st?.is_successful) {
            clearInterval(id);
            if (st.invoice_paid === false) markPart(Number(st.amount_paid || 0), Number(st.balance_due || 0));
            else markPaid();
            return;
          }
          if (st?.is_terminal) {
            clearInterval(id);
            setState("failed");
            setMessage(st.result_description || "The payment wasn't completed.");
            return;
          }
        } catch {
          /* keep polling through a network blip */
        }
        if (polls >= PROMPT_MAX_POLLS) {
          clearInterval(id);
          setState("failed");
          setMessage("We didn't get a confirmation yet. If you paid, it will show shortly — or pay via Paybill.");
        }
      }, PROMPT_POLL_MS);
      pollRef.current = id;
    } catch (err) {
      setState("failed");
      setMessage(err?.response?.data?.message ?? "Couldn't send the prompt. Try again or pay via Paybill.");
    }
  };

  const checkNow = async () => {
    setChecking(true);
    const got = await invoicePaid();
    if (got === true) markPaid();
    else if (!got) setMessage("Not received yet — M-Pesa can take a minute. We'll keep checking.");
    setChecking(false);
  };

  if (state === "paid") {
    return (
      <div className="flex flex-col items-center text-center py-8 gap-3">
        <CheckCircle2 className="h-11 w-11 text-brand-primary dark:text-brand-secondary" />
        <div>
          <p className="text-lg font-bold text-foreground">Payment received</p>
          <p className="text-sm text-muted-foreground">{invoice.invoice_number} is paid. Updating your billing…</p>
        </div>
      </div>
    );
  }

  if (state === "part" && partResult) {
    return (
      <div className="flex flex-col items-center text-center py-8 gap-3">
        <CheckCircle2 className="h-11 w-11 text-brand-primary dark:text-brand-secondary" />
        <div className="space-y-1">
          <p className="text-lg font-bold text-foreground">Part payment received</p>
          <p className="text-sm text-muted-foreground">
            Paid {fmt(partResult.paid)} of {fmt(total)} on {invoice.invoice_number}.
          </p>
          <p className="text-sm font-semibold text-foreground">Balance {fmt(partResult.balance)}</p>
          <p className="text-xs text-muted-foreground">We've sent you a receipt. Pay the balance any time before the due date.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="border-b border-border pb-4 space-y-3">
        <div className="flex items-end justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              {alreadyPaid > 0 ? "Balance" : "Amount due"}
            </p>
            <p className="text-3xl font-bold text-brand-primary dark:text-brand-secondary">{fmt(balance)}</p>
            {alreadyPaid > 0 && (
              <p className="text-xs text-muted-foreground">Paid {fmt(alreadyPaid)} of {fmt(total)}</p>
            )}
          </div>
          <p className="font-mono text-xs text-muted-foreground">{invoice.invoice_number}</p>
        </div>
      </div>

      {/* Method switch — only when both ways are available */}
      {stkEnabled && (
      <div className="grid grid-cols-2 gap-2 rounded-xl bg-muted p-1">
        {(
          <button
            type="button"
            onClick={() => { setTab("prompt"); setMessage(null); }}
            className={cn(
              "flex items-center justify-center gap-2 h-10 rounded-lg text-sm font-semibold transition-all",
              tab === "prompt" ? "bg-card text-brand-primary shadow-sm" : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Smartphone className="h-4 w-4" /> M-Pesa prompt
          </button>
        )}
        <button
          type="button"
          onClick={() => { setTab("paybill"); setMessage(null); }}
          className={cn(
            "flex items-center justify-center gap-2 h-10 rounded-lg text-sm font-semibold transition-all",
            tab === "paybill" ? "bg-card text-brand-primary shadow-sm" : "text-muted-foreground hover:text-foreground"
          )}
        >
          <Building2 className="h-4 w-4" /> Pay via Paybill
        </button>
      </div>
      )}

      {tab === "prompt" ? (
        <div className="space-y-3">
          {state === "waiting" ? (
            <div className="flex flex-col items-center text-center py-6 gap-3">
              <Loader2 className="h-8 w-8 animate-spin text-brand-primary" />
              <div>
                <p className="font-semibold text-foreground">Check your phone</p>
                <p className="text-sm text-muted-foreground">
                  Enter your M-Pesa PIN on {phone} to pay {amountText}.
                </p>
              </div>
            </div>
          ) : (
            <>
              <div className="space-y-2">
                <Label htmlFor="mpesa-phone" className="text-sm font-semibold">M-Pesa phone number</Label>
                <Input
                  id="mpesa-phone"
                  inputMode="tel"
                  placeholder="0712 345 678"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="h-12 text-base"
                />
                <p className="text-xs text-muted-foreground">We'll send a payment request to this phone.</p>
              </div>
              <Button
                onClick={sendPrompt}
                disabled={state === "sending" || !amountValid || phone.replace(/\D/g, "").length < 9}
                className="w-full h-11 bg-brand-primary hover:bg-brand-primary/90 text-white font-semibold"
              >
                {state === "sending" ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Smartphone className="h-4 w-4 mr-2" />}
                {state === "failed" ? "Send prompt again" : `Send prompt for ${amountText}`}
              </Button>
            </>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          <div className="rounded-xl border border-border px-4">
            <CopyRow label="Paybill no." value={paybill} big />
            <CopyRow label="Account no." value={accountNumber} big />
            <CopyRow label="Amount" value={amount.toLocaleString("en-KE", { maximumFractionDigits: 2 })} />
            <p className="pb-3 text-xs text-muted-foreground">Any amount up to the balance works. A smaller payment counts as a part payment.</p>
          </div>
          <div className="flex items-center justify-between gap-3 rounded-xl bg-muted/60 px-4 py-3">
            <span className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-primary" />
              Waiting for your payment…
            </span>
            <Button
              size="sm"
              onClick={checkNow}
              disabled={checking}
              className="h-9 px-4 gap-1.5 bg-brand-primary hover:bg-brand-primary/90 text-white font-semibold"
            >
              {checking ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
              I've paid
            </Button>
          </div>
        </div>
      )}

      {message && (
        <p className={cn(
          "flex items-start gap-2 text-sm",
          state === "failed" ? "text-red-700 dark:text-red-400" : "text-muted-foreground"
        )}>
          <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
          {message}
        </p>
      )}
    </div>
  );
}
