/**
 * useReportDates.js
 *
 * Shared date range hook used by every report page.
 * Handles presets (Today, This Week, This Month, etc.)
 * and custom date picker inputs.
 */

import { useState, useCallback } from "react";

// ── Date preset calculator ────────────────────────────────────────────────────
export const getPreset = (key) => {
  const now   = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());

  switch (key) {
    case "today":
      return { start: today, end: today };

    case "week": {
      const mon = new Date(today);
      mon.setDate(today.getDate() - today.getDay() + 1);
      return { start: mon, end: today };
    }

    case "month":
      return {
        start: new Date(today.getFullYear(), today.getMonth(), 1),
        end:   today,
      };

    case "last_month": {
      const first = new Date(today.getFullYear(), today.getMonth() - 1, 1);
      const last  = new Date(today.getFullYear(), today.getMonth(), 0);
      return { start: first, end: last };
    }

    case "quarter": {
      const qStart = new Date(
        today.getFullYear(),
        Math.floor(today.getMonth() / 3) * 3,
        1
      );
      return { start: qStart, end: today };
    }

    default:
      return {
        start: new Date(today.getFullYear(), today.getMonth(), 1),
        end:   today,
      };
  }
};

export const toISO = (d) => {
  if (!d) return "";
  const date = d instanceof Date ? d : new Date(d);
  const y   = date.getFullYear();
  const m   = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
};

// ── Hook ──────────────────────────────────────────────────────────────────────
export function useReportDates(initialPreset = "month") {
  const initial = getPreset(initialPreset);

  const [preset,      setPreset]      = useState(initialPreset);
  const [startDate,   setStartDate]   = useState(toISO(initial.start));
  const [endDate,     setEndDate]     = useState(toISO(initial.end));

  const applyPreset = useCallback((key) => {
    setPreset(key);
    if (key !== "custom") {
      const r = getPreset(key);
      setStartDate(toISO(r.start));
      setEndDate(toISO(r.end));
    }
  }, []);

  const setCustomStart = useCallback((val) => {
    setStartDate(val);
    setPreset("custom");
  }, []);

  const setCustomEnd = useCallback((val) => {
    setEndDate(val);
    setPreset("custom");
  }, []);

  return {
    preset,
    startDate,
    endDate,
    applyPreset,
    setCustomStart,
    setCustomEnd,
  };
}

// ── Shared PRESET list ────────────────────────────────────────────────────────
export const DATE_PRESETS = [
  { key: "today",      label: "Today"        },
  { key: "week",       label: "This Week"    },
  { key: "month",      label: "This Month"   },
  { key: "last_month", label: "Last Month"   },
  { key: "quarter",    label: "This Quarter" },
  { key: "custom",     label: "Custom"       },
];