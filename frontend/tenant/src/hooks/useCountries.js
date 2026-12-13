/**
 * useCountries — every supported country (Africa + Europe) with its currency, symbol, dial code,
 * timezone and language, from the backend's single list
 * (GET settings/countries/ → settings.models.localization_settings.COUNTRIES).
 * Starts on the copy built into the app (data/countries.json — keep in step with COUNTRIES), so
 * a failed request never leaves the country and timezone lists empty; the live list replaces it.
 *
 *   const countries = useCountries();
 *   countries[0] → { iso: "DZ", name: "Algeria", currency: "DZD", symbol: "DA",
 *                    phone_code: "+213", timezone: "Africa/Algiers", language: "ar" }
 */
import { useEffect, useState } from "react";
import apiClient from "@/services/api/apiClient";
import BUILT_IN from "@/data/countries.json";

let cache = null;
let pending = null;

function load() {
  if (cache) return Promise.resolve(cache);
  pending ??= apiClient.get("settings/countries/")
    .then((res) => { const list = res.data?.countries; cache = list?.length ? list : BUILT_IN; return cache; })
    .catch(() => { pending = null; return BUILT_IN; });
  return pending;
}

export function useCountries() {
  const [countries, setCountries] = useState(cache ?? BUILT_IN);
  useEffect(() => {
    let live = true;
    load().then((list) => { if (live) setCountries(list); });
    return () => { live = false; };
  }, []);
  return countries;
}

/** "KE" → 🇰🇪 */
export const flagOf = (iso) =>
  /^[A-Z]{2}$/.test(iso || "") ? String.fromCodePoint(...[...iso].map((c) => 0x1f1a5 + c.charCodeAt(0))) : "";
