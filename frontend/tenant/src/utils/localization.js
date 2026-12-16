/**
 * Localization utilities for the tenant dashboard.
 *
 * All formatters accept a `localization` object from `useLocalization()`.
 * They degrade gracefully to UGX / en-UG defaults when the context is not yet loaded.
 */

// ── Per-country phone patterns ────────────────────────────────────────────────
// Keyed by phone_country_code (E.164 prefix).
// Each entry:
//   regex      — accepts both local (0X...) and international (+CCXX...) formats
//   normalize  — converts any accepted format to E.164 (+CC...)
//   placeholder — shown in form inputs
//   hint        — displayed below the field

const PHONE_PROFILES = {
  "+254": {
    regex:       /^(\+254[71]\d{8}|0[71]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+254" + v.slice(1) : v,
    placeholder: "+254 712 345 678",
    hint:        "+2547XXXXXXXX or 07XXXXXXXX",
  },
  "+256": {
    regex:       /^(\+2567\d{8}|07\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+256" + v.slice(1) : v,
    placeholder: "+256 712 345 678",
    hint:        "+2567XXXXXXXX or 07XXXXXXXX",
  },
  "+260": {
    regex:       /^(\+260(9[5-7]|7[5-7])\d{7}|0(9[5-7]|7[5-7])\d{7})$/,
    normalize:   v => v.startsWith("0") ? "+260" + v.slice(1) : v,
    placeholder: "+260 955 123 456",
    hint:        "+2609XXXXXXXX, 097XXXXXXX or 077XXXXXXX",
  },
  "+267": {
    regex:       /^(\+2677\d{7}|7\d{7})$/,
    normalize:   v => /^7\d{7}$/.test(v) ? "+267" + v : v,
    placeholder: "+267 71 234 567",
    hint:        "+2677XXXXXXX or 7XXXXXXX",
  },
  "+255": {
    regex:       /^(\+255[67]\d{8}|0[67]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+255" + v.slice(1) : v,
    placeholder: "+255 712 345 678",
    hint:        "+2557XXXXXXXX, 07XXXXXXXX or 06XXXXXXXX",
  },
  "+250": {
    regex:       /^(\+2507[2389]\d{7}|07[2389]\d{7})$/,
    normalize:   v => v.startsWith("0") ? "+250" + v.slice(1) : v,
    placeholder: "+250 788 123 456",
    hint:        "+2507XXXXXXXX or 07XXXXXXXX",
  },
  "+233": {
    regex:       /^(\+233[25]\d{8}|0[25]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+233" + v.slice(1) : v,
    placeholder: "+233 24 123 4567",
    hint:        "+233XXXXXXXXX, 02XXXXXXXX or 05XXXXXXXX",
  },
  "+234": {
    regex:       /^(\+234[789][01]\d{8}|0[789][01]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+234" + v.slice(1) : v,
    placeholder: "+234 803 123 4567",
    hint:        "+234XXXXXXXXXX or 080XXXXXXXX / 070… / 090…",
  },
  "+27": {
    regex:       /^(\+27[678]\d{8}|0[678]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+27" + v.slice(1) : v,
    placeholder: "+27 82 123 4567",
    hint:        "+27XXXXXXXXX or 06/07/08XXXXXXXX",
  },
  "+251": {
    regex:       /^(\+251[79]\d{8}|0[79]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+251" + v.slice(1) : v,
    placeholder: "+251 91 234 5678",
    hint:        "+251XXXXXXXXX, 09XXXXXXXX or 07XXXXXXXX",
  },
  "+265": {
    regex:       /^(\+265[89]\d{8}|0[89]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+265" + v.slice(1) : v,
    placeholder: "+265 991 234 567",
    hint:        "+265XXXXXXXXX, 099XXXXXXX or 088XXXXXXX",
  },
  "+237": {
    regex:       /^(\+2376\d{8}|6\d{8})$/,
    normalize:   v => /^6\d{8}$/.test(v) ? "+237" + v : v,
    placeholder: "+237 6 71 23 45 67",
    hint:        "+2376XXXXXXXX or 6XXXXXXXX",
  },
  "+264": {
    regex:       /^(\+2648\d{8}|08\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+264" + v.slice(1) : v,
    placeholder: "+264 81 123 4567",
    hint:        "+2648XXXXXXXX or 08XXXXXXXX",
  },
  "+257": {
    regex:       /^(\+257[67]\d{7}|[67]\d{7})$/,
    normalize:   v => /^[67]\d{7}$/.test(v) ? "+257" + v : v,
    placeholder: "+257 79 123 456",
    hint:        "+257XXXXXXXX or 7XXXXXXX / 6XXXXXXX",
  },
  "+243": {
    regex:       /^(\+243[89]\d{8}|0[89]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+243" + v.slice(1) : v,
    placeholder: "+243 812 345 678",
    hint:        "+243XXXXXXXXX or 08XXXXXXXX / 09XXXXXXXX",
  },
  "+211": {
    regex:       /^(\+211[19]\d{8}|0[19]\d{8})$/,
    normalize:   v => v.startsWith("0") ? "+211" + v.slice(1) : v,
    placeholder: "+211 912 345 678",
    hint:        "+211XXXXXXXXX or 09XXXXXXXX",
  },
  "+258": {
    regex:       /^(\+258[8]\d{8}|8\d{8})$/,
    normalize:   v => /^8\d{8}$/.test(v) ? "+258" + v : v,
    placeholder: "+258 84 123 4567",
    hint:        "+2588XXXXXXXX or 8XXXXXXXX",
  },
};

/**
 * A profile for a dial code we have no exact rules for: accept the number in
 * full international form (or a local 0-number, expanded with the code)
 * instead of holding it to Kenya's format.
 */
function genericProfile(code) {
  const cc = /^\+\d{1,4}$/.test(code || "") ? code : "+256";
  const digits = cc.slice(1);
  return {
    regex:       new RegExp(`^(\\+${digits}\\d{7,10}|0\\d{7,10})$`),
    normalize:   v => v.startsWith("0") ? cc + v.slice(1) : v,
    placeholder: `${cc} …`,
    hint:        `${cc} followed by the number`,
  };
}

/**
 * Returns the phone profile for the workspace's phone_country_code.
 * A code we don't list gets a lenient profile in that country's code.
 */
export function getPhoneProfile(phoneCountryCode) {
  return PHONE_PROFILES[phoneCountryCode] || genericProfile(phoneCountryCode);
}


// The country list itself (currency, symbol, dial code, timezone per country)
// comes from the backend: see hooks/useCountries.js.

/** Languages an organization can record for its clients (backend LANGUAGES). */
export const CLIENT_LANGUAGES = [
  { code: "en", label: "English" },
  { code: "fr", label: "French" },
  { code: "sw", label: "Swahili" },
  { code: "pt", label: "Portuguese" },
  { code: "ar", label: "Arabic" },
  { code: "es", label: "Spanish" },
  { code: "am", label: "Amharic" },
  { code: "rw", label: "Kinyarwanda" },
  { code: "de", label: "German" },
  { code: "nl", label: "Dutch" },
  { code: "it", label: "Italian" },
];

/** "Africa/Dar_es_Salaam" → "Dar es Salaam (UTC+3)". */
export function timezoneLabel(tz) {
  const city = String(tz || "").split("/").pop().replace(/_/g, " ");
  try {
    const off = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "shortOffset" })
      .formatToParts(new Date()).find(p => p.type === "timeZoneName")?.value?.replace("GMT", "UTC");
    return off ? `${city} (${off === "UTC" ? "UTC+0" : off})` : city;
  } catch {
    return city;
  }
}


// ── Currency formatting ───────────────────────────────────────────────────────

/**
 * Format a number as currency using the workspace locale and symbol.
 *
 * @param {number|string} value
 * @param {object} localization  — from useLocalization()
 * @param {object} options       — override minimumFractionDigits etc.
 * @returns {string}  e.g. "USh 12,500.00"
 */
export function formatCurrency(value, localization = {}, options = {}) {
  const {
    currencyCode   = "UGX",
    currencySymbol = "USh",
    locale         = "en-UG",
  } = localization;

  const n = Number(value ?? 0);
  if (Number.isNaN(n)) return `${currencySymbol} —`;

  const formatted = n.toLocaleString(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    ...options,
  });

  return `${currencySymbol} ${formatted}`;
}

/**
 * Format a number as a compact currency (no decimals, with K/M suffix).
 * e.g. 1250000 → "USh 1.25M"
 */
export function formatCurrencyCompact(value, localization = {}) {
  const { currencySymbol = "USh", locale = "en-UG" } = localization;
  const n = Number(value ?? 0);
  if (Number.isNaN(n)) return `${currencySymbol} —`;
  const formatted = n.toLocaleString(locale, { notation: "compact", maximumFractionDigits: 2 });
  return `${currencySymbol} ${formatted}`;
}


// ── Phone formatting ──────────────────────────────────────────────────────────

/**
 * Normalize a phone number to E.164 format using the workspace country code.
 * e.g. "0772123456" + "+256" → "+256772123456"
 */
export function normalizePhone(value, phoneCountryCode = "+256") {
  if (!value) return value;
  const profile = getPhoneProfile(phoneCountryCode);
  return profile.normalize(value.trim().replace(/\s+/g, ""));
}

/**
 * Return a react-hook-form `register` options object for phone validation,
 * adapted to the current workspace country.
 */
export function phoneRegisterOptions(localization = {}, { required = true } = {}) {
  const profile = getPhoneProfile(localization.phoneCountryCode);
  return {
    ...(required ? { required: "Phone number is required" } : {}),
    pattern: {
      value:   profile.regex,
      message: `Enter a valid number: ${profile.hint}`,
    },
  };
}


// ── Date formatting ───────────────────────────────────────────────────────────

/**
 * Format an ISO date/datetime string using the workspace locale and timezone.
 * Default produces "5 Jun 2026" style.
 *
 * `iso` values with a time component (disbursement_date, application_date,
 * created_at, ...) are real instants — often close to local midnight for
 * early-morning disbursements. Without an explicit `timeZone`,
 * toLocaleDateString() resolves the calendar day using the *viewer's*
 * browser/OS timezone, which silently renders the wrong day whenever the
 * viewer isn't in the workspace's own timezone. Always pin `timeZone` to
 * `localization.timezone` (falls back to the workspace default, Africa/Kampala).
 */
export function formatDate(iso, localization = {}, options = { day: "numeric", month: "short", year: "numeric" }) {
  if (!iso) return "—";
  const { locale = "en-UG", timezone = "Africa/Kampala" } = localization;
  try {
    return new Date(iso).toLocaleDateString(locale, { ...options, timeZone: timezone });
  } catch {
    return iso;
  }
}

export function formatDateTime(iso, localization = {}) {
  return formatDate(iso, localization, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/**
 * { date: "22 Oct 2026", time: "12:04 PM" | null } for a transaction
 * timestamp. Manually recorded transactions carry only a date (stored as
 * local midnight), so a 00:00 time is dropped rather than shown as "12:00 AM".
 */
export function formatTransactionDate(iso, localization = {}) {
  if (!iso) return { date: "—", time: null };
  const { locale = "en-UG", timezone = "Africa/Kampala" } = localization;
  try {
    const d = new Date(iso);
    const parts = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: timezone }).format(d);
    // A bare "YYYY-MM-DD" has no time at all (and parses as UTC midnight).
    const hasTime = /T\d/.test(String(iso)) && parts !== "00:00";
    return {
      date: d.toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric", timeZone: timezone }),
      time: hasTime ? d.toLocaleTimeString(locale, { hour: "numeric", minute: "2-digit", timeZone: timezone }) : null,
    };
  } catch {
    return { date: String(iso), time: null };
  }
}

// ── Country wording ───────────────────────────────────────────────────────────

/** What the client's tax number is called, in every country. */
export const TAX_ID_LABEL = "Tax Identification Number";

/** react-hook-form pattern for a national ID: 7–9 digits in Kenya, letters and digits elsewhere (Uganda's has 14). */
export function nationalIdPattern(countryCode) {
  return countryCode === "KE"
    ? { value: /^\d{7,9}$/, message: "Enter a valid 7–9 digit National ID" }
    : { value: /^[A-Za-z0-9][A-Za-z0-9 /-]{4,29}$/, message: "Enter a valid National ID" };
}

/** A client's home area on one line, narrowest part first. */
export function clientArea(m) {
  return (m.district || m.sub_county || m.parish || m.village
    ? [m.village, m.parish, m.sub_county, m.county, m.district]
    : [m.town, m.city || m.county]).filter(Boolean).join(", ");
}
