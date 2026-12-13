// Estimates how long an SMS template is once it's actually sent, and how
// many SMS credits it uses. Placeholders like {{ member_name }} are swapped
// for typical real values, and {% if %} blocks keep their longest branch
// (worst case), so the count reflects what members receive — not the
// template syntax, which is never sent.

// Typical values, formatted the way the backend fills them in.
const SAMPLE_VALUES = {
  member_name: "Mary Wanjiku",
  member_first_name: "Wanjiku",
  first_name: "Wanjiku",
  member_full_name: "Mary Wanjiku Kamau",
  guarantor_name: "John Otieno",
  officer_name: "Peter Mwangi",
  loan_ref: "LN26001",
  old_loan_ref: "LN26001",
  new_loan_ref: "LN26002",
  amount: "12,500.0",
  amount_due: "12,500.0",
  amount_paid: "12,500.0",
  balance: "12,500.0",
  outstanding_balance: "12,500.0",
  new_outstanding_balance: "12,500.0",
  principal_amount: "10,000.0",
  new_principal: "10,000.0",
  disbursed_amount: "9,500.0",
  total_repayment: "12,500.0",
  penalty_amount: "625.0",
  arrears_amount: "2,500.0",
  target_amount: "500,000.0",
  individual_target_amount: "100,000.0",
  collected_amount: "350,000.0",
  collection_rate: "70",
  due_date: "20 Nov 2026",
  new_due_date: "20 Dec 2026",
  month_label: "November 2026",
  period_label: "November 2026",
  till_number: "123456",
  paybill_number: "123456",
  account_number: "LN26001",
  contact_phone: "0712345678",
  otp_code: "123456",
  passcode: "1234",
  raw_password: "Ab3xY9kQ",
  missed_count: "2",
  field_label: "Phone number",
  app_download_link: "https://play.google.com/store/apps/details?id=com.lendpoint.app",
};
const UNKNOWN_PLACEHOLDER = "xxxxxxxxxx"; // 10 chars for anything not listed

// GSM-7: the standard SMS alphabet. Extension chars cost 2 each; any
// character outside it (emoji, curly quotes) switches the whole message to
// Unicode, which fits far less per SMS.
const GSM_BASIC = new Set(
  "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?" +
  "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
);
const GSM_EXTENDED = new Set("^{}\\[~]|€\f");

// Resolve {% if %}/{% elif %}/{% else %}/{% endif %}, keeping the longest branch.
function resolveConditionals(text) {
  const tag = /\{%\s*(if|elif|else|endif)\b[^%]*%\}/g;
  const root = { branches: [[]] };
  const stack = [root];
  let last = 0;
  let m;
  const push = (piece) => {
    const top = stack[stack.length - 1];
    top.branches[top.branches.length - 1].push(piece);
  };
  while ((m = tag.exec(text))) {
    push(text.slice(last, m.index));
    last = tag.lastIndex;
    const kind = m[1];
    if (kind === "if") {
      const node = { branches: [[]] };
      push(node);
      stack.push(node);
    } else if ((kind === "elif" || kind === "else") && stack.length > 1) {
      stack[stack.length - 1].branches.push([]);
    } else if (kind === "endif" && stack.length > 1) {
      stack.pop();
    }
  }
  push(text.slice(last));
  const render = (node) => {
    const options = node.branches.map((parts) =>
      parts.map((p) => (typeof p === "string" ? p : render(p))).join("")
    );
    // Root has one branch; an {% if %} without {% else %} may also render nothing
    return options.reduce((a, b) => (fillPlaceholders(b).length > fillPlaceholders(a).length ? b : a), "");
  };
  return render(root);
}

function fillPlaceholders(text, organizationName) {
  const orgName = organizationName || "Your Organization";
  const values = {
    ...SAMPLE_VALUES,
    organization_name: orgName,
    sacco_name: orgName,
    brand_signature: `by ${orgName} Team`,
  };
  return text.replace(/\{\{\s*([\w.]+)\s*(\|[^}]*)?\}\}/g, (_, name, filter) => {
    if (filter && /pluralize/.test(filter)) return "s";
    return values[name] ?? UNKNOWN_PLACEHOLDER;
  });
}

export function smsStats(template, organizationName) {
  const filled = fillPlaceholders(resolveConditionals(template || ""), organizationName)
    .replace(/\{#[\s\S]*?#\}/g, "") // template comments aren't sent
    .trim();

  const chars = [...filled];
  const unicode = chars.some((c) => !GSM_BASIC.has(c) && !GSM_EXTENDED.has(c));
  const length = unicode
    ? filled.length // UTF-16 units: an emoji takes 2
    : chars.reduce((n, c) => n + (GSM_EXTENDED.has(c) ? 2 : 1), 0);

  const single = unicode ? 70 : 160;
  const perPart = unicode ? 67 : 153;
  const parts = length === 0 ? 0 : length <= single ? 1 : Math.ceil(length / perPart);

  return { preview: filled, length, parts, unicode, single };
}
