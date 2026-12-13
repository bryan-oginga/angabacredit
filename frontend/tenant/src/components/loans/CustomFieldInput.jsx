import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

/* One input for a lender-defined field (loans.CustomField), by its type. */
export default function CustomFieldInput({ field, value, onChange, error, idPrefix = "cf" }) {
  const id = `${idPrefix}-${field.key}`;
  const set = (v) => onChange(field.key, v);
  const common = { id, className: error ? "border-red-500" : "" };
  let input;
  switch (field.field_type) {
    case "textarea":
      input = <Textarea {...common} rows={2} value={value ?? ""} onChange={(e) => set(e.target.value)} />;
      break;
    case "number":
      input = <Input {...common} type="number" step="1" value={value ?? ""} onChange={(e) => set(e.target.value)} />;
      break;
    case "decimal":
    case "money":
      input = <Input {...common} type="number" step="0.01" value={value ?? ""} onChange={(e) => set(e.target.value)} />;
      break;
    case "date":
      input = <Input {...common} type="date" value={value ?? ""} onChange={(e) => set(e.target.value)} />;
      break;
    case "month":
      input = <Input {...common} type="month" value={value ?? ""} onChange={(e) => set(e.target.value)} />;
      break;
    case "phone":
      input = <Input {...common} type="tel" value={value ?? ""} onChange={(e) => set(e.target.value)} />;
      break;
    case "dropdown":
      input = (
        <select {...common} value={value ?? ""} onChange={(e) => set(e.target.value)}
          className={`w-full rounded-md border border-input bg-background px-2 py-2 text-sm ${error ? "border-red-500" : ""}`}>
          <option value="">—</option>
          {(field.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      );
      break;
    case "checkbox":
      return (
        <label className="flex items-center gap-2 text-sm">
          <input id={id} type="checkbox" checked={!!value} onChange={(e) => set(e.target.checked)} className="h-4 w-4 accent-brand-primary" />
          {field.label}
          {error && <span className="text-xs text-destructive">{error}</span>}
        </label>
      );
    default:
      input = <Input {...common} value={value ?? ""} onChange={(e) => set(e.target.value)} />;
  }
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="text-xs font-medium">
        {field.label}{field.required && <span className="text-destructive"> *</span>}
      </label>
      {input}
      {field.help_text && !error && <p className="text-[11px] text-muted-foreground">{field.help_text}</p>}
      {error && <p className="text-[11px] text-destructive">{error}</p>}
    </div>
  );
}

/* Display a stored value. */
export function formatCustomValue(field, value) {
  if (value === null || value === undefined || value === "") return "";
  if (field?.field_type === "checkbox") return value ? "Yes" : "No";
  if (field?.field_type === "money") return Number(value).toLocaleString(undefined, { minimumFractionDigits: 2 });
  return String(value);
}
