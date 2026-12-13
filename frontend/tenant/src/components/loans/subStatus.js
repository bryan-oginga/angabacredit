/* Loan sub-statuses (the organisation's own labels under a loan's status). */

// Colour keys stored on the sub-status → pill classes (light + dark).
export const SUB_STATUS_COLOURS = {
  slate:  { pill: "bg-slate-100 text-slate-700 ring-slate-200 dark:bg-slate-500/15 dark:text-slate-300 dark:ring-slate-500/30", dot: "bg-slate-500" },
  red:    { pill: "bg-red-50 text-red-700 ring-red-200 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-500/30", dot: "bg-red-500" },
  orange: { pill: "bg-orange-50 text-orange-700 ring-orange-200 dark:bg-orange-500/10 dark:text-orange-300 dark:ring-orange-500/30", dot: "bg-orange-500" },
  amber:  { pill: "bg-amber-50 text-amber-800 ring-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-500/30", dot: "bg-amber-500" },
  green:  { pill: "bg-emerald-50 text-emerald-700 ring-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-500/30", dot: "bg-emerald-500" },
  teal:   { pill: "bg-teal-50 text-teal-700 ring-teal-200 dark:bg-teal-500/10 dark:text-teal-300 dark:ring-teal-500/30", dot: "bg-teal-500" },
  blue:   { pill: "bg-sky-50 text-sky-700 ring-sky-200 dark:bg-sky-500/10 dark:text-sky-300 dark:ring-sky-500/30", dot: "bg-sky-500" },
  violet: { pill: "bg-violet-50 text-violet-700 ring-violet-200 dark:bg-violet-500/10 dark:text-violet-300 dark:ring-violet-500/30", dot: "bg-violet-500" },
  pink:   { pill: "bg-pink-50 text-pink-700 ring-pink-200 dark:bg-pink-500/10 dark:text-pink-300 dark:ring-pink-500/30", dot: "bg-pink-500" },
};

export const subStatusStyle = (colour) => SUB_STATUS_COLOURS[colour] ?? SUB_STATUS_COLOURS.slate;

// Which sub-status group a loan status belongs to (null = none allowed).
export const groupForStatus = (status) => ({
  Active: "active", Disbursed: "active", Written_Off: "written_off", "Written Off": "written_off", Closed: "closed",
}[status] ?? null);

export const GROUP_LABELS = { active: "Open", written_off: "Defaulted (written off)", closed: "Closed" };
