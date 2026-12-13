import { useState, useEffect } from "react";
import apiClient from "@/services/api/apiClient";
import getTenantFromHostname from "@/utils/tenant";
import LocalizationContext, { LOCALIZATION_DEFAULTS } from "./LocalizationContext";

// The workspace's currency, phone code, timezone… loaded from Settings.
//
// It used to start on the Kenya defaults and try once: if that one request
// failed (an expired token whose refresh was throttled, a dropped connection),
// a Ugandan workspace showed "KSh" everywhere until a full reload (Basiima,
// 2026-12-04). Now the last good settings are remembered per workspace and
// shown straight away, a failed load is retried, and login reloads them.

const RETRY_DELAYS_MS = [2000, 6000, 15000];

const cacheKey = () => `lp_localization:${getTenantFromHostname() || "default"}`;

function readCache() {
  try {
    const raw = window.localStorage.getItem(cacheKey());
    return raw ? { ...LOCALIZATION_DEFAULTS, ...JSON.parse(raw) } : null;
  } catch {
    return null;
  }
}

function writeCache(value) {
  try {
    window.localStorage.setItem(cacheKey(), JSON.stringify(value));
  } catch {
    /* private mode / storage full — the live value still applies */
  }
}

export function LocalizationProvider({ children }) {
  const [localization, setLocalization] = useState(() => readCache() || LOCALIZATION_DEFAULTS);

  useEffect(() => {
    let cancelled = false;
    let timer = null;

    const load = (attempt = 0) => {
      clearTimeout(timer);
      apiClient
        .get("settings/organization-settings/")
        .then((res) => {
          if (cancelled) return;
          const d = res.data.localization || {};
          const next = {
            countryCode:      d.country_code       || LOCALIZATION_DEFAULTS.countryCode,
            countryName:      d.country_name       || LOCALIZATION_DEFAULTS.countryName,
            currencyCode:     d.currency_code      || LOCALIZATION_DEFAULTS.currencyCode,
            currencySymbol:   d.currency_symbol    || LOCALIZATION_DEFAULTS.currencySymbol,
            phoneCountryCode: d.phone_country_code || LOCALIZATION_DEFAULTS.phoneCountryCode,
            locale:           d.locale             || LOCALIZATION_DEFAULTS.locale,
            timezone:         d.timezone           || LOCALIZATION_DEFAULTS.timezone,
            language:         d.default_language   || LOCALIZATION_DEFAULTS.language,
          };
          setLocalization(next);
          writeCache(next);
        })
        .catch(() => {
          // Keep what we have (the remembered settings, else defaults) and try again.
          if (!cancelled && attempt < RETRY_DELAYS_MS.length) {
            timer = setTimeout(() => load(attempt + 1), RETRY_DELAYS_MS[attempt]);
          }
        });
    };

    const reload = () => load(0);
    load(0);
    // Settings → Localization saved, or someone just signed in: reload now.
    window.addEventListener("localization:changed", reload);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      window.removeEventListener("localization:changed", reload);
    };
  }, []);

  return (
    <LocalizationContext.Provider value={localization}>
      {children}
    </LocalizationContext.Provider>
  );
}
