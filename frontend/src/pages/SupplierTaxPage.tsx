import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, BadgeCheck, Search, X, CheckCircle2, AlertTriangle, Link2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import api from '../services/api';
import type { SupplierTaxResponse, SupplierTaxRow, TdsSectionsResponse } from '../types';
import { checkPan, normalizePan } from '../utils/pan';

const input =
  'w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary';
const label = 'block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1';

type Filter = 'all' | 'missing' | 'ok';

interface Draft {
  pan: string;
  deductee_type: string;
  default_section_id: string;
  cert_no: string;
  cert_rate: string;
  cert_from: string;
  cert_to: string;
  declaration_type: string;
  declaration_valid_to: string;
  save_in_tally: boolean;
}

const toDraft = (r: SupplierTaxRow): Draft => ({
  pan: r.pan || '',
  deductee_type: r.deductee_type || '',
  default_section_id: r.default_section_id ? String(r.default_section_id) : '',
  cert_no: r.cert_no || '',
  cert_rate: r.cert_rate != null ? String(r.cert_rate) : '',
  cert_from: r.cert_from || '',
  cert_to: r.cert_to || '',
  declaration_type: r.declaration_type || '',
  declaration_valid_to: r.declaration_valid_to || '',
  save_in_tally: false,
});

const Badge: React.FC<{ status: SupplierTaxRow['pan_status'] }> = ({ status }) =>
  status === 'valid' ? (
    <span className="inline-flex items-center gap-1 text-green-600 font-bold"><CheckCircle2 className="w-3.5 h-3.5" />PAN OK</span>
  ) : status === 'invalid' ? (
    <span className="inline-flex items-center gap-1 text-rose-600 font-bold"><AlertTriangle className="w-3.5 h-3.5" />Invalid</span>
  ) : (
    <span className="inline-flex items-center gap-1 text-amber-600 font-bold"><AlertTriangle className="w-3.5 h-3.5" />No PAN</span>
  );

