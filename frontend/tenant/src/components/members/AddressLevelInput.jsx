import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const MAX_SHOWN = 200;   // a district can have 1,000+ villages; typing narrows them

/* One address level: a dropdown of the places in `address` (useAddressOptions) that also takes a
   typed place. Its own list, not a <datalist>: those show nothing, with no reason why, on some
   phones and until a wider level is filled in. `field` is the register() result. */
export default function AddressLevelInput({ level, field, address, className }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");     // what was typed since opening; "" lists everything
  const [active, setActive] = useState(-1);
  const input = useRef(null);
  const listRef = useRef(null);

  const all = open ? address.options(level.key) : [];
  const q = query.trim().toLowerCase();
  const starts = all.filter((o) => o.toLowerCase().startsWith(q));
  const matches = q ? [...starts, ...all.filter((o) => !starts.includes(o) && o.toLowerCase().includes(q))] : all;
  const shown = matches.slice(0, MAX_SHOWN);
  const note = !all.length ? address.emptyNote(level.key)
    : !matches.length ? "Not on the list. You can keep what you typed."
    : matches.length > MAX_SHOWN ? `Type to search ${matches.length.toLocaleString()} places.` : "";

  const show = () => { if (!open) { setQuery(""); setActive(-1); setOpen(true); address.retry(); } };
  const choose = (value) => { address.choose(level.key, value); setOpen(false); };

  useEffect(() => {
    if (active >= 0) listRef.current?.children[active]?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const onKeyDown = (e) => {
    if (e.key === "Escape" || e.key === "Tab") setOpen(false);
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) show();
      else setActive((a) => Math.max(0, Math.min(shown.length - 1, a + (e.key === "ArrowDown" ? 1 : -1))));
    } else if (e.key === "Enter" && open && shown[active]) {
      e.preventDefault();
      choose(shown[active]);
    }
  };

  return (
    <div className="relative">
      <Input maxLength={100} autoComplete="off" placeholder="Choose or type" role="combobox"
        aria-expanded={open} aria-label={level.label} className={cn(className, "pr-9")} {...field}
        ref={(el) => { input.current = el; field.ref(el); }}
        onFocus={show} onClick={show} onKeyDown={onKeyDown}
        onBlur={(e) => { setOpen(false); field.onBlur(e); }}
        onChange={(e) => {
          field.onChange(e);
          setQuery(e.target.value); setActive(-1); setOpen(true);
          address.picked(level.key, e.target.value);
        }} />
      <button type="button" tabIndex={-1} aria-label={`Show ${level.label} list`}
        className="absolute inset-y-0 right-0 flex w-9 items-center justify-center text-muted-foreground"
        onMouseDown={(e) => { e.preventDefault(); if (open) setOpen(false); else { input.current?.focus(); show(); } }}>
        <ChevronDown className="h-4 w-4" />
      </button>
      {open && (shown.length > 0 || note) && (
        <div className="absolute z-50 mt-1 w-full rounded-md border border-border bg-popover text-popover-foreground shadow-md"
          onMouseDown={(e) => e.preventDefault()}>
          <ul ref={listRef} role="listbox" className="max-h-56 overflow-y-auto">
            {shown.map((o, i) => (
              <li key={o} role="option" aria-selected={i === active} onClick={() => choose(o)}
                className={cn("cursor-pointer px-3 py-2 text-sm hover:bg-muted", i === active && "bg-muted")}>{o}</li>
            ))}
          </ul>
          {note && <p className="px-3 py-2 text-xs text-muted-foreground">{note}</p>}
        </div>
      )}
    </div>
  );
}
