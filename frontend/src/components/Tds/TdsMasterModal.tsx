import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BadgeCheck, Plus, Search, X, Eye, EyeOff, AlertTriangle } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';
import type { TdsSectionRow, TdsSectionsResponse, TdsSchedule, TdsThresholdType } from '../../types';
import { formatINR } from '../../utils/formatters';
import { TDS_THRESHOLD_LABEL } from './useTds';

const input =
  'w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary';
const label = 'block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1';

const TABS: { key: TdsSchedule; label: string }[] = [
  { key: '393(1)', label: '393(1) Resident' },
  { key: '393(3)', label: '393(3) Any person' },
  { key: 'EXEMPT', label: 'Exempt 393(4)-(11)' },
  { key: '393(2)', label: '393(2) Non-resident' },
];

interface Draft {
  category: string;
  serial: string;
  nature: string;
  rate_type: 'FIXED' | 'IN_FORCE';
  rate: string;
  no_pan_rate: string;
  threshold_type: TdsThresholdType;
  threshold_single: string;
  threshold_annual: string;
  notes: string;
  active: boolean;
  hidden: boolean;
  ca_verified: boolean;
}

const toDraft = (s?: TdsSectionRow): Draft => ({
  category: s?.category ?? '',
  serial: s?.serial ?? 'Custom',
  nature: s?.nature ?? '',
  rate_type: s?.rate_type === 'IN_FORCE' ? 'IN_FORCE' : 'FIXED',
  rate: s?.rate != null ? String(s.rate) : '',
  no_pan_rate: s?.no_pan_rate != null ? String(s.no_pan_rate) : '20',
  threshold_type: s?.threshold_type ?? 'NIL',
  threshold_single: s?.threshold_single != null ? String(s.threshold_single) : '',
  threshold_annual: s?.threshold_annual != null ? String(s.threshold_annual) : '',
  notes: s?.notes ?? '',
  active: s?.active ?? true,
  hidden: s?.hidden ?? false,
  ca_verified: s?.ca_verified ?? false,
});

const numOrNull = (v: string): number | null => (v.trim() === '' ? null : Number(v));

const needsSingle = (t: TdsThresholdType) => t === 'PER_PAYMENT' || t === 'PER_PAYMENT_OR_ANNUAL' || t === 'PER_MONTH';
const needsAnnual = (t: TdsThresholdType) => t === 'ANNUAL' || t === 'PER_PAYMENT_OR_ANNUAL' || t === 'EXCESS_ONLY';