/** Supplier PAN and TDS details: PAN (checked), deductee type, default section, certificate, declaration. */
export const SupplierTaxPage: React.FC = () => {
  const { hasPermission, selectedCompany } = useAuth();
  const { success } = useToast();
  const qc = useQueryClient();
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const [editing, setEditing] = useState<SupplierTaxRow | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const allowed = hasPermission('all_suppliers');

  const { data, isLoading } = useQuery<SupplierTaxResponse>({
    queryKey: ['tds-suppliers', selectedCompany],
    queryFn: async () => (await api.get<SupplierTaxResponse>('/tds/suppliers', { params: { company: selectedCompany } })).data,
    enabled: allowed && !!selectedCompany,
    staleTime: 0,
  });
  const sections = useQuery<TdsSectionsResponse>({
    queryKey: ['tds-sections'],
    queryFn: async () => (await api.get<TdsSectionsResponse>('/tds/sections')).data,
    enabled: allowed,
    staleTime: 60000,
  });
  const deductionSections = useMemo(() => (sections.data?.sections ?? []).filter((s) => s.schedule !== 'EXEMPT'), [sections.data]);

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (data?.suppliers ?? []).filter((r) => {
      if (filter === 'missing' && r.pan_status === 'valid') return false;
      if (filter === 'ok' && r.pan_status !== 'valid') return false;
      return !needle || `${r.supplier} ${r.pan}`.toLowerCase().includes(needle);
    });
  }, [data, q, filter]);

  const live = useMemo(() => (draft ? checkPan(draft.pan) : null), [draft]);

  const open = (r: SupplierTaxRow) => {
    setEditing(r);
    setDraft(toDraft(r));
  };

  const save = useMutation({
    mutationFn: async () => {
      if (!editing || !draft) return null;
      const body = {
        company: selectedCompany,
        supplier: editing.supplier,
        pan: draft.pan,
        deductee_type: draft.deductee_type || null,
        default_section_id: draft.default_section_id ? Number(draft.default_section_id) : null,
        cert_no: draft.cert_no || null,
        cert_rate: draft.cert_rate === '' ? null : Number(draft.cert_rate),
        cert_from: draft.cert_from || null,
        cert_to: draft.cert_to || null,
        declaration_type: draft.declaration_type || null,
        declaration_valid_to: draft.declaration_valid_to || null,
        save_in_tally: draft.save_in_tally,
      };
      return (await api.put<SupplierTaxRow>('/tds/suppliers', body)).data;
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['tds-suppliers', selectedCompany] });
      success('Saved', r?.tally_note ? `${editing?.supplier}: details saved. ${r.tally_note}` : `${editing?.supplier}: PAN and TDS details saved.`);
      setEditing(null);
      setDraft(null);
    },
  });

  if (!allowed) {
    return (
      <div className="p-8 text-center bg-surface border border-border rounded-xl shadow-xs">
        <AlertCircle className="w-10 h-10 text-error mx-auto mb-3" />
        <h2 className="text-base font-semibold text-text">Access Restricted</h2>
        <p className="text-text-muted mt-1 text-sm">
          Your account needs the <code className="font-mono text-primary font-medium">all_suppliers</code> permission to see supplier PANs.
        </p>
      </div>
    );
  }

  const set = (patch: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const typeMismatch = !!(live && live.status === 'valid' && draft && draft.deductee_type && draft.deductee_type !== live.deducteeType);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-base font-bold text-text flex items-center gap-2">
          <BadgeCheck className="w-5 h-5 text-primary" /> Supplier PAN and TDS details
          <span className="text-xs font-normal text-text-muted">{selectedCompany}</span>
        </h2>
      </div>

      {data && !data.enabled && (
        <div className="flex items-start gap-2 p-3 rounded-md border border-border bg-surface-raised text-xs text-text">
          <AlertCircle className="w-4 h-4 text-primary shrink-0 mt-0.5" />
          <span>
            TDS is <b>switched off</b> for this company, so bills are posted exactly as before. You can already record supplier PANs here;
            an administrator turns TDS on in <i>Settings → Rules</i>.
          </span>
        </div>
      )}
      {data && !data.tally_known && (
        <div className="flex items-start gap-2 p-3 rounded-md border border-amber-500/40 bg-amber-500/10 text-xs text-text">
          <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" />
          <span>Tally is offline and its supplier list was never seen, so only suppliers you saved here are shown.</span>
        </div>
      )}
      {data?.as_of && (
        <div className="text-2xs text-text-muted">Tally is offline; the supplier list is the copy from {data.as_of}.</div>
      )}

      <div className="flex flex-wrap items-center gap-2 text-xs">
        <div className="relative">
          <Search className="w-3.5 h-3.5 absolute left-2 top-2 text-text-muted" />
          <input aria-label="Search suppliers" className={`${input} pl-7 w-64`} placeholder="Search supplier or PAN..." value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {([['all', 'All'], ['missing', `Missing or invalid PAN${data ? ` (${data.missing_pan})` : ''}`], ['ok', 'PAN OK']] as [Filter, string][]).map(([k, text]) => (
          <button key={k} type="button" onClick={() => setFilter(k)}
            className={`px-3 py-1.5 rounded-md border font-bold ${filter === k ? 'bg-primary/10 text-primary border-primary/30' : 'border-border text-text-muted hover:text-text'}`}>
            {text}
          </button>
        ))}
      </div>

      <div className="overflow-auto border border-border rounded-lg bg-surface">
        <table className="w-full text-xs">
          <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider">
            <tr>
              <th className="text-left px-3 py-2">Supplier</th>
              <th className="text-left px-3 py-2">PAN</th>
              <th className="text-left px-3 py-2">Type</th>
              <th className="text-left px-3 py-2">Default TDS section</th>
              <th className="text-left px-3 py-2">Also used by</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const sec = deductionSections.find((s) => s.id === r.default_section_id);
              return (
                <tr key={r.supplier} className="border-t border-border align-top">
                  <td className="px-3 py-2 font-semibold text-text">
                    {r.supplier}
                    {!r.in_tally && <span className="ml-1.5 text-2xs text-text-muted font-normal">(not in Tally)</span>}
                  </td>
                  <td className="px-3 py-2">
                    <div className="font-mono text-text">{r.pan || '-'}</div>
                    <Badge status={r.pan_status} />
                  </td>
                  <td className="px-3 py-2 text-text-muted">{r.deductee_label || '-'}</td>
                  <td className="px-3 py-2 text-text-muted">{sec ? sec.label : r.default_section_id ? '(section no longer in use)' : '-'}</td>
                  <td className="px-3 py-2 text-text-muted">
                    {r.same_pan_as.length ? <span className="inline-flex items-center gap-1"><Link2 className="w-3 h-3" />{r.same_pan_as.join(', ')}</span> : '-'}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <button type="button" onClick={() => open(r)} className="px-2.5 py-1 rounded border border-border font-bold text-text hover:border-primary/50">
                      {r.has_profile ? 'Edit' : 'Add PAN'}
                    </button>
                  </td>
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr><td colSpan={6} className="px-3 py-8 text-center text-text-muted">{isLoading ? 'Loading...' : 'No suppliers match.'}</td></tr>
            )}
          </tbody>
        </table>
      </div>

      {editing && draft && live && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Supplier PAN">
          <form
            onSubmit={(e) => { e.preventDefault(); save.mutate(); }}
            className="w-full max-w-2xl max-h-[92vh] overflow-auto bg-surface border border-border rounded-lg shadow-xl"
          >
            <div className="flex items-center justify-between px-4 py-3 border-b border-border">
              <h3 className="font-bold text-sm text-text">{editing.supplier}</h3>
              <button type="button" data-dialog-close onClick={() => { setEditing(null); setDraft(null); }} className="p-1 text-text-muted hover:text-text" aria-label="Close">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-4 space-y-4 text-xs">
              <div>
                <label>
                  <span className={label}>PAN</span>
                  <input autoFocus maxLength={14} className={`${input} font-mono tracking-wider ${live.status === 'invalid' ? 'border-rose-500' : ''}`}
                    value={draft.pan} placeholder="AAAAA9999A"
                    onChange={(e) => {
                      const pan = normalizePan(e.target.value).slice(0, 10);
                      const c = checkPan(pan);
                      set({ pan, deductee_type: c.status === 'valid' && !draft.deductee_type ? (c.deducteeType as string) : draft.deductee_type });
                    }} />
                </label>
                <p className={`mt-1 ${live.status === 'invalid' ? 'text-rose-600' : live.status === 'valid' ? 'text-green-600' : 'text-amber-600'}`}>{live.message}</p>
                {editing.same_pan_as.length > 0 && <p className="mt-1 text-text-muted">This PAN is also used by: {editing.same_pan_as.join(', ')}. Their payments are added together for the yearly limits.</p>}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <label>
                  <span className={label}>Supplier is</span>
                  <select className={input} value={draft.deductee_type} onChange={(e) => set({ deductee_type: e.target.value })}>
                    <option value="">Not set</option>
                    <option value="INDIVIDUAL_HUF">Individual / HUF</option>
                    <option value="COMPANY_FIRM_OTHER">Company / Firm / LLP / Other</option>
                  </select>
                  {typeMismatch && <span className="block mt-1 text-amber-600">The PAN's 4th letter says {live.holder}; check this choice.</span>}
                </label>
                <label>
                  <span className={label}>Default TDS section for this supplier</span>
                  <select className={input} value={draft.default_section_id} onChange={(e) => set({ default_section_id: e.target.value })}>
                    <option value="">None (choose on each bill)</option>
                    {(['393(1)', '393(3)', '393(2)'] as const).map((sch) => {
                      const list = deductionSections.filter((s) => s.schedule === sch);
                      return list.length ? (
                        <optgroup key={sch} label={sch}>
                          {list.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                        </optgroup>
                      ) : null;
                    })}
                  </select>
                </label>
              </div>

              <fieldset className="border border-border rounded-md p-3 space-y-2">
                <legend className="px-1 text-2xs uppercase tracking-wider text-text-muted font-bold">Lower-deduction certificate (if the supplier has one)</legend>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                  <label><span className={label}>Certificate no.</span><input className={input} value={draft.cert_no} onChange={(e) => set({ cert_no: e.target.value })} /></label>
                  <label><span className={label}>Rate %</span><input type="number" min="0" max="100" step="0.001" className={input} value={draft.cert_rate} onChange={(e) => set({ cert_rate: e.target.value })} /></label>
                  <label><span className={label}>Valid from</span><input type="date" className={input} value={draft.cert_from} onChange={(e) => set({ cert_from: e.target.value })} /></label>
                  <label><span className={label}>Valid to</span><input type="date" className={input} value={draft.cert_to} onChange={(e) => set({ cert_to: e.target.value })} /></label>
                </div>
              </fieldset>

              <fieldset className="border border-border rounded-md p-3 space-y-2">
                <legend className="px-1 text-2xs uppercase tracking-wider text-text-muted font-bold">Nil-TDS declaration (only where the law allows one)</legend>
                <div className="grid grid-cols-2 gap-3">
                  <label><span className={label}>Form</span>
                    <select className={input} value={draft.declaration_type} onChange={(e) => set({ declaration_type: e.target.value })}>
                      <option value="">None</option><option value="15G">Form 15G</option><option value="15H">Form 15H</option>
                    </select></label>
                  <label><span className={label}>Valid to</span><input type="date" className={input} value={draft.declaration_valid_to} onChange={(e) => set({ declaration_valid_to: e.target.value })} /></label>
                </div>
              </fieldset>

              <label className="flex items-start gap-2 text-text-muted">
                <input type="checkbox" className="mt-0.5" checked={draft.save_in_tally} disabled={live.status !== 'valid'} onChange={(e) => set({ save_in_tally: e.target.checked })} />
                <span>Also write the PAN into this supplier's ledger in Tally. <i>Not yet tried on a live Tally; leave off unless you are testing.</i></span>
              </label>
            </div>
            <div className="flex justify-end gap-2 px-4 py-3 border-t border-border">
              <button type="button" onClick={() => { setEditing(null); setDraft(null); }} className="px-4 py-2 font-bold text-text border border-border rounded-md hover:bg-surface-raised">Cancel</button>
              <button type="submit" disabled={save.isPending || live.status === 'invalid'} className="px-4 py-2 font-bold text-white bg-primary hover:bg-primary-hover rounded-md disabled:opacity-50">
                {save.isPending ? 'Saving...' : 'Save'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
