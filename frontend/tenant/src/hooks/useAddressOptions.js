import { useEffect, useRef, useState } from "react";
import { useWatch } from "react-hook-form";

const DISTRICTS = import.meta.glob("../data/locations/ug/*.json", { import: "default" });
const load = (name) => DISTRICTS[`../data/locations/ug/${name}.json`]();

const WITHIN = ["county", "sub_county", "parish", "village"];   // inside a district, widest first
const ALL = ["district", ...WITHIN];
const norm = (s) => (s || "").trim().toLowerCase().replace(/\s+/g, " ");
const same = (a, b) => norm(a) === norm(b);
// "Masaka District" and "Masaka City" use Masaka's list.
const bare = (s) => norm(s).replace(/ (district|city)$/, "");

// { county: { sub_county: { parish: [village] } } } → one row per village
const flatten = (tree) => Object.entries(tree).flatMap(([county, subs]) =>
  Object.entries(subs).flatMap(([sub_county, parishes]) => {
    const ps = Object.entries(parishes);
    if (!ps.length) return [{ county, sub_county, parish: "", village: "" }];
    return ps.flatMap(([parish, villages]) =>
      (villages.length ? villages : [""]).map((village) => ({ county, sub_county, parish, village })));
  }));

/* Suggestions for the address levels (Uganda: district down to village), each narrowed by the wider
   ones. Staff can still type a place that isn't listed. Picking a narrow level first (say the
   sub-county) fills in the wider ones when there's only one place it can be. */
export default function useAddressOptions({ country, control, setValue, keys }) {
  const on = country === "UG" && keys.length > 0;
  const watched = useWatch({ control, name: ALL });
  const values = Object.fromEntries(ALL.map((k, i) => [k, watched[i] || ""]));
  const latest = useRef(values);
  latest.current = values;
  const [index, setIndex] = useState({});     // district name → file
  const [area, setArea] = useState({ slug: null, rows: [] });
  const [failed, setFailed] = useState(false);   // a list didn't download
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (on) load("index").then(setIndex).catch(() => setFailed(true));
  }, [on, attempt]);

  const slug = on ? index[Object.keys(index).find((d) => bare(d) === bare(values.district))] : undefined;

  useEffect(() => {
    if (!slug || slug === area.slug) return undefined;
    let stale = false;
    load(slug).then((tree) => {
      if (stale) return;
      const rows = flatten(tree);
      // A different district: drop what was picked from the old one's lists.
      let left = rows;
      WITHIN.forEach((k) => {
        const v = latest.current[k];
        if (!v) return;
        const here = left.filter((r) => same(r[k], v));
        if (here.length) left = here;
        else if (area.rows.some((r) => same(r[k], v))) setValue(k, "", { shouldDirty: true });
      });
      setArea({ slug, rows });
    }).catch(() => { if (!stale) setFailed(true); });
    return () => { stale = true; };
  }, [slug, area, setValue, attempt]);

  const rows = slug && slug === area.slug ? area.rows : [];
  const inside = (k, vals) => {
    const wider = WITHIN.slice(0, WITHIN.indexOf(k)).filter((w) => vals[w]);
    return rows.filter((r) => wider.every((w) => same(r[w], vals[w])));
  };

  const options = (k) => (k === "district"
    ? Object.keys(index)
    : [...new Set(inside(k, values).map((r) => r[k]))].filter(Boolean).sort((a, b) => a.localeCompare(b)));

  // Call with each change to level `k`.
  const picked = (k, value) => {
    if (k === "district" || !value) return;
    let left = inside(k, values).filter((r) => same(r[k], value));
    if (!left.length) return;                  // still typing, or not a listed place
    const at = WITHIN.indexOf(k);
    WITHIN.slice(0, at).filter((w) => !values[w] && keys.includes(w)).forEach((w) => {
      const found = new Set(left.map((r) => r[w]));
      if (found.size === 1) setValue(w, [...found][0], { shouldDirty: true, shouldValidate: true });
    });
    // Listed places that aren't inside this one were picked before it changed.
    WITHIN.slice(at + 1).filter((n) => values[n]).forEach((n) => {
      const here = left.filter((r) => same(r[n], values[n]));
      if (here.length) left = here;
      else if (rows.some((r) => same(r[n], values[n]))) setValue(n, "", { shouldDirty: true });
    });
  };

  // Choosing from the list keeps the place's own spelling ("Kisenyi II").
  const choose = (k, value) => {
    setValue(k, value, { shouldDirty: true, shouldValidate: true });
    picked(k, value);
  };

  // Why a level has nothing to choose from.
  const emptyNote = (k) => {
    if (failed) return "The list didn't load. Check your connection, or type it in.";
    if (k === "district") return "Loading…";
    if (!values.district) return "Choose the district first.";
    if (!slug) return Object.keys(index).length ? `No list for "${values.district}". Type it in.` : "Loading…";
    if (slug !== area.slug) return "Loading…";
    return "Nothing listed here. Type it in.";
  };

  const retry = () => { if (failed) { setFailed(false); setAttempt((n) => n + 1); } };

  return { options, picked, choose, emptyNote, retry };
}
