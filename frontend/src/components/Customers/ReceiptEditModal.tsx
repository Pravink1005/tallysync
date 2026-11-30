import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { X } from 'lucide-react';
import { api } from '../../services/api';

export const RECEIPT_MODES = [['UPI', 'UPI'], ['Net Banking (NEFT)', 'NEFT / RTGS'], ['Bank Cheque', 'Cheque'], ['Cash', 'Cash']] as const;

export interface ReceiptValues { amount: string; receipt_date: string; receipt_mode: string; bank_account: string; instrument_ref: string }

interface Props {
  title: string;
  company: string;
  customer: string;
  /** The invoice the money is for (it stays); empty = advance. */
  against: string;
  initial: ReceiptValues;
  busy?: boolean;
  error?: string;
  onSubmit: (v: ReceiptValues) => void;
  onClose: () => void;
}

const input = 'w-full bg-background border border-border text-text text-sm rounded-lg px-3 py-2 focus:outline-none focus:border-primary';
const label = 'block text-xs font-semibold text-text-muted mb-1';

/** Change a receipt: amount, date, how it was received and the bank. Customer and invoice stay. */
export const ReceiptEditModal: React.FC<Props> = ({ title, company, customer, against, initial, busy, error, onSubmit, onClose }) => {
  const [v, setV] = useState<ReceiptValues>(initial);
  const set = (k: keyof ReceiptValues, val: string) => setV((x) => ({ ...x, [k]: val }));
  const masters = useQuery<{ bank_ledgers?: string[] }>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get('/masters', { params: { company } })).data,
    enabled: !!company,
    staleTime: 30000,
  });
  const banks = Array.from(new Set([...(masters.data?.bank_ledgers || []), ...(initial.bank_account ? [initial.bank_account] : [])]));
  const cash = v.receipt_mode === 'Cash';
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <form onSubmit={(e) => { e.preventDefault(); onSubmit(v); }} className="w-full max-w-md bg-surface border border-border rounded-xl shadow-xl">
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-border">
          <h3 className="font-bold text-sm text-text">{title}</h3>
          <button type="button" data-dialog-close onClick={onClose} className="p-1 text-text-muted hover:text-text" aria-label="Close"><X className="w-4 h-4" /></button>
        </div>
        <div className="p-5 space-y-3">
          <div className="text-xs text-text-muted">
            From <b className="text-text">{customer}</b> · {against ? <>against invoice <b className="text-text">{against}</b></> : 'advance (no invoice)'}. The customer and the invoice stay.
          </div>
          <div className="grid grid-cols-2 gap-3">
            <label><span className={label}>Amount received (₹)</span>
              <input aria-label="Amount received" type="number" min="0.01" step="0.01" value={v.amount} onChange={(e) => set('amount', e.target.value)} className={`${input} font-mono font-bold`} /></label>
            <label><span className={label}>Date received</span>
              <input aria-label="Date received" type="date" value={v.receipt_date} onChange={(e) => set('receipt_date', e.target.value)} className={input} /></label>
          </div>
          <div>
            <span className={label}>Received by</span>
            <div className="grid grid-cols-4 gap-1.5" role="radiogroup" aria-label="Received by">
              {RECEIPT_MODES.map(([m, text]) => (
                <button key={m} type="button" role="radio" aria-checked={v.receipt_mode === m} onClick={() => set('receipt_mode', m)}
                  className={`py-2 rounded-lg border text-xs font-semibold ${v.receipt_mode === m ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:text-text hover:bg-surface-raised'}`}>{text}</button>
              ))}
            </div>
          </div>
          {!cash && (
            <div className="grid grid-cols-2 gap-3">
              <label><span className={label}>Into bank account</span>
                <select aria-label="Into bank account" value={v.bank_account} onChange={(e) => set('bank_account', e.target.value)} className={input}>
                  {banks.length === 0 && <option value="">No bank ledger in Tally</option>}
                  {banks.map((b) => <option key={b} value={b}>{b}</option>)}
                </select></label>
              <label><span className={label}>{v.receipt_mode === 'Bank Cheque' ? 'Cheque number' : 'UTR / reference'}</span>
                <input aria-label="Reference" value={v.instrument_ref} onChange={(e) => set('instrument_ref', e.target.value)} className={`${input} font-mono`} /></label>
            </div>
          )}
          {error && <div className="text-xs text-rose-400" role="alert">{error}</div>}
        </div>
        <div className="flex justify-end gap-2 px-5 py-3.5 border-t border-border">
          <button type="button" onClick={onClose} className="px-4 py-2 text-sm font-semibold border border-border rounded-lg text-text hover:bg-surface-raised">Cancel</button>
          <button type="submit" disabled={busy} className="px-4 py-2 text-sm font-bold rounded-lg bg-primary hover:bg-primary-hover text-white disabled:opacity-50">{busy ? 'Saving...' : 'Save changes'}</button>
        </div>
      </form>
    </div>
  );
};
