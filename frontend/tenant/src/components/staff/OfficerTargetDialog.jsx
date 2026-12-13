/**
 * Set a loan officer's own monthly targets.
 *
 * Collection target is the main one (the officer's score is collected ÷ it).
 * Left blank, the officer shares what's left of the organisation target with
 * the other officers who have no target of their own. New clients
 * (first-time borrowers) is tracked beside it. Targets carry forward from the
 * chosen month until changed.
 *
 * portfolio: the organisation sets targets from each officer's loans, so the
 * collection amount isn't asked for (and isn't sent, so a stored one is kept
 * for if they switch back) — only the new-clients target.
 */
import { useEffect, useState } from "react";
import StaffService from "@/services/api/StaffService";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Loader2, Target } from "lucide-react";
import { AmountInput } from "@/components/ui/amount-input";

const monthLabel = (m) =>
  m ? new Date(`${m}-01T00:00:00`).toLocaleDateString("en-US", { month: "long", year: "numeric" }) : "";

export default function OfficerTargetDialog({ open, onOpenChange, officerId, officerName, month, onSaved, portfolio = false }) {
  const [collection, setCollection] = useState("");
  const [newClients, setNewClients] = useState("");
  const [current, setCurrent] = useState(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open || !officerId) return;
    setError(null);
    setLoading(true);
    StaffService.getOfficerTarget({ officer_id: officerId, month })
      .then((d) => {
        setCurrent(d);
        setCollection(d.collection_target != null ? String(Number(d.collection_target)) : "");
        setNewClients(d.new_clients_target != null ? String(d.new_clients_target) : "");
      })
      .catch(() => setError("Could not load this officer's targets."))
      .finally(() => setLoading(false));
  }, [open, officerId, month]);

  const save = async (clear = false) => {
    setSaving(true);
    setError(null);
    try {
      const res = await StaffService.setOfficerTarget({
        officer_id: officerId,
        month,
        ...(portfolio ? {} : { collection_target: clear ? "" : collection.trim() }),
        new_clients_target: clear ? "" : newClients.trim(),
      });
      onSaved?.(res);
      onOpenChange(false);
    } catch (e) {
      const d = e?.response?.data || {};
      setError(d.collection_target || d.new_clients_target || d.officer_id || d.detail || "Could not save the target.");
    } finally {
      setSaving(false);
    }
  };

  const hasOwn = current && (current.collection_target != null || current.new_clients_target != null);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Target className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
            Targets for {officerName}
          </DialogTitle>
          <DialogDescription>From {monthLabel(month)}</DialogDescription>
        </DialogHeader>

        {loading ? (
          <div className="flex justify-center py-8"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>
        ) : (
          <div className="space-y-4">
            {portfolio ? (
              <p className="text-sm text-muted-foreground">
                The collection target comes from this officer's loans: what falls due each month.
              </p>
            ) : (
              <div className="space-y-1.5">
                <Label htmlFor="ot-collection">Monthly collection target</Label>
                <AmountInput id="ot-collection" min="0" step="1" inputMode="decimal"
                       placeholder="Amount"
                       value={collection} onChange={(e) => setCollection(e.target.value)} />
              </div>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="ot-clients">New clients per month</Label>
              <Input id="ot-clients" type="number" min="0" step="1" inputMode="numeric"
                     placeholder="Optional"
                     value={newClients} onChange={(e) => setNewClients(e.target.value)} />
            </div>
            {error && <p className="text-sm text-red-600">{String(error)}</p>}
          </div>
        )}

        <DialogFooter className="gap-2 sm:justify-between">
          {hasOwn && !portfolio ? (
            <Button variant="ghost" size="sm" onClick={() => save(true)} disabled={saving || loading}>
              Use organisation split
            </Button>
          ) : <span />}
          <Button onClick={() => save(false)} disabled={saving || loading}
                  className="bg-brand-primary hover:bg-brand-primary/90 text-white">
            {saving && <Loader2 className="h-4 w-4 animate-spin mr-1.5" />}
            Save targets
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
