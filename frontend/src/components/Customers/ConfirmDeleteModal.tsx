import React, { useState } from 'react';
import { AlertTriangle, X } from 'lucide-react';

interface Props {
  title: string;
  /** What will happen, in plain words. */
  children: React.ReactNode;
  confirmLabel?: string;
  busy?: boolean;
  error?: string;
  onConfirm: (reason: string) => void;
  onClose: () => void;
}

/** Asks before something is deleted in Tally. The reason is optional and goes in the audit log. */
export const ConfirmDeleteModal: React.FC<Props> = ({ title, children, confirmLabel = 'Delete', busy, error, onConfirm, onClose }) => {
  const [reason, setReason] = useState('');
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <form
        onSubmit={(e) => { e.preventDefault(); onConfirm(reason.trim()); }}
        className="w-full max-w-md bg-surface border border-border rounded-xl shadow-xl"
      >
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-border">
          <h3 className="font-bold text-sm text-text flex items-center gap-2"><AlertTriangle className="w-4 h-4 text-rose-400" />{title}</h3>
          <button type="button" data-dialog-close onClick={onClose} className="p-1 text-text-muted hover:text-text" aria-label="Close"><X className="w-4 h-4" /></button>
        </div>
        <div className="p-5 space-y-3 text-sm text-text">
          <div className="text-text-muted">{children}</div>
          <label className="block">
            <span className="block text-xs font-semibold text-text-muted mb-1">Reason (optional, saved in the audit log)</span>
            <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} aria-label="Reason"
              className="w-full bg-background border border-border rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-primary" />
          </label>
          {error && <div className="text-xs text-rose-400" role="alert">{error}</div>}
        </div>
        <div className="flex justify-end gap-2 px-5 py-3.5 border-t border-border">
          <button type="button" onClick={onClose} className="px-4 py-2 text-sm font-semibold border border-border rounded-lg text-text hover:bg-surface-raised">Cancel</button>
          <button type="submit" disabled={busy} className="px-4 py-2 text-sm font-bold rounded-lg bg-rose-600 hover:bg-rose-500 text-white disabled:opacity-50">
            {busy ? 'Working...' : confirmLabel}
          </button>
        </div>
      </form>
    </div>
  );
};
