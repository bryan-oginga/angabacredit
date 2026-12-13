import { useCallback, useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";

/* The lender's collateral types (built-in + their own) and each type's fields —
   one list for Register Client, the client profile, loan collateral and
   products. Cached for the session; settings call reload() after a change. */

const EMPTY = { types: [], custom_fields: [], standard_fields: [], statuses: [] };
let cache = null;          // active types
let pending = null;
const listeners = new Set();

function fetchTypes(force = false) {
  if (cache && !force) return Promise.resolve(cache);
  if (pending && !force) return pending;
  pending = LoanService.listCollateralTypes()
    .then((data) => { cache = { ...EMPTY, ...data }; listeners.forEach((fn) => fn(cache)); return cache; })
    .catch(() => cache || EMPTY)
    .finally(() => { pending = null; });
  return pending;
}

export function reloadCollateralTypes() {
  return fetchTypes(true);
}

/* The fields one type shows: its built-in fields and the lender's fields for it
   (or for every type). */
export function fieldsForType(data, key) {
  const type = (data?.types || []).find((t) => t.key === key);
  const ids = new Set(type?.custom_field_ids || []);
  return {
    type,
    builtIn: type?.fields || [],
    custom: (data?.custom_fields || []).filter((f) => ids.has(f.id)),
    serialLabel: type?.serial_label || "Serial no.",
  };
}

export function typeLabel(data, key) {
  return (data?.types || []).find((t) => t.key === key)?.label || (key || "").replace(/_/g, " ");
}

export default function useCollateralTypes() {
  const [data, setData] = useState(cache || EMPTY);
  const [loading, setLoading] = useState(!cache);
  useEffect(() => {
    listeners.add(setData);
    fetchTypes().then((d) => { setData(d); setLoading(false); });
    return () => listeners.delete(setData);
  }, []);
  const reload = useCallback(() => fetchTypes(true), []);
  return { ...data, data, loading, reload };
}
