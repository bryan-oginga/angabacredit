import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Loader2, Mail, MessageSquare } from "lucide-react";
import { cn } from "@/lib/utils";
import NotificationEventsService from "@/services/api/NotificationEventsService";
import { useAuth } from "@/hooks/auth/useAuth";
import { smsStats } from "@/utils/smsLength";

// One event's Email/SMS template editor — "Use Predefined Template" shows
// the file-based default (read-only, for reference) while "Create Custom
// Template" lets the tenant write their own wording for just that channel.
export default function NotificationTemplateModal({ open, onClose, eventPref, onSaved }) {
  const [channel, setChannel] = useState("email");
  const [emailMode, setEmailMode] = useState("predefined");
  const [smsMode, setSmsMode] = useState("predefined");
  const [emailSubject, setEmailSubject] = useState("");
  const [emailBody, setEmailBody] = useState("");
  const [smsBody, setSmsBody] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const { user } = useAuth();

  useEffect(() => {
    if (!eventPref) return;
    setChannel("email");
    setEmailMode(eventPref.use_custom_email ? "custom" : "predefined");
    setSmsMode(eventPref.use_custom_sms ? "custom" : "predefined");
    setEmailSubject(eventPref.use_custom_email ? eventPref.custom_email_subject : eventPref.default_email_subject);
    setEmailBody(eventPref.use_custom_email ? eventPref.custom_email_body : eventPref.default_email_body);
    setSmsBody(eventPref.use_custom_sms ? eventPref.custom_sms_body : eventPref.default_sms_body);
    setError(null);
  }, [eventPref]);

  if (!eventPref) return null;

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const updated = await NotificationEventsService.update(eventPref.event_key, {
        use_custom_email: emailMode === "custom",
        custom_email_subject: emailMode === "custom" ? emailSubject : "",
        custom_email_body: emailMode === "custom" ? emailBody : "",
        use_custom_sms: smsMode === "custom",
        custom_sms_body: smsMode === "custom" ? smsBody : "",
      });
      onSaved(updated);
      onClose();
    } catch (err) {
      setError(err?.response?.data?.error || "Failed to save templates.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Message Templates — {eventPref.label}</DialogTitle>
          <DialogDescription>
            Customize the message for each notification channel, or keep the default wording.
          </DialogDescription>
        </DialogHeader>

        <div className="flex rounded-lg bg-muted p-1 text-sm font-medium">
          <button
            onClick={() => setChannel("email")}
            className={cn(
              "flex-1 flex items-center justify-center gap-1.5 rounded-md py-1.5 transition-colors",
              channel === "email" ? "bg-card shadow-sm text-foreground" : "text-muted-foreground"
            )}
          >
            <Mail className="h-3.5 w-3.5" /> Email
          </button>
          {eventPref.has_sms_template && (
            <button
              onClick={() => setChannel("sms")}
              className={cn(
                "flex-1 flex items-center justify-center gap-1.5 rounded-md py-1.5 transition-colors",
                channel === "sms" ? "bg-card shadow-sm text-foreground" : "text-muted-foreground"
              )}
            >
              <MessageSquare className="h-3.5 w-3.5" /> SMS
            </button>
          )}
        </div>

        {channel === "email" && (
          <div className="space-y-4">
            <RadioGroup value={emailMode} onValueChange={setEmailMode} className="flex gap-6">
              <div className="flex items-center gap-2">
                <RadioGroupItem value="predefined" id="email-predefined" />
                <Label htmlFor="email-predefined" className="font-normal cursor-pointer">Use Predefined Template</Label>
              </div>
              <div className="flex items-center gap-2">
                <RadioGroupItem value="custom" id="email-custom" />
                <Label htmlFor="email-custom" className="font-normal cursor-pointer">Create Custom Template</Label>
              </div>
            </RadioGroup>

            <div className="space-y-2">
              <Label className="text-xs capitalize tracking-wide text-muted-foreground">Subject</Label>
              <Input
                value={emailMode === "custom" ? emailSubject : eventPref.default_email_subject}
                onChange={(e) => setEmailSubject(e.target.value)}
                readOnly={emailMode !== "custom"}
                className={emailMode !== "custom" ? "bg-muted text-muted-foreground" : ""}
              />
            </div>
            <div className="space-y-2">
              <Label className="text-xs capitalize tracking-wide text-muted-foreground">Body</Label>
              <Textarea
                rows={8}
                value={emailMode === "custom" ? emailBody : eventPref.default_email_body}
                onChange={(e) => setEmailBody(e.target.value)}
                readOnly={emailMode !== "custom"}
                className={cn("font-mono text-xs", emailMode !== "custom" && "bg-muted text-muted-foreground")}
              />
              <p className="text-xs text-muted-foreground">
                Plain text is fine — no HTML needed, line breaks are kept. Use placeholders like{" "}
                {"{{ first_name }}"} for dynamic content.
              </p>
            </div>
          </div>
        )}

        {channel === "sms" && (
          <div className="space-y-4">
            <RadioGroup value={smsMode} onValueChange={setSmsMode} className="flex gap-6">
              <div className="flex items-center gap-2">
                <RadioGroupItem value="predefined" id="sms-predefined" />
                <Label htmlFor="sms-predefined" className="font-normal cursor-pointer">Use Predefined Template</Label>
              </div>
              <div className="flex items-center gap-2">
                <RadioGroupItem value="custom" id="sms-custom" />
                <Label htmlFor="sms-custom" className="font-normal cursor-pointer">Create Custom Template</Label>
              </div>
            </RadioGroup>

            <div className="space-y-2">
              <Label className="text-xs capitalize tracking-wide text-muted-foreground">Message</Label>
              <Textarea
                rows={5}
                maxLength={480}
                value={smsMode === "custom" ? smsBody : eventPref.default_sms_body}
                onChange={(e) => setSmsBody(e.target.value)}
                readOnly={smsMode !== "custom"}
                className={cn("font-mono text-xs", smsMode !== "custom" && "bg-muted text-muted-foreground")}
              />
              {(() => {
                const text = (smsMode === "custom" ? smsBody : eventPref.default_sms_body) || "";
                const { preview, length, parts, unicode, single } = smsStats(text, user?.organization_name);
                return (
                  <>
                    <div className="flex items-start justify-between gap-4 text-xs text-muted-foreground">
                      <p>
                        SMS messages over {single} characters may be split and consume multiple credits.
                        {unicode && " This message has an emoji or special character, so each SMS fits only 70 characters."}
                      </p>
                      <p className={cn("shrink-0 tabular-nums font-medium", parts > 1 && "text-amber-600 dark:text-amber-400")}>
                        ~{length} characters · {parts} SMS
                      </p>
                    </div>
                    {preview && (
                      <div className="rounded-md border border-border bg-muted/40 p-3">
                        <p className="mb-1 text-[11px] capitalize tracking-wide text-muted-foreground">
                          Message preview
                        </p>
                        <p className="whitespace-pre-wrap text-xs text-foreground">{preview}</p>
                      </div>
                    )}
                  </>
                );
              })()}
            </div>
          </div>
        )}

        {error && <p className="text-sm text-red-600">{error}</p>}

        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button
            onClick={handleSave}
            disabled={saving}
            className="bg-brand-primary hover:bg-brand-primary/90 text-white"
          >
            {saving && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            Save Templates
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
