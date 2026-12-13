import { useEffect, useState } from "react";
import { Copy, Loader2 } from "lucide-react";
import StaffService from "@/services/api/StaffService";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

/**
 * "Copy permissions from" picker on the staff form: loads another staff
 * member's saved permissions so a new loan officer can start with exactly
 * what an existing one has, instead of ticking every box again. Business
 * admins aren't offered — they hold every right, so there's nothing to copy.
 */
export default function CopyPermissionsFrom({ excludeId, onCopy, onError }) {
  const [staff, setStaff] = useState([]);
  const [picked, setPicked] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    StaffService.staffList()
      .then((data) => {
        const rows = data?.results ?? data ?? [];
        setStaff(rows.filter((s) => s.role !== "business_admin" && String(s.id) !== String(excludeId ?? "")));
      })
      .catch(() => setStaff([]));
  }, [excludeId]);

  const copy = async (id) => {
    setPicked(id);
    const person = staff.find((s) => String(s.id) === id);
    setLoading(true);
    try {
      const data = await StaffService.getStaff(id);
      onCopy(data.permissions || {}, person?.full_name || "their");
    } catch {
      onError?.("Couldn't load that staff member's permissions. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  if (!staff.length) return null;

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-border bg-muted/40 p-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-2">
        <Copy className="mt-0.5 h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" />
        <div>
          <p className="text-sm font-medium text-foreground">Copy permissions from</p>
          <p className="text-xs text-muted-foreground">Start from another staff member's permissions, then adjust below.</p>
        </div>
      </div>
      <div className="flex items-center gap-2 sm:w-72">
        {loading && <Loader2 className="h-4 w-4 animate-spin text-brand-primary" />}
        <Select value={picked} onValueChange={copy} disabled={loading}>
          <SelectTrigger className="h-9">
            <SelectValue placeholder="Choose a staff member" />
          </SelectTrigger>
          <SelectContent>
            {staff.map((s) => (
              <SelectItem key={s.id} value={String(s.id)}>
                <span>{s.full_name}</span>
                <span className="ml-1.5 text-xs text-muted-foreground">{s.role_display}</span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
    </div>
  );
}
