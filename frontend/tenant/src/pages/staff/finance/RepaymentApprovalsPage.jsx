import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle, ShieldCheck, X } from "lucide-react";
import LoanService from "@/services/api/LoanService";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { PageSpinner } from "@/components/ui/spinner";
import { useCurrency } from "@/hooks/useCurrency";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { HEAD_ROW, TH } from "@/pages/staff/reports/ReportUI";
import ExportButtons from "@/components/common/ExportButtons";
import { exportTable } from "@/lib/exportTable";

const STATUSES = [
  { value: "pending",  label: "Waiting" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
];

const METHOD = { cash: "Cash", bank: "Bank", mpesa: "MTN Mobile Money", airtel: "Airtel Money" };

// Maker-checker. Two queues: repayments recorded by staff, and other actions
// (write-offs, waivers, charges, cash disbursements, collateral, limit changes).
// Nothing in either queue touches a loan until an approver approves it.
const QUEUES = {
  repayments: {
    label: "Repayments",
    perm: "loans.verify_repayment",
    list: (status) => LoanService.listRepaymentApprovals({ status }),
    approve: (row) => LoanService.approveRepayment(row.id),
    reject: (row, reason) => LoanService.rejectRepayment(row.id, reason),
  },
  actions: {
    label: "Other actions",
    perm: "loans.verify_actions",
    list: (status) => LoanService.listActionApprovals({ status }),
    approve: (row) => LoanService.approveAction(row.id),
    reject: (row, reason) => LoanService.rejectAction(row.id, reason),
  },
};

function Segmented({ value, onChange, options }) {
  return (
    <div className="flex gap-1 rounded-lg border border-border p-1 w-fit">
      {options.map((o) => (
        <button key={o.value} onClick={() => onChange(o.value)}
          className={`px-3 py-1.5 text-xs font-semibold rounded-md transition ${value === o.value ? "bg-brand-primary text-white" : "text-muted-foreground hover:text-foreground"}`}>
          {o.label}{o.count ? ` (${o.count})` : ""}
        </button>
      ))}
    </div>
  );
}

export default function RepaymentApprovalsPage() {
  const navigate = useNavigate();
  const { fmt } = useCurrency();
  const { hasPermission } = usePermissions();

  const [queue, setQueue] = useState("repayments");
  const [status, setStatus] = useState("pending");
  const [rows, setRows] = useState([]);
  const [counts, setCounts] = useState({});
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [message, setMessage] = useState(null);       // { type, text }
  const [rejecting, setRejecting] = useState(null);   // row
  const [approving, setApproving] = useState(null);   // row waiting for "Yes, approve"
  const [reason, setReason] = useState("");

  const q = QUEUES[queue];
  const canApprove = hasPermission(q.perm);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await QUEUES[queue].list(status);
      setRows(Array.isArray(data) ? data : []);
    } catch (e) {
      setMessage({ type: "error", text: e.response?.data?.detail || "Couldn't load." });
    } finally {
      setLoading(false);
    }
    LoanService.getApprovalCounts().then(setCounts).catch(() => {});
  }, [queue, status]);

  useEffect(() => { load(); }, [load]);

  const approve = async (row) => {
    setBusyId(row.id); setMessage(null);
    try {
      await q.approve(row);
      setMessage({ type: "success", text: queue === "repayments"
        ? `${fmt(row.amount)} posted to ${row.loan_ref}.`
        : `Approved: ${row.summary || row.kind_label}` });
      load();
    } catch (e) {
      setMessage({ type: "error", text: e.response?.data?.detail || "Couldn't approve." });
    } finally { setBusyId(null); setApproving(null); }
  };

  const reject = async () => {
    if (!reason.trim()) return;
    setBusyId(rejecting.id); setMessage(null);
    try {
      await q.reject(rejecting, reason.trim());
      setMessage({ type: "success", text: "Rejected. The staff member can see your reason." });
      setRejecting(null); setReason("");
      load();
    } catch (e) {
      setMessage({ type: "error", text: e.response?.data?.detail || "Couldn't reject." });
    } finally { setBusyId(null); }
  };

  // Excel / PDF of the queue and status on screen.
  const runExport = (format) => {
    const statusLabel = STATUSES.find((s) => s.value === status)?.label;
    const common = [
      ...(done ? [{ header: "Checked by", value: (r) => r.reviewed_by_label }] : []),
      ...(status === "rejected" ? [{ header: "Reason", value: (r) => r.review_note }] : []),
    ];
    const columns = queue === "repayments" ? [
      { header: "Recorded", value: (r) => new Date(r.submitted_at).toLocaleString() },
      { header: "Loan", value: (r) => r.loan_ref },
      { header: "Client", value: (r) => r.client_name },
      { header: "Amount", value: (r) => Number(r.amount), numeric: true },
      { header: "Paid on", value: (r) => r.payment_date },
      { header: "Method", value: (r) => METHOD[r.payment_method] || r.payment_method },
      { header: "Reference", value: (r) => r.reference },
      { header: "Notes", value: (r) => r.notes },
      { header: "Recorded by", value: (r) => r.submitted_by_label },
      ...common,
    ] : [
      { header: "Submitted", value: (r) => new Date(r.submitted_at).toLocaleString() },
      { header: "Action", value: (r) => r.kind_label },
      { header: "Details", value: (r) => r.summary },
      { header: "Client", value: (r) => r.client_name },
      { header: "Loan", value: (r) => r.loan_ref },
      { header: "Amount", value: (r) => (r.amount != null ? Number(r.amount) : ""), numeric: true },
      { header: "Submitted by", value: (r) => r.submitted_by_label },
      ...common,
    ];
    return exportTable(format, {
      title: `Approvals — ${q.label} (${statusLabel})`, name: `approvals-${queue}-${status}`, rows, columns,
    });
  };

  const showActions = canApprove && status === "pending";
  const done = status !== "pending";

  return (
    <div className="py-6 px-4 sm:px-6 lg:px-16 xl:px-28 w-full">
      <Card className="border-0 shadow-none bg-transparent">
        <CardHeader className="px-0 space-y-3">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
            <CardTitle className="text-xl font-bold">Approvals</CardTitle>
          </div>
          <p className="text-sm text-muted-foreground">
            Work recorded by staff that needs a second person. Nothing here changes a loan until it is approved.
          </p>
          <div className="flex flex-wrap gap-2">
            <Segmented value={queue} onChange={(v) => { setQueue(v); setMessage(null); }}
              options={Object.entries(QUEUES).map(([value, x]) => ({ value, label: x.label, count: counts[value] }))} />
            <Segmented value={status} onChange={setStatus} options={STATUSES} />
            <ExportButtons excel={() => runExport("xlsx")} pdf={() => runExport("pdf")} disabled={loading} />
          </div>
          {message && (
            <div className={`flex items-center gap-2 text-sm rounded-lg px-3 py-2 ${message.type === "success" ? "bg-emerald-50 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300" : "bg-red-50 text-red-700 dark:bg-red-950/40 dark:text-red-300"}`}>
              {message.type === "success" ? <CheckCircle className="h-4 w-4 shrink-0" /> : <X className="h-4 w-4 shrink-0" />}
              {message.text}
            </div>
          )}
        </CardHeader>

        <CardContent className="px-0">
          {loading ? <PageSpinner label="Loading…" /> : rows.length === 0 ? (
            <div className="py-16 text-center">
              <CheckCircle className="h-8 w-8 mx-auto text-brand-primary dark:text-brand-secondary" />
              <p className="mt-2 text-sm text-muted-foreground">
                {status === "pending" ? "Nothing waiting for approval." : "Nothing here yet."}
              </p>
            </div>
          ) : (
            <div className="mx-0.5 overflow-x-auto rounded-xl border border-border">
              <table className="w-full text-sm">
                <thead>
                  {queue === "repayments" ? (
                    <tr className={HEAD_ROW}>
                      <th className={TH}>Recorded</th>
                      <th className={TH}>Loan</th>
                      <th className={TH}>Client</th>
                      <th className={TH}>Amount</th>
                      <th className={TH}>Paid on</th>
                      <th className={TH}>Method / Ref</th>
                      <th className={TH}>Recorded by</th>
                      {done && <th className={TH}>Checked by</th>}
                      {status === "rejected" && <th className={TH}>Reason</th>}
                      {showActions && <th className={TH} />}
                    </tr>
                  ) : (
                    <tr className={HEAD_ROW}>
                      <th className={TH}>Submitted</th>
                      <th className={TH}>Action</th>
                      <th className={TH}>Details</th>
                      <th className={TH}>Client / Loan</th>
                      <th className={TH}>Amount</th>
                      <th className={TH}>Submitted by</th>
                      {done && <th className={TH}>Checked by</th>}
                      {status === "rejected" && <th className={TH}>Reason</th>}
                      {showActions && <th className={TH} />}
                    </tr>
                  )}
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className="border-b border-border hover:bg-accent transition align-top">
                      <td className="px-4 py-3 whitespace-nowrap">{new Date(r.submitted_at).toLocaleString()}</td>
                      {queue === "repayments" ? (
                        <>
                          <td className="px-4 py-3">
                            <button onClick={() => navigate(`/loan-applications/${r.loan}`)} className="font-semibold text-brand-primary hover:underline">
                              {r.loan_ref}
                            </button>
                          </td>
                          <td className="px-4 py-3">{r.client_name}</td>
                          <td className="px-4 py-3 font-semibold whitespace-nowrap">{fmt(r.amount)}</td>
                          <td className="px-4 py-3 whitespace-nowrap">{r.payment_date}</td>
                          <td className="px-4 py-3">
                            {METHOD[r.payment_method] || r.payment_method}{r.reference ? ` · ${r.reference}` : ""}
                            {r.notes && <p className="text-xs text-muted-foreground mt-0.5">{r.notes}</p>}
                          </td>
                        </>
                      ) : (
                        <>
                          <td className="px-4 py-3 font-semibold">{r.kind_label}</td>
                          <td className="px-4 py-3 max-w-xs">{r.summary}</td>
                          <td className="px-4 py-3">
                            {r.client_name}
                            {r.loan && (
                              <button onClick={() => navigate(`/loan-applications/${r.loan}`)} className="block font-semibold text-brand-primary hover:underline">
                                {r.loan_ref}
                              </button>
                            )}
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap">{r.amount != null ? fmt(r.amount) : "—"}</td>
                        </>
                      )}
                      <td className="px-4 py-3">{r.submitted_by_label || "—"}</td>
                      {done && <td className="px-4 py-3">{r.reviewed_by_label || "—"}</td>}
                      {status === "rejected" && <td className="px-4 py-3">{r.review_note || "—"}</td>}
                      {showActions && (
                        <td className="px-4 py-3">
                          <div className="flex gap-2 justify-end">
                            <Button size="sm" disabled={busyId === r.id} onClick={() => setApproving(r)}>Approve</Button>
                            <Button size="sm" variant="outline" disabled={busyId === r.id}
                              onClick={() => { setRejecting(r); setReason(""); }}>Reject</Button>
                          </div>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={!!approving} onOpenChange={(o) => { if (!o && busyId !== approving?.id) setApproving(null); }}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
              Approve this {queue === "repayments" ? "repayment" : "request"}?
            </DialogTitle>
          </DialogHeader>
          {approving && (
            <div className="rounded-xl border border-border divide-y divide-border text-sm">
              {(queue === "repayments" ? [
                ["Amount", fmt(approving.amount)],
                ["Loan", approving.loan_ref],
                ["Client", approving.client_name],
                ["Method", (METHOD[approving.payment_method] || approving.payment_method || "—") + (approving.reference ? ` · ${approving.reference}` : "")],
                ["Recorded by", approving.submitted_by_label],
              ] : [
                ["Action", approving.kind_label],
                ["Details", approving.summary],
                ["Client", [approving.client_name, approving.loan_ref].filter(Boolean).join(" · ")],
                ["Amount", approving.amount != null ? fmt(approving.amount) : null],
                ["Requested by", approving.submitted_by_label],
              ]).filter(([, v]) => v).map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4 px-4 py-2.5">
                  <span className="text-muted-foreground">{k}</span>
                  <span className="text-right font-semibold text-foreground">{v}</span>
                </div>
              ))}
            </div>
          )}
          <p className="text-sm text-muted-foreground">
            {queue === "repayments"
              ? "The payment is posted to the loan straight away."
              : "This is carried out straight away, credited to the person who requested it."}
          </p>
          <DialogFooter>
            <Button variant="outline" disabled={busyId === approving?.id} onClick={() => setApproving(null)}>Cancel</Button>
            <Button disabled={busyId === approving?.id} onClick={() => approve(approving)}>
              {busyId === approving?.id ? "Approving…" : "Yes, approve"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!rejecting} onOpenChange={(o) => { if (!o) setRejecting(null); }}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Reject this {queue === "repayments" ? "repayment" : "request"}?</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            Nothing changes on the loan. {rejecting?.submitted_by_label || "The staff member"} will see your reason.
          </p>
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3}
            placeholder="e.g. Cash not received at the branch" />
          <DialogFooter>
            <Button variant="outline" onClick={() => setRejecting(null)}>Cancel</Button>
            <Button disabled={!reason.trim() || busyId === rejecting?.id} onClick={reject}>Reject</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
