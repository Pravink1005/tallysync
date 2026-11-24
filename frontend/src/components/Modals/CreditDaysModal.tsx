import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarClock, Plus, Trash2, X } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';
import type { MastersData } from '../../types';

interface Terms { company: string; default: number; suppliers: Record<string, number> }

/** Settings (administrators): credit days for due dates, per company. Tally's own credit period wins when a bill has one. */
export const CreditDaysModal: React.FC<{ company: string; side?: 'supplier' | 'customer'; onClose: () => void }> = ({ company, side = 'supplier', onClose }) => {
  const who = side === 'customer' ? 'customer' : 'supplier';
  const key = side === 'customer' ? ['credit-days', company, 'customer'] : ['credit-days', company];
  const { success } = useToast();
  const qc = useQueryClient();
  const { data } = useQuery<Terms>({
    queryKey: key,
    queryFn: async () => (await api.get('/settings/credit-days', { params: { company, side } })).data,
    enabled: !!company,
    staleTime: 0,
  });
  const { data: masters } = useQuery<MastersData & { customers?: string[] }>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get<MastersData>('/masters', { params: { company } })).data,
    enabled: !!company,
  });
  const [def, setDef] = useState('30');
  const [rows, setRows] = useState<{ name: string; days: string }[]>([]);
  const [pick, setPick] = useState('');
  useEffect(() => {
    if (data) {
      setDef(String(data.default));
      setRows(Object.entries(data.suppliers).map(([name, days]) => ({ name, days: String(days) })));
    }
  }, [data]);
  const free = useMemo(
    () => ((side === 'customer' ? masters?.customers : masters?.vendors) || []).filter((v) => !rows.some((r) => r.name.toLowerCase() === v.toLowerCase())),
    [masters?.vendors, masters?.customers, side, rows],
  );
  const bad = (v: string) => v.trim() === '' || Number.isNaN(parseInt(v, 10)) || parseInt(v, 10) < 0 || parseInt(v, 10) > 365;
  const invalid = bad(def) || rows.some((r) => bad(r.days));

  const save = useMutation({
    mutationFn: async () =>
      (await api.put('/settings/credit-days', {
        company,
        side,
        default: parseInt(def, 10),
        suppliers: Object.fromEntries(rows.map((r) => [r.name, parseInt(r.days, 10)])),
      })).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: key });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
      success('Credit days saved', `Due dates of ${who} ${side === 'customer' ? 'invoices' : 'bills'} in ${company} now use these days.`);
      onClose();
    },
  });

  const input = 'w-20 bg-background border border-border rounded px-2 py-1 text-xs font-mono text-right focus:outline-none focus:border-primary';
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Credit days">
      <div className="bg-surface border border-border rounded-lg shadow-2xl max-w-md w-full overflow-hidden">
        <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-surface-raised">
          <h3 className="font-bold text-sm text-text flex items-center gap-2">
            <CalendarClock className="w-4 h-4 text-primary" /> {side === 'customer' ? 'Customer' : 'Supplier'} credit days - {company}
          </h3>
          <button type="button" data-dialog-close onClick={onClose} aria-label="Close" className="text-text-muted hover:text-text p-1 rounded">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-4 space-y-3 max-h-[75vh] overflow-y-auto text-xs">
          <p className="text-2xs text-text-muted">
            {side === 'customer'
              ? 'Due date = invoice date + credit days. When the invoice has its own Credit Period in Tally, that date is used.'
              : 'Due date = bill date + credit days. When a bill has its own Credit Period in Tally, that date is used. TallyFlow writes these days into Tally with every new bill (Add Bill can change them for one bill).'}
          </p>
          <label className="flex items-center justify-between gap-2 font-bold text-text">
            Default for all {who}s
            <span className="flex items-center gap-1.5">
              <input aria-label="Default credit days" className={input} inputMode="numeric" value={def}
                onChange={(e) => setDef(e.target.value.replace(/[^0-9]/g, '').slice(0, 3))} /> days
            </span>
          </label>
          <div className="border-t border-border pt-2 space-y-1.5">
            <div className="font-bold text-text">{side === 'customer' ? 'Customers' : 'Suppliers'} with their own days</div>
            {rows.length === 0 && <div className="text-2xs text-text-muted">None: every {who} uses the default.</div>}
            {rows.map((r, i) => (
              <div key={r.name} className="flex items-center justify-between gap-2">
                <span className="truncate">{r.name}</span>
                <span className="flex items-center gap-1.5 shrink-0">
                  <input aria-label={`Credit days for ${r.name}`} className={input} inputMode="numeric" value={r.days}
                    onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, days: e.target.value.replace(/[^0-9]/g, '').slice(0, 3) } : x)))} />
                  days
                  <button type="button" aria-label={`Remove ${r.name}`} onClick={() => setRows(rows.filter((_, j) => j !== i))}
                    className="p-1 text-text-muted hover:text-rose-400"><Trash2 className="w-3.5 h-3.5" /></button>
                </span>
              </div>
            ))}
            <div className="flex items-center gap-2 pt-1">
              <select aria-label={side === 'customer' ? 'Customer' : 'Supplier'} value={pick} onChange={(e) => setPick(e.target.value)}
                className="flex-1 bg-background border border-border rounded px-2 py-1 text-xs focus:outline-none focus:border-primary">
                <option value="">Choose a {who}...</option>
                {free.map((v) => <option key={v} value={v}>{v}</option>)}
              </select>
              <button type="button" disabled={!pick}
                onClick={() => { setRows([...rows, { name: pick, days: def || '30' }]); setPick(''); }}
                className="inline-flex items-center gap-1 px-2 py-1 rounded border border-border hover:bg-surface-raised disabled:opacity-50">
                <Plus className="w-3.5 h-3.5" /> Add
              </button>
            </div>
          </div>
          {invalid && <div className="text-2xs text-rose-400">Credit days can be 0 to 365.</div>}
        </div>
        <div className="flex justify-end gap-2 px-4 py-3 border-t border-border">
          <button type="button" onClick={onClose} className="px-3 py-1.5 text-xs rounded border border-border hover:bg-surface-raised">Cancel</button>
          <button type="button" disabled={invalid || save.isPending || !data} onClick={() => save.mutate()}
            className="px-3 py-1.5 text-xs font-bold rounded bg-primary text-white disabled:opacity-50">
            {save.isPending ? 'Saving...' : 'Save'}
          </button>
        </div>
      </div>
    </div>
  );
};
