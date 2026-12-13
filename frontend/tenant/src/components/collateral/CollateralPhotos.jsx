import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Camera, ImageOff, ImagePlus, Loader2, X } from "lucide-react";

/* Photos of an item securing a loan. They're kept as loan documents linked to
   the item, so they're fetched with the auth header, never from a public URL. */

const MAX_PHOTOS = 10;
const MAX_BYTES = 10 * 1024 * 1024;
const IMAGE = /\.(jpe?g|png|webp|gif)$/i;

export const isPhoto = (doc) => IMAGE.test(doc.original_name || "");

/* Upload one item's photos. Returns how many failed. */
export async function uploadCollateralPhotos(loanId, collateralId, files) {
  let failed = 0;
  for (const f of files || []) {
    try {
      await LoanService.uploadDocument("loan", loanId, f,
        { title: f.name.replace(/\.[^.]+$/, ""), category: "photo", collateral: collateralId });
    } catch { failed += 1; }
  }
  return failed;
}

function Preview({ file, onRemove }) {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return (
    <div className="relative">
      {url && <img src={url} alt={file.name} className="h-20 w-20 rounded-lg border border-border object-cover" />}
      {onRemove && (
        <button type="button" onClick={onRemove} title="Remove photo" aria-label="Remove photo"
          className="absolute -right-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-red-500 text-white shadow-sm">
          <X className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}

/* Chosen photos (File objects), not uploaded yet. Without onChange: just shows them. */
export function PhotoPicker({ files = [], onChange }) {
  const [problem, setProblem] = useState("");
  const add = (e) => {
    const picked = Array.from(e.target.files || []);
    e.target.value = "";
    const ok = picked.filter((f) => IMAGE.test(f.name) && f.size <= MAX_BYTES);
    setProblem(ok.length < picked.length ? "Photos must be JPG, PNG, WEBP or GIF, up to 10 MB each."
      : files.length + ok.length > MAX_PHOTOS ? `Up to ${MAX_PHOTOS} photos per item.` : "");
    onChange([...files, ...ok].slice(0, MAX_PHOTOS));
  };
  const input = <input type="file" className="hidden" accept=".jpg,.jpeg,.png,.webp,.gif" multiple onChange={add} />;
  return (
    <div className="space-y-1">
      {files.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {files.map((f, i) => (
            <Preview key={`${f.name}-${f.lastModified}-${i}`} file={f}
              onRemove={onChange && (() => onChange(files.filter((_, x) => x !== i)))} />
          ))}
          {onChange && files.length < MAX_PHOTOS && (
            <label className="flex h-20 w-20 cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-border hover:border-brand-primary/40">
              <ImagePlus className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
              <span className="mt-0.5 text-[10px] text-muted-foreground">Add more</span>
              {input}
            </label>
          )}
        </div>
      ) : onChange && (
        <label className="flex h-20 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-border hover:border-brand-primary/40">
          <Camera className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
          <span className="mt-1 text-xs font-medium text-muted-foreground">Add photos</span>
          {input}
        </label>
      )}
      {problem && <p className="text-[11px] text-destructive">{problem}</p>}
    </div>
  );
}

/* A saved photo. Click to open it full size. */
export function DocumentThumb({ doc }) {
  const [url, setUrl] = useState(null);
  const [broken, setBroken] = useState(false);
  useEffect(() => {
    let live = true, made = null;
    LoanService.getDocumentBlob(doc)
      .then((blob) => { if (live) { made = URL.createObjectURL(blob); setUrl(made); } })
      .catch(() => live && setBroken(true));
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [doc.id]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <button type="button" onClick={() => LoanService.openDocument(doc)} title={doc.title || doc.original_name}
      className="flex h-20 w-20 items-center justify-center overflow-hidden rounded-lg border border-border hover:opacity-90">
      {broken ? <ImageOff className="h-5 w-5 text-muted-foreground" />
        : url ? <img src={url} alt={doc.title || doc.original_name} className="h-full w-full object-cover" onError={() => setBroken(true)} />
          : <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
    </button>
  );
}
