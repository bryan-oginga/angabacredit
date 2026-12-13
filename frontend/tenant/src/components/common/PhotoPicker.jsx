import React, { useEffect, useState } from "react";
import { FileText, ImagePlus, X } from "lucide-react";
import { cn } from "@/lib/utils";

/* One photo, at the height of a text input: upload or drop, preview, change, remove. */
export default function PhotoPicker({ file, onPick, onRemove, icon: Icon = ImagePlus, accept = "image/*", text = "Upload or drop a photo" }) {
  const [preview, setPreview] = useState(null);
  const [over, setOver] = useState(false);
  useEffect(() => {
    if (!file) { setPreview(null); return undefined; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  const drop = (e) => {
    e.preventDefault(); setOver(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped?.type.startsWith("image/") || (dropped?.type === "application/pdf" && accept.includes(".pdf"))) onPick({ target: { files: [dropped] } });
  };
  const input = <input type="file" accept={accept} className="sr-only" onChange={onPick} />;
  if (!file) {
    return (
      <label onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}
        className={cn("flex h-10 cursor-pointer items-center gap-2 rounded-md border border-dashed bg-background px-3 text-sm text-foreground transition-colors focus-within:border-brand-primary",
          over ? "border-brand-primary bg-brand-primary/5" : "border-input hover:border-brand-primary/50 hover:bg-muted/40")}>
        <Icon className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />
        <span className="truncate">{text}</span>
        {input}
      </label>
    );
  }
  return (
    <div className="flex h-10 items-center gap-2 rounded-md border border-input px-2 text-sm">
      {file.type.startsWith("image/")
        ? <img src={preview || undefined} alt="" className="h-7 w-7 shrink-0 rounded object-cover" />
        : <FileText className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />}
      <span className="min-w-0 flex-1 truncate text-foreground">{file.name}</span>
      <label className="cursor-pointer text-xs font-medium text-brand-primary hover:underline dark:text-brand-secondary">Change{input}</label>
      <button type="button" aria-label="Remove file" title="Remove" onClick={onRemove} className="text-muted-foreground hover:text-red-500"><X className="h-4 w-4" /></button>
    </div>
  );
}
