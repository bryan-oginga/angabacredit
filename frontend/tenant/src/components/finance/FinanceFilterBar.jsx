import { useEffect, useState } from "react";
import { Search, X } from "lucide-react";
import apiClient from "@/services/api/apiClient";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { DatePicker } from "@/components/ui/date-picker";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import ExportButtons from "@/components/common/ExportButtons";
import { downloadBlob, today } from "@/lib/csv";

const ALL = "__all";

/** Filter state for a finance list. `query` is what goes to the API (search
 *  debounced); `filters` / `setFilter` drive the inputs. */
export function useFinanceFilters(initial = {}) {
  const blank = { search: "", date_from: "", date_to: "", ...initial };
  // A link can preset them (?date_from=…&date_to=…), e.g. from a dashboard card.
  const [filters, setFilters] = useState(() => {
    const url = new URLSearchParams(window.location.search);
    return Object.fromEntries(Object.entries(blank).map(([k, v]) => [k, url.get(k) ?? v]));
  });
  const [search, setSearch] = useState(filters.search.trim());

  useEffect(() => {
    const t = setTimeout(() => setSearch(filters.search.trim()), 350);
    return () => clearTimeout(t);
  }, [filters.search]);

  const query = Object.fromEntries(
    Object.entries({ ...filters, search }).filter(([, v]) => v !== "" && v != null),
  );
  const setFilter = (key, value) => setFilters((f) => ({ ...f, [key]: value }));
  const clear = () => setFilters(blank);
  const active = Object.entries(filters).some(([k, v]) => v !== "" && v !== blank[k]);

  return { filters, setFilter, query, clear, active };
}

/**
 * Export the filtered list (every page) from `path`: the API builds the file
 * (`?export=xlsx` or `?export=pdf`), with the organisation's letterhead.
 */
export function useFinanceExport({ path, name, query }) {
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState(null);

  const runExport = async (format) => {
    setExporting(true);
    setExportError(null);
    try {
      const ext = format === "pdf" ? "pdf" : "xlsx";
      const res = await apiClient.get(path, { params: { ...query, export: ext }, responseType: "blob" });
      downloadBlob(res.data, `${name}-${today()}.${ext}`);
    } catch (err) {
      setExportError(err?.message || "Export failed");
    } finally {
      setExporting(false);
    }
  };

  return { runExport, exporting, exportError };
}

/**
 * Search + date range + optional dropdowns + Export for the finance tables.
 * `selects`: [{ key, label, options: [{ value, label }] }]
 */
export default function FinanceFilterBar({
  filters, setFilter, clear, active, selects = [], placeholder = "Search…", dates = true,
  onExport, exporting = false, exportError = null,
}) {
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative w-full sm:w-64">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" />
          <Input
            placeholder={placeholder}
            value={filters.search}
            onChange={(e) => setFilter("search", e.target.value)}
            className="pl-8 h-9 text-sm"
          />
        </div>

        {dates && (
          <>
            <DatePicker
              value={filters.date_from}
              onChange={(v) => setFilter("date_from", v)}
              placeholder="From date"
              className="w-36"
            />
            <DatePicker
              value={filters.date_to}
              onChange={(v) => setFilter("date_to", v)}
              placeholder="To date"
              className="w-36"
            />
          </>
        )}

        {selects.map((s) => (
          <Select
            key={s.key}
            value={filters[s.key] || ALL}
            onValueChange={(v) => setFilter(s.key, v === ALL ? "" : v)}
          >
            <SelectTrigger className="h-9 w-40 text-sm">
              <SelectValue placeholder={s.label} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>All {s.label.toLowerCase()}</SelectItem>
              {s.options.map((o) => (
                <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        ))}

        {active && (
          <Button variant="ghost" size="sm" className="h-9 gap-1 text-muted-foreground" onClick={clear}>
            <X className="h-3.5 w-3.5" /> Clear
          </Button>
        )}

        {onExport && (
          <ExportButtons
            excel={() => onExport("xlsx")}
            pdf={() => onExport("pdf")}
            disabled={exporting}
          />
        )}
      </div>
      {exportError && <p className="text-xs text-red-600">Export failed: {exportError}</p>}
    </div>
  );
}
