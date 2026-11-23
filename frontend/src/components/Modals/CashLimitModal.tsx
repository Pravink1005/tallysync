import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { IndianRupee, X } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';

interface CashRule {
  single_limit: number;
  day_notice: boolean;
  day_limit: number;
}

const input =
  'w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary';
const label = 'block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1';

/** Administrators: cash rules (single payment limit + day notice for s.40A(3)). */
export const CashLimitModal: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const { success } = useToast();
  const qc = useQueryClient();
  const { data } = useQuery<CashRule>({
    queryKey: ['cash-limit-rule'],
    queryFn: async () => (await api.get<CashRule>('/settings/cash-limit')).data,
  });
  const [rule, setRule] = useState<CashRule | null>(null);
  useEffect(() => {
    if (data && !rule) setRule(data);
  }, [data, rule]);

  const save = useMutation({
    mutationFn: async () => (await api.put('/settings/cash-limit', rule)).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['cash-limit-rule'] });
      qc.invalidateQueries({ queryKey: ['cash-status'] });
      success('Cash rules saved', 'The change is recorded in the audit log.');
      onClose();
    },
  });

  if (!rule) return null;
  const set = (patch: Partial<CashRule>) => setRule({ ...rule, ...patch });

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Cash rules">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
        className="w-full max-w-lg bg-surface border border-border rounded-lg shadow-xl"
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-border">
          <h3 className="font-bold text-sm text-text flex items-center gap-2">
            <IndianRupee className="w-4 h-4 text-primary" /> Cash rules
          </h3>
          <button type="button" data-dialog-close onClick={onClose} className="p-1 text-text-muted hover:text-text" aria-label="Close">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 space-y-5 text-xs">
          <div>
            <label>
              <span className={label}>Single cash payment limit (₹)</span>
              <input type="number" min="1" step="1" required className={input} value={rule.single_limit}
                onChange={(e) => set({ single_limit: parseFloat(e.target.value || '0') })} />
            </label>
            <p className="text-2xs text-text-muted mt-1">
              One cash payment above this amount is refused for every user, administrators included, with no exceptions.
              Several payments up to this amount are allowed.
            </p>
          </div>

          <div className="space-y-2">
            <label className="flex items-center gap-2 font-semibold text-text">
              <input type="checkbox" checked={rule.day_notice} onChange={(e) => set({ day_notice: e.target.checked })} />
              Notice when a supplier's cash for the day goes above:
            </label>
            <div className={rule.day_notice ? '' : 'opacity-50 pointer-events-none'}>
              <input type="number" min="1" step="1" className={`${input} max-w-[12rem]`} value={rule.day_limit}
                onChange={(e) => set({ day_limit: parseFloat(e.target.value || '0') })} />
              <p className="text-2xs text-text-muted mt-1">
                Income Tax section 40A(3): cash above ₹10,000 to one person in one day may be disallowed as an expense.
                The user sees a notice and must confirm; each confirmation is recorded in the audit log and listed in the
                <strong> Cash report</strong> (Audit Log) for your CA.
              </p>
            </div>
          </div>
        </div>

        <div className="px-4 py-3 border-t border-border flex justify-end gap-2">
          <button type="button" onClick={onClose} className="px-3 py-1.5 text-xs rounded border border-border text-text-muted hover:text-text">
            Cancel
          </button>
          <button type="submit" disabled={save.isPending} className="px-3 py-1.5 text-xs font-bold rounded bg-primary text-white hover:bg-primary-hover disabled:opacity-50">
            {save.isPending ? 'Saving...' : 'Save'}
          </button>
        </div>
      </form>
    </div>
  );
};
