import { useEffect, useState } from "react";
import apiClient from "@/services/api/apiClient";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { nationalIdPattern } from "@/utils/localization";

const NO_DETAILS = { first_name: "", middle_name: "", last_name: "", phone_number: "", alt_phone: "", email: "", national_id: "" };
const NO_FILES = { id_document: null, photo: null, secondary_document: null, other_document: null };
const EMPTY = { mode: "new", details: NO_DETAILS, registeredId: null, client: null, files: NO_FILES, onFile: {} };

const splitName = (name) => {
  const words = (name || "").trim().split(/\s+/).filter(Boolean);
  return {
    first_name: words[0] || "",
    middle_name: words.slice(1, -1).join(" "),
    last_name: words.length > 1 ? words[words.length - 1] : "",
  };
};

// Catalog keys that are rules, not details to fill in (loans/services/guarantor_rules.py).
const RULES = ["guarantor", "no_open_loan"];

/* The guarantor on a loan application. mode: "new" (typed in), "registered" (one on the
   borrower's profile) or "client" (an existing client; the server takes their details). */

export default function useGuarantor() {
  const { countryCode } = useLocalization();
  const [g, setG] = useState(EMPTY);
  const [registered, setRegisteredList] = useState([]);
  const [rules, setRules] = useState({ catalog: [], fields: [] });

  useEffect(() => {
    apiClient.get("settings/guarantor-details/").then((r) => setRules(r.data)).catch(() => {});
  }, []);

  const required = (key) => rules.fields.includes(key);
  const fullName = [g.details.first_name, g.details.middle_name, g.details.last_name]
    .map((s) => s.trim()).filter(Boolean).join(" ");
  const hasPerson = g.mode === "client" ? !!g.client
    : !!(fullName || g.details.phone_number.trim() || g.details.national_id.trim());
  const hasFiles = Object.values(g.files).some(Boolean);

  const pickRegistered = (r) => setG((s) => ({
    ...s, mode: "registered", registeredId: r.id, client: null, files: NO_FILES,
    onFile: { id_document: !!r.id_document },
    details: { ...NO_DETAILS, ...splitName(r.full_name), phone_number: r.phone_number || "", email: r.email || "",
               national_id: r.id_number || "" },
  }));

  const setMode = (mode) => {
    if (mode === g.mode) return;
    if (mode === "registered") pickRegistered(registered.find((r) => r.is_primary) || registered[0]);
    else setG({ ...EMPTY, mode });
  };

  /* Why the form can't go on yet, or null. Existing clients' own details are checked by the server. */
  const problem = ({ groupGuaranteed = false } = {}) => {
    if (!hasPerson) {
      if (g.mode !== "client" && (g.details.alt_phone.trim() || g.details.email.trim() || hasFiles)) return "Enter the guarantor's name.";
      return required("guarantor") && !groupGuaranteed ? "Add a guarantor. Every loan needs one." : null;
    }
    if (g.mode === "client") return null;
    const d = g.details;
    if (d.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(d.email.trim())) return "Enter a valid email address for the guarantor.";
    const idRule = nationalIdPattern(countryCode);
    if (d.national_id.trim() && idRule && !idRule.value.test(d.national_id.trim())) return idRule.message;
    const ok = {
      full_name: fullName.split(" ").length >= 2, phone_number: d.phone_number.trim(), alt_phone: d.alt_phone.trim(),
      national_id: d.national_id.trim(), id_document: g.files.id_document || g.onFile.id_document, photo: g.files.photo || g.onFile.photo,
    };
    const lacking = rules.catalog.filter((c) => !RULES.includes(c.key) && required(c.key) && !ok[c.key]).map((c) => c.label);
    return lacking.length ? `Still needed for the guarantor: ${lacking.join(", ")}.` : null;
  };

  /* What to send with the application. */
  const payload = () => {
    if (!hasPerson) return { guarantor: null };
    const alt_phone = g.details.alt_phone.trim();
    if (g.mode === "client") return { guarantor: { alt_phone }, guarantor_member: g.client.id };
    const { phone_number, email, national_id } = g.details;
    return {
      guarantor: { full_name: fullName, phone_number: phone_number.trim(), alt_phone, email: email.trim(), national_id: national_id.trim() },
      ...(g.mode === "registered" && g.registeredId && { registered_guarantor_id: g.registeredId }),
    };
  };

  const appendTo = (formData) => {
    const p = payload();
    formData.append("guarantor", JSON.stringify(p.guarantor));
    if (p.guarantor_member) formData.append("guarantor_member", p.guarantor_member);
    if (p.registered_guarantor_id) formData.append("registered_guarantor_id", p.registered_guarantor_id);
    if (hasPerson) Object.entries(g.files).forEach(([k, f]) => f && formData.append(`guarantor_${k}`, f));
  };

  return {
    ...g, registered, required, hasPerson, problem, payload, appendTo, pickRegistered, setMode, setRegisteredList,
    hasFiles: hasPerson && hasFiles,
    review: g.mode === "client"
      ? { name: g.client?.name, phone: g.client?.phone, alt_phone: g.details.alt_phone }
      : { name: fullName, phone: g.details.phone_number, alt_phone: g.details.alt_phone, email: g.details.email, national_id: g.details.national_id },
    setDetail: (key, v) => setG((s) => ({ ...s, details: { ...s.details, [key]: v } })),
    setFile: (key, f) => setG((s) => ({ ...s, files: { ...s.files, [key]: f } })),
    setClient: (client) => setG((s) => ({ ...s, client, files: NO_FILES, onFile: {} })),
    reset: () => { setG(EMPTY); setRegisteredList([]); },
    /* A saved LoanGuarantor, as the edit endpoint returns it. */
    load: (saved) => saved && setG({
      ...EMPTY,
      mode: saved.member ? "client" : saved.member_guarantor ? "registered" : "new",
      registeredId: saved.member_guarantor,
      client: saved.member ? { id: saved.member, name: saved.full_name, phone: saved.phone_number } : null,
      onFile: { id_document: !!saved.id_document_url, photo: !!saved.photo_url },
      details: { ...NO_DETAILS, ...splitName(saved.full_name), phone_number: saved.phone_number || "", alt_phone: saved.alt_phone || "",
                 email: saved.email || "", national_id: saved.national_id || "" },
    }),
  };
}
