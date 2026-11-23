import React, { useRef, useState } from 'react';
import { Paperclip, X, FileText, Image as ImageIcon } from 'lucide-react';
import { ACCEPT, checkFile, formatSize } from './attachments';

/**
 * Optional file picker (JPG / PNG / PDF, up to 10 MB each). Files are only
 * uploaded when the form is saved.
 */
export const AttachmentPicker: React.FC<{
  label: string;
  hint: string;
  files: File[];
  onChange: (files: File[]) => void;
  disabled?: boolean;
}> = ({ label, hint, files, onChange, disabled }) => {
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);

  const add = (list: FileList | null) => {
    if (!list) return;
    const next = [...files];
    for (const f of Array.from(list)) {
      const problem = checkFile(f);
      if (problem) {
        setError(problem);
        continue;
      }
      if (next.length >= 10) {
        setError('At most 10 files.');
        break;
      }
      if (!next.some((x) => x.name === f.name && x.size === f.size)) next.push(f);
    }
    onChange(next);
  };

  return (
    <div className="space-y-1.5">
      <div className="text-2xs uppercase tracking-wider text-text-muted font-bold flex items-center gap-1.5">
        <Paperclip className="w-3.5 h-3.5" /> {label} <span className="normal-case font-normal tracking-normal">(optional)</span>
      </div>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          if (!disabled) add(e.dataTransfer.files);
        }}
        className={`flex flex-wrap items-center gap-2 rounded-lg border border-dashed px-3 py-2.5 text-xs transition-colors ${
          drag ? 'border-primary bg-primary/10' : 'border-border bg-background'
        }`}
      >
        <button
          type="button"
          tabIndex={-1}
          disabled={disabled}
          onClick={() => input.current?.click()}
          className="px-2.5 py-1 rounded border border-border text-text hover:bg-surface-raised disabled:opacity-50"
        >
          Choose files
        </button>
        <span className="text-text-muted">{hint}</span>
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPT}
          className="hidden"
          tabIndex={-1}
          onChange={(e) => {
            setError(null);
            add(e.target.files);
            e.target.value = '';
          }}
        />
      </div>
      {error && <div className="text-2xs text-rose-400">{error}</div>}
      {files.length > 0 && (
        <ul className="space-y-1">
          {files.map((f, i) => (
            <li key={f.name + f.size} className="flex items-center justify-between gap-2 text-xs bg-surface-raised border border-border rounded px-2.5 py-1.5">
              <span className="flex items-center gap-2 min-w-0">
                {f.type === 'application/pdf' || /\.pdf$/i.test(f.name) ? (
                  <FileText className="w-3.5 h-3.5 text-rose-300 shrink-0" />
                ) : (
                  <ImageIcon className="w-3.5 h-3.5 text-sky-300 shrink-0" />
                )}
                <span className="truncate text-text">{f.name}</span>
                <span className="text-text-muted shrink-0">{formatSize(f.size)}</span>
              </span>
              <button
                type="button"
                tabIndex={-1}
                aria-label={`Remove ${f.name}`}
                onClick={() => onChange(files.filter((_, j) => j !== i))}
                className="p-0.5 text-text-muted hover:text-rose-400"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};
