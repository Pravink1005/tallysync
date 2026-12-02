import React from 'react';

export type Tone = 'default' | 'error' | 'warn' | 'success' | 'info';
const TONE: Record<Tone, string> = { default: 'text-text', error: 'text-error', warn: 'text-warn', success: 'text-success', info: 'text-info' };

/** A summary figure at the top of a page: label, the amount, and one line under it. `tag` is a small word in the corner, e.g. Creditors or Debtors. */
export const StatCard: React.FC<{ label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: Tone; subTone?: Tone; tag?: string }> = ({
  label, value, sub, tone = 'default', subTone = 'default', tag,
}) => (
  <div className="bg-surface border border-border rounded-xl p-5 min-w-0">
    <div className="flex items-start justify-between gap-2">
      <div className="text-sm font-semibold text-text-muted">{label}</div>
      {tag && <span className="shrink-0 rounded-full bg-surface-raised border border-border px-2 py-0.5 text-3xs font-bold uppercase tracking-wide text-text-muted">{tag}</span>}
    </div>
    <div className={`text-2xl font-bold font-mono mt-1.5 ${TONE[tone]}`}>{value}</div>
    {sub != null && sub !== '' && <div className={`text-sm mt-1 ${subTone === 'default' ? 'text-text-muted' : TONE[subTone]}`}>{sub}</div>}
  </div>
);
