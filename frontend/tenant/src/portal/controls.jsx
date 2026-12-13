// A dropdown that looks the same on every device (Coffers Credit portal). Use inside <Field>.
import { Listbox, ListboxButton, ListboxOption, ListboxOptions } from '@headlessui/react';
import { CaretDownIcon, CheckIcon } from '@phosphor-icons/react';

const ANCHOR = { to: 'bottom start', gap: 6, padding: 12 };
const LIST = 'client-portal z-50 !max-h-64 space-y-0.5 rounded-xl border border-stone-200 bg-white p-1.5 shadow-pop outline-none transition duration-150 ease-out data-[closed]:-translate-y-1 data-[closed]:opacity-0';
const OPTION = 'group/option flex cursor-pointer select-none items-center justify-between gap-2 rounded-lg px-3 py-2.5 text-sm data-[focus]:bg-cp-soft data-[selected]:font-semibold data-[focus]:text-cp data-[selected]:text-cp';

// options: [value, label] pairs
export function Select({ value, onChange, options, className, ...field }) {
  return (
    <Listbox value={value ?? null} onChange={onChange}>
      <ListboxButton {...field} className={`${className} group/control flex items-center justify-between gap-2 text-left`}>
        <span className={`truncate ${value ? '' : 'text-stone-400'}`}>{options.find(([v]) => v === value)?.[1] || 'Choose'}</span>
        <CaretDownIcon className="h-4 w-4 shrink-0 text-stone-400 transition group-data-[open]/control:rotate-180" />
      </ListboxButton>
      <ListboxOptions transition modal={false} anchor={ANCHOR} className={`${LIST} w-[var(--button-width)] min-w-[180px]`}>
        {options.map(([v, label]) => (
          <ListboxOption key={v} value={v} className={OPTION}>{label}<CheckIcon className="hidden h-4 w-4 shrink-0 group-data-[selected]/option:block" /></ListboxOption>
        ))}
      </ListboxOptions>
    </Listbox>
  );
}
