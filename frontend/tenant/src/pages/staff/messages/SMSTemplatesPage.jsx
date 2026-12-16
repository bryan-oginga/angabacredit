/**
 * pages/staff/messages/SMSTemplatesPage.jsx
 *
 * Route: /messages/templates   (perm: messaging.view; editing needs messaging.send)
 * Saved messages for the bulk SMS composer.
 */
import { useEffect, useState } from "react";
import { useCurrency } from "@/hooks/useCurrency";
import { FileText, Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import BulkSMSService from "@/services/api/BulkSMSService";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";

const STARTERS = [
  { name: "Payment due reminder", kind: "service",
    body: "Hi {first_name}, your loan payment of {currency} {amount_due} is due on {due_date}. Pay via mobile money to {paybill}, reference {account_number}. {org_name}" },
  { name: "Overdue notice", kind: "service",
    body: "Dear {first_name}, your loan {loan_ref} is {days_overdue} days overdue. Please pay {currency} {amount_due} today via mobile money to {paybill}, reference {account_number}. {org_name}" },
  { name: "Win-back offer", kind: "promotional",
    body: "Hi {first_name}, we miss you! You can apply for a new loan with {org_name} today. Reply or call us to get started." },
];

const EMPTY = { name: "", body: "", kind: "service" };

export default function SMSTemplatesPage() {
  const { sym } = useCurrency();
  const { hasPermission } = usePermissions();
  const canEdit = hasPermission("messaging.send");
  const [templates, setTemplates] = useState(null);
  const [editing, setEditing] = useState(null);   // {id?, name, body, kind}
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  const load = () => BulkSMSService.listTemplates().then(setTemplates).catch(() => setTemplates([]));
  useEffect(() => { load(); }, []);

  const save = async () => {
    setSaving(true); setError(null);
    try {
      const { id, ...data } = editing;
      if (id) await BulkSMSService.updateTemplate(id, data);
      else await BulkSMSService.createTemplate(data);
      setEditing(null);
      load();
    } catch (e) {
      const d = e?.response?.data;
      setError(d?.body?.[0] || d?.name?.[0] || d?.detail || "Couldn't save the template.");
    } finally { setSaving(false); }
  };

  const remove = async (t) => {
    if (!window.confirm(`Delete the template "${t.name}"?`)) return;
    await BulkSMSService.deleteTemplate(t.id).catch(() => {});
    load();
  };

  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="max-w-screen-lg mx-auto space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-3xl font-bold text-brand-primary flex items-center gap-3">
              SMS Templates
            </h1>
            <p className="text-sm text-muted-foreground">Messages your team sends often — pick one in the bulk SMS composer.</p>
          </div>
          {canEdit && (
            <Button onClick={() => { setError(null); setEditing({ ...EMPTY }); }}
                    className="h-9 gap-1.5 bg-brand-primary text-white hover:bg-brand-primary/90">
              <Plus className="h-4 w-4" /> New template
            </Button>
          )}
        </div>

        {!templates ? (
          <div className="flex justify-center py-16"><Loader2 className="h-6 w-6 animate-spin text-brand-primary" /></div>
        ) : templates.length === 0 ? (
          <Card>
            <CardContent className="py-10 space-y-4">
              <div className="text-center">
                <FileText className="mx-auto h-6 w-6 text-brand-primary dark:text-brand-secondary" />
                <p className="mt-2 text-sm font-semibold text-foreground">No templates yet</p>
                {canEdit && <p className="text-xs text-muted-foreground">Start from one of these and edit it to suit you:</p>}
              </div>
              {canEdit && (
                <div className="grid gap-3 sm:grid-cols-3">
                  {STARTERS.map((s0) => ({ ...s0, body: s0.body.replace("{currency}", sym) })).map((s) => (
                    <button key={s.name} onClick={() => { setError(null); setEditing({ ...s }); }}
                            className="rounded-lg border border-border p-3 text-left hover:border-brand-primary">
                      <p className="text-sm font-semibold text-foreground">{s.name}</p>
                      <p className="mt-1 line-clamp-3 text-xs text-muted-foreground">{s.body}</p>
                    </button>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-3">
            {templates.map((t) => (
              <Card key={t.id}>
                <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start">
                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="text-sm font-semibold text-foreground">
                      {t.name}
                      {t.kind === "promotional" && <span className="ml-2 text-[10px] font-semibold capitalize text-muted-foreground">promo</span>}
                    </p>
                    <p className="whitespace-pre-line text-sm text-muted-foreground break-words">{t.body}</p>
                  </div>
                  {canEdit && (
                    <div className="flex gap-1 shrink-0">
                      <Button variant="ghost" size="icon" className="h-8 w-8 text-brand-primary dark:text-brand-secondary"
                              aria-label="Edit" onClick={() => { setError(null); setEditing({ ...t }); }}>
                        <Pencil className="h-4 w-4" />
                      </Button>
                      <Button variant="ghost" size="icon" className="h-8 w-8 text-red-600" aria-label="Delete" onClick={() => remove(t)}>
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      <Dialog open={!!editing} onOpenChange={(o) => !o && !saving && setEditing(null)}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{editing?.id ? "Edit template" : "New template"}</DialogTitle>
            <DialogDescription>
              Placeholders like {"{first_name}"}, {"{amount_due}"} and {"{due_date}"} are filled in for each client.
            </DialogDescription>
          </DialogHeader>
          {editing && (
            <div className="space-y-3">
              <Input placeholder="Template name" maxLength={100} value={editing.name}
                     onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
              <Textarea rows={6} value={editing.body} onChange={(e) => setEditing({ ...editing, body: e.target.value })} />
              <select className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm"
                      value={editing.kind} onChange={(e) => setEditing({ ...editing, kind: e.target.value })}>
                <option value="service">Reminder / notice</option>
                <option value="promotional">Promotion (skips opted-out clients)</option>
              </select>
              {error && <p className="text-sm text-destructive">{error}</p>}
            </div>
          )}
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setEditing(null)} disabled={saving}>Cancel</Button>
            <Button onClick={save} disabled={saving || !editing?.name?.trim() || !editing?.body?.trim()}
                    className="bg-brand-primary text-white hover:bg-brand-primary/90">
              {saving && <Loader2 className="h-4 w-4 mr-2 animate-spin" />} Save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
