import { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import { Loader2, Mail, MessageSquare, Pencil, Bell } from "lucide-react";
import NotificationEventsService from "@/services/api/NotificationEventsService";
import NotificationTemplateModal from "./NotificationTemplateModal";

// Mirrors notifications/event_catalog.py's NOTIFICATION_CATEGORIES order —
// purely a client-side display grouping, not sent to the backend.
const CATEGORY_ORDER = [
  "Client Lifecycle",
  "Loan Reminders",
  "Loan Status Changes",
  "Payments",
  "Statements",
];

function ChannelToggle({ label, icon: Icon, enabled, onToggle, disabled }) {
  return (
    <label className="flex items-center gap-1.5 cursor-pointer select-none">
      <Icon className="h-3.5 w-3.5 text-muted-foreground" />
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <Switch checked={enabled} onCheckedChange={onToggle} disabled={disabled} />
    </label>
  );
}

export default function NotificationEventSettings() {
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [modalEvent, setModalEvent] = useState(null);
  const [pendingKey, setPendingKey] = useState(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await NotificationEventsService.list();
      setEvents(Array.isArray(data) ? data : []);
    } catch {
      setError("Failed to load notification settings.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const applyUpdate = (eventKey, updated) => {
    setEvents((prev) => prev.map((e) => (e.event_key === eventKey ? updated : e)));
  };

  const toggleChannel = async (event, field) => {
    setPendingKey(event.event_key + field);
    const nextValue = !event[field];
    applyUpdate(event.event_key, { ...event, [field]: nextValue }); // optimistic
    try {
      const updated = await NotificationEventsService.update(event.event_key, { [field]: nextValue });
      applyUpdate(event.event_key, updated);
    } catch {
      applyUpdate(event.event_key, event); // revert on failure
    } finally {
      setPendingKey(null);
    }
  };

  if (loading) {
    return (
      <div className="flex h-40 flex-col items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-brand-primary mb-2" />
        <span className="text-sm text-muted-foreground">Loading notification settings...</span>
      </div>
    );
  }

  if (error) {
    return <p className="text-sm text-red-600">{error}</p>;
  }

  const categories = CATEGORY_ORDER.filter((cat) => events.some((e) => e.category === cat));

  return (
    <div className="space-y-6">
      {categories.map((category) => (
        <Card key={category} className="border-border shadow-sm">
          <CardHeader className="pb-3">
            <CardTitle className="text-base font-semibold flex items-center gap-2">
              <Bell className="h-4 w-4 text-brand-primary" />
              {category}
            </CardTitle>
          </CardHeader>
          <Separator />
          <CardContent className="pt-4 divide-y divide-border">
            {events.filter((e) => e.category === category).map((event) => (
              <div key={event.event_key} className="flex items-center justify-between gap-4 py-3 first:pt-0">
                <div className="min-w-0">
                  <p className="text-sm font-semibold text-foreground">{event.label}</p>
                  <p className="text-xs text-muted-foreground">{event.description}</p>
                </div>
                <div className="flex items-center gap-4 shrink-0">
                  <ChannelToggle
                    label="Email"
                    icon={Mail}
                    enabled={event.email_enabled}
                    disabled={pendingKey === event.event_key + "email_enabled"}
                    onToggle={() => toggleChannel(event, "email_enabled")}
                  />
                  {event.has_sms_template && (
                    <ChannelToggle
                      label="SMS"
                      icon={MessageSquare}
                      enabled={event.sms_enabled}
                      disabled={pendingKey === event.event_key + "sms_enabled"}
                      onToggle={() => toggleChannel(event, "sms_enabled")}
                    />
                  )}
                  <button
                    onClick={() => setModalEvent(event)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1 text-xs font-medium text-foreground hover:bg-accent transition-colors"
                  >
                    <Pencil className="h-3 w-3" /> Templates
                  </button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      ))}

      <NotificationTemplateModal
        open={!!modalEvent}
        eventPref={modalEvent}
        onClose={() => setModalEvent(null)}
        onSaved={(updated) => applyUpdate(updated.event_key, updated)}
      />
    </div>
  );
}
