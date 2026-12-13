/* What actually went wrong with a request, in words staff can act on or read out to support. */

const SKIP = new Set(["success", "status", "status_code", "code", "error_ref"]);
const FORM_LEVEL = new Set(["detail", "message", "error", "errors", "non_field_errors", "__all__"]);

const words = (key) => {
  const s = key.replace(/^custom_fields\./, "").replaceAll("_", " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

/* DRF errors, however nested: { field: ["…"], collateral: [{}, { name: "…" }] } → "Collateral 2: Name: …" */
function flatten(v, label = "") {
  if (v === null || v === undefined || typeof v === "boolean" || v === "") return [];
  if (Array.isArray(v)) {
    const several = v.length > 1;
    return v.flatMap((x, i) => flatten(x, x && typeof x === "object" && several ? `${label} ${i + 1}`.trim() : label));
  }
  if (typeof v === "object") {
    return Object.entries(v).filter(([k]) => !SKIP.has(k))
      .flatMap(([k, x]) => flatten(x, FORM_LEVEL.has(k) ? label : [label, words(k)].filter(Boolean).join(": ")));
  }
  return [label ? `${label}: ${v}` : String(v)];
}

const VAGUE = /^(please fix the errors below\.?|something went wrong.*|validation (error|failed)\.?)$/i;
const text = (v) => (typeof v === "string" && v.trim() && !VAGUE.test(v.trim()) ? v.trim() : null);

export function apiErrorMessage(err, fallback = "Something went wrong.") {
  const res = err?.response;
  if (!res) {
    if (!err?.isAxiosError) return err?.message ? `${fallback} (${err.message})` : fallback;
    if (err.code === "ERR_CANCELED") return fallback;
    if (err.code === "ECONNABORTED" || err.code === "ETIMEDOUT") {
      return "The request took too long and timed out, usually slow internet or large files. Check whether it was saved before trying again.";
    }
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      return "You're offline. Connect to the internet and try again.";
    }
    return "The connection dropped before we got an answer. Check your internet, and whether it was saved, before trying again.";
  }

  if (res.status === 413) return "The files are too large to upload. Use smaller photos or PDFs.";
  if (res.status === 429) return "Too many requests. Wait a minute and try again.";

  const d = res.data;
  if (d && typeof d === "object" && !(typeof Blob !== "undefined" && d instanceof Blob)) {
    const said = text(d.readable) || text(d.message) || text(d.detail) || text(d.error);
    if (said) return said;
    const all = flatten(d.errors || d).filter(text);
    if (all.length) return all.slice(0, 4).join(" · ");
  }
  if ([502, 503, 504].includes(res.status)) return `The system is busy or updating. Try again in a minute. (Error ${res.status})`;
  if (res.status === 403) return "You don't have permission to do this.";
  return `${fallback} (Error ${res.status})`;
}