/** Administrators: the TDS master. Rates and thresholds are data, edited here, never hard-coded. */
export const TdsMasterModal: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const { success } = useToast();
  const qc = useQueryClient();
  const [tab, setTab] = useState<TdsSchedule>('393(1)');
  const [q, setQ] = useState('');
  const [editing, setEditing] = useState<TdsSectionRow | 'new' | null>(null);
  const [draft, setDraft] = useState<Draft>(toDraft());

  const { data } = useQuery<TdsSectionsResponse>({
    queryKey: ['tds-sections-admin'],
    queryFn: async () => (await api.get<TdsSectionsResponse>('/tds/sections', { params: { include_hidden: true, include_inactive: true } })).data,
    staleTime: 0,
  });
  const all = data?.sections ?? [];
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return all.filter(
      (s) => s.schedule === tab && (!needle || `${s.category} ${s.serial} ${s.nature} ${s.payer_payee}`.toLowerCase().includes(needle)),
    );
  }, [all, tab, q]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    all.forEach((s) => { c[s.schedule] = (c[s.schedule] || 0) + 1; });
    return c;
  }, [all]);
  const hiddenInTab = rows.filter((s) => s.hidden).length;
  const unverified = all.filter((s) => !s.ca_verified && s.active && s.schedule !== 'EXEMPT').length;

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['tds-sections-admin'] });
    qc.invalidateQueries({ queryKey: ['tds-sections'] });
  };

  const save = useMutation({
    mutationFn: async () => {
      const body: Record<string, unknown> = {
        rate_type: draft.rate_type,
        rate: draft.rate_type === 'FIXED' ? numOrNull(draft.rate) : numOrNull(draft.rate),
        no_pan_rate: numOrNull(draft.no_pan_rate),
        threshold_type: draft.threshold_type,
        threshold_single: needsSingle(draft.threshold_type) ? numOrNull(draft.threshold_single) : null,
        threshold_annual: needsAnnual(draft.threshold_type) ? numOrNull(draft.threshold_annual) : null,
        notes: draft.notes,
        active: draft.active,
        hidden: draft.hidden,
        ca_verified: draft.ca_verified,
      };
      if (editing === 'new') {
        return (await api.post('/tds/sections', { ...body, category: draft.category, serial: draft.serial, nature: draft.nature })).data;
      }
      if (editing && editing.is_custom) {
        return (await api.put(`/tds/sections/${editing.id}`, { ...body, category: draft.category, serial: draft.serial, nature: draft.nature })).data;
      }
      if (editing) {
        const { notes: _n, ...rest } = body; // notes of a built-in row come from the PDF
        return (await api.put(`/tds/sections/${editing.id}`, rest)).data;
      }
      return null;
    },
    onSuccess: () => {
      refresh();
      success('TDS master saved', 'The change is recorded in the audit log.');
      setEditing(null);
    },
  });

  const toggleSchedule = useMutation({
    mutationFn: async (hidden: boolean) => (await api.put('/tds/sections/visibility', { schedule: tab, hidden })).data,
    onSuccess: (r: { changed: number }, hidden) => {
      refresh();
      success(hidden ? 'Rows hidden' : 'Rows shown', `${r.changed} row(s) of ${tab} are now ${hidden ? 'hidden from' : 'available to'} users.`);
    },
  });

  const open = (s: TdsSectionRow | 'new') => {
    setEditing(s);
    setDraft(s === 'new' ? toDraft() : toDraft(s));
  };
  const set = (patch: Partial<Draft>) => setDraft((d) => ({ ...d, ...patch }));
  const isExempt = editing !== 'new' && editing?.schedule === 'EXEMPT';
  const custom = editing === 'new' || !!(editing && editing.is_custom);

  const rateText = (s: TdsSectionRow) =>
    s.schedule === 'EXEMPT' ? 'No TDS' : s.rate_type === 'IN_FORCE' ? `Rates in force${s.rate != null ? ` (${s.rate}%)` : ''}` : `${s.rate ?? '-'}%`;

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="TDS master">
      <div className="w-full max-w-5xl max-h-[92vh] flex flex-col bg-surface border border-border rounded-lg shadow-xl">
        <div className="flex items-center justify-between px-4 py-3 border-b border-border">
          <h3 className="font-bold text-sm text-text flex items-center gap-2">
            <BadgeCheck className="w-4 h-4 text-primary" /> TDS master (Income-tax Act 2025, section 393)
          </h3>
          <button type="button" data-dialog-close onClick={onClose} className="p-1 text-text-muted hover:text-text" aria-label="Close">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-4 pt-3 space-y-2 text-xs">
          {unverified > 0 && (
            <div className="flex items-start gap-2 p-2.5 rounded-md border border-amber-500/40 bg-amber-500/10 text-text">
              <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" />
              <span>
                These rates and limits come from a compiled reference, not the Act. <b>{unverified} section{unverified === 1 ? ' is' : 's are'} not yet confirmed by your CA.</b>{' '}
                Tick <i>CA verified</i> on a row once your Chartered Accountant has checked it. Rows with a yellow note need a decision first.
              </span>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-1.5">
            {TABS.map((t) => (
              <button key={t.key} type="button" onClick={() => { setTab(t.key); setEditing(null); }}
                className={`px-3 py-1.5 rounded-md border font-bold ${tab === t.key ? 'bg-primary/10 text-primary border-primary/30' : 'border-border text-text-muted hover:text-text'}`}>
                {t.label} <span className="font-normal opacity-70">({counts[t.key] || 0})</span>
              </button>
            ))}
            <div className="ml-auto flex items-center gap-1.5">
              <div className="relative">
                <Search className="w-3.5 h-3.5 absolute left-2 top-2 text-text-muted" />
                <input aria-label="Search sections" className={`${input} pl-7 w-52`} placeholder="Search..." value={q} onChange={(e) => setQ(e.target.value)} />
              </div>
              <button type="button" onClick={() => open('new')}
                className="px-3 py-1.5 rounded-md border border-border font-bold text-text hover:border-primary/50 flex items-center gap-1">
                <Plus className="w-3.5 h-3.5" /> Custom section
              </button>
            </div>
          </div>
          {(tab === '393(2)' || hiddenInTab > 0) && (
            <div className="flex items-center gap-2 text-text-muted">
              <span>{hiddenInTab} of {rows.length} row(s) here are hidden from users.</span>
              <button type="button" disabled={toggleSchedule.isPending} onClick={() => toggleSchedule.mutate(hiddenInTab === 0)}
                className="px-2 py-1 rounded border border-border font-bold text-text hover:border-primary/50 flex items-center gap-1">
                {hiddenInTab === 0 ? <><EyeOff className="w-3.5 h-3.5" /> Hide all of {tab}</> : <><Eye className="w-3.5 h-3.5" /> Show all of {tab} to users</>}
              </button>
              {tab === '393(2)' && <span>Non-resident payments also need DTAA rates and Forms 15CA/15CB, which TallyFlow does not handle yet.</span>}
            </div>
          )}
        </div>

        <div className="flex-1 min-h-0 overflow-auto px-4 py-3">
          <table className="w-full text-xs border border-border rounded">
            <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider sticky top-0">
              <tr>
                <th className="text-left px-2 py-1.5">Section</th>
                <th className="text-left px-2 py-1.5">Category</th>
                <th className="text-left px-2 py-1.5">Rate</th>
                <th className="text-left px-2 py-1.5">Threshold</th>
                <th className="text-center px-2 py-1.5">CA verified</th>
                <th className="text-center px-2 py-1.5">Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.id} className={`border-t border-border align-top ${!s.active ? 'opacity-50' : ''}`}>
                  <td className="px-2 py-1.5 font-mono whitespace-nowrap">{s.schedule === 'EXEMPT' ? s.serial : `${s.schedule} ${s.serial}`}</td>
                  <td className="px-2 py-1.5">
                    <div className="font-semibold text-text">{s.category}{s.is_custom && <span className="ml-1.5 text-2xs px-1.5 py-0.5 rounded bg-primary/10 text-primary">Custom</span>}</div>
                    {s.review_note && <div className="mt-0.5 text-2xs text-amber-600">⚠ {s.review_note}</div>}
                  </td>
                  <td className="px-2 py-1.5 whitespace-nowrap">{rateText(s)}</td>
                  <td className="px-2 py-1.5 text-text-muted">{s.schedule === 'EXEMPT' ? <span className="italic">a reason for 'No TDS'</span> : s.threshold_text}</td>
                  <td className="px-2 py-1.5 text-center">{s.ca_verified ? <span className="text-green-600 font-bold">Yes</span> : <span className="text-text-muted">No</span>}</td>
                  <td className="px-2 py-1.5 text-center whitespace-nowrap">
                    {!s.active ? 'Off' : s.hidden ? 'Hidden' : s.show_common ? 'Common' : 'Shown'}
                  </td>
                  <td className="px-2 py-1.5 text-right">
                    <button type="button" onClick={() => open(s)} className="px-2 py-1 rounded border border-border font-bold hover:border-primary/50">Edit</button>
                  </td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr><td colSpan={7} className="px-3 py-6 text-center text-text-muted">{data ? 'No sections match.' : 'Loading...'}</td></tr>
              )}
            </tbody>
          </table>
        </div>

        {editing && (
          <form
            onSubmit={(e) => { e.preventDefault(); save.mutate(); }}
            className="border-t border-border bg-surface-raised px-4 py-3 text-xs space-y-3 max-h-[46vh] overflow-auto"
          >
            <div className="flex items-center justify-between">
              <h4 className="font-bold text-text">
                {editing === 'new' ? 'New custom section' : `${editing.schedule === 'EXEMPT' ? editing.serial : `${editing.schedule} ${editing.serial}`}: ${editing.category}`}
              </h4>
              <button type="button" onClick={() => setEditing(null)} className="text-text-muted hover:text-text font-bold">Cancel</button>
            </div>
            {editing !== 'new' && editing.nature && <p className="text-text-muted">{editing.nature}</p>}
            {editing !== 'new' && editing.notes && <p className="text-text-muted"><b>Notes from the reference:</b> {editing.notes}</p>}

            {custom && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <label className="md:col-span-2"><span className={label}>Name</span>
                  <input required className={input} value={draft.category} onChange={(e) => set({ category: e.target.value })} placeholder="e.g. Freight to transporters" /></label>
                <label><span className={label}>Reference</span>
                  <input className={input} value={draft.serial} onChange={(e) => set({ serial: e.target.value })} /></label>
                <label className="md:col-span-3"><span className={label}>What it covers</span>
                  <input className={input} value={draft.nature} onChange={(e) => set({ nature: e.target.value })} /></label>
              </div>
            )}

            {!isExempt && (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <label><span className={label}>Rate type</span>
                  <select className={input} value={draft.rate_type} onChange={(e) => set({ rate_type: e.target.value as 'FIXED' | 'IN_FORCE' })}>
                    <option value="FIXED">Fixed rate</option>
                    <option value="IN_FORCE">Rates in force (user types it)</option>
                  </select></label>
                <label><span className={label}>{draft.rate_type === 'FIXED' ? 'Rate %' : 'Suggested rate %'}</span>
                  <input type="number" min="0" max="100" step="0.001" className={input} value={draft.rate} onChange={(e) => set({ rate: e.target.value })} required={draft.rate_type === 'FIXED'} /></label>
                <label><span className={label}>Rate % when no PAN</span>
                  <input type="number" min="0" max="100" step="0.001" className={input} value={draft.no_pan_rate} onChange={(e) => set({ no_pan_rate: e.target.value })} /></label>
                <label><span className={label}>Threshold type</span>
                  <select className={input} value={draft.threshold_type} onChange={(e) => set({ threshold_type: e.target.value as TdsThresholdType })}>
                    {(data?.threshold_types ?? []).map((t) => <option key={t} value={t}>{TDS_THRESHOLD_LABEL[t] ?? t}</option>)}
                  </select></label>
                {needsSingle(draft.threshold_type) && (
                  <label><span className={label}>{draft.threshold_type === 'PER_MONTH' ? 'Monthly limit (₹)' : 'Single-payment limit (₹)'}</span>
                    <input type="number" min="0" step="1" required className={input} value={draft.threshold_single} onChange={(e) => set({ threshold_single: e.target.value })} /></label>
                )}
                {needsAnnual(draft.threshold_type) && (
                  <label><span className={label}>{draft.threshold_type === 'EXCESS_ONLY' ? 'Tax only above (₹)' : 'Annual limit (₹)'}</span>
                    <input type="number" min="0" step="1" required className={input} value={draft.threshold_annual} onChange={(e) => set({ threshold_annual: e.target.value })} /></label>
                )}
              </div>
            )}
            {!isExempt && (
              <p className="text-text-muted">
                Users will see: <i>
                  {draft.threshold_type === 'NIL' ? 'No threshold: tax is deducted on every payment.'
                    : [needsSingle(draft.threshold_type) && draft.threshold_single ? `limit ${formatINR(Number(draft.threshold_single))}` : '',
                       needsAnnual(draft.threshold_type) && draft.threshold_annual ? `year limit ${formatINR(Number(draft.threshold_annual))}` : ''].filter(Boolean).join(', ') || 'enter the limit(s)'}
                  {' '}({TDS_THRESHOLD_LABEL[draft.threshold_type]})
                </i>
              </p>
            )}
            {custom && (
              <label className="block"><span className={label}>Note shown to users</span>
                <input className={input} value={draft.notes} onChange={(e) => set({ notes: e.target.value })} /></label>
            )}
            <div className="flex flex-wrap items-center gap-4">
              <label className="flex items-center gap-1.5 font-semibold text-text"><input type="checkbox" checked={draft.ca_verified} onChange={(e) => set({ ca_verified: e.target.checked })} /> CA verified</label>
              <label className="flex items-center gap-1.5 font-semibold text-text"><input type="checkbox" checked={draft.active} onChange={(e) => set({ active: e.target.checked })} /> In use</label>
              <label className="flex items-center gap-1.5 font-semibold text-text"><input type="checkbox" checked={draft.hidden} onChange={(e) => set({ hidden: e.target.checked })} /> Hidden from users</label>
              <div className="ml-auto flex gap-2">
                <button type="submit" disabled={save.isPending} className="px-4 py-2 font-bold text-white bg-primary hover:bg-primary-hover rounded-md disabled:opacity-50">
                  {save.isPending ? 'Saving...' : editing === 'new' ? 'Add section' : 'Save'}
                </button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
