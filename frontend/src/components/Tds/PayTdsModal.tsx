import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Landmark, X } from 'lucide-react';
import { api } from '../../services/api';
import { formatINR } from '../../utils/formatters';
import type { MastersData } from '../../types';

interface Month {
  month: string; due_date: string; total: number; pending: number; paid: boolean; challan_no?: string | null;
  lines: { ledger: string; section: string; amount: number; bills: number; suppliers: string[] }[];
}
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);

/** Pay the TDS of one month (or of one supplier in it): shows it by section, then posts one Payment voucher in Tally (Dr each TDS Payable, Cr the bank). */
export const PayTdsModal: React.FC<{ company: string; month: string; label: string; supplier?: string; onClose: () => void; onDone: (message: string) => void }> = ({
  company, month, label, supplier, onClose, onDone,
}) => {
  const m = useQuery<Month>({ queryKey: ['tds-month', company, month, supplier || ''], queryFn: async () => (await api.get('/reports/to-pay/tds-month', { params: { company, month, supplier: supplier || undefined } })).data });
  const title = `Pay TDS of ${label}${supplier ? ` · ${supplier}` : ''}`;
  const masters = useQuery<MastersData>({ queryKey: ['masters', company], queryFn: async () => (await api.get(`/masters?company=${encodeURIComponent(company)}`)).data, staleTime: 15000 });
  const banks = masters.data?.bank_ledgers ?? masters.data?.banks ?? [];   // only banks that exist in Tally
  const [bank, setBank] = useState('');
  const [paidOn, setPaidOn] = useState(today());
  const [challan, setChallan] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const chosenBank = bank || (banks.length === 1 ? banks[0] : '');   // with two or more banks the user picks one
  const d = m.data;
  const blocked = !d || d.paid || d.pending > 0 || d.lines.length === 0;

  const pay = async () => {
    setProblem('');
    if (challan.trim().length < 5) { setProblem('Type the challan number (CIN, or BSR code and challan serial) from the challan.'); return; }
    if (!chosenBank) { setProblem('Choose the bank the challan was paid from.'); return; }
    setBusy(true);
    try {
      const r = await api.post('/reports/to-pay/tds-pay', { company, month, bank_account: chosenBank, paid_on: paidOn, challan_no: challan.trim(), ...(supplier ? { supplier } : {}) });
      onDone(r.data?.message || 'TDS paid.');
    } catch (e: any) {
      setProblem(e?.response?.data?.detail || 'The payment could not be posted to Tally.');
    } finally { setBusy(false); }
  };

  const input = 'w-full bg-background border border-border rounded-lg px-3 py-2 text-sm text-text focus:outline-none focus:border-primary';
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className="w-full max-w-xl bg-surface border border-border rounded-xl shadow-xl">
        <div className="flex items-center justify-between px-5 py-4 border-b border-border">
          <h3 className="font-bold text-text flex items-center gap-2"><Landmark className="w-5 h-5 text-primary" /> {title}</h3>
          <button type="button" onClick={onClose} aria-label="Close" className="text-text-muted hover:text-text"><X className="w-5 h-5" /></button>
        </div>
        <div className="p-5 space-y-4 text-sm">
          {!d ? <p className="text-text-muted">Reading the TDS of {label}...</p> : (
            <>
              <p className="text-text-muted">Due by <b className="text-text">{dmy(d.due_date)}</b> (the usual date; confirm with your CA). This posts one payment in Tally: each TDS Payable ledger below is debited and the bank is credited.
                {supplier ? <> Only <b className="text-text">{supplier}</b>'s TDS is in it; pay the other suppliers on their own challans.</> : ' Suppliers already paid on their own challan are left out.'}</p>
              <div className="rounded-lg border border-border overflow-hidden">
                <table className="w-full text-sm">
                  <thead className="bg-surface-raised text-text-muted"><tr><th className="px-3 py-2 text-left font-semibold">TDS Payable ledger</th><th className="px-3 py-2 text-right font-semibold">Bills</th><th className="px-3 py-2 text-right font-semibold">Amount</th></tr></thead>
                  <tbody>
                    {d.lines.map((l) => (
                      <tr key={l.ledger} className="border-t border-border">
                        <td className="px-3 py-2"><div className="font-semibold text-text">{l.ledger}</div><div className="text-xs text-text-muted">{l.suppliers.join(', ')}</div></td>
                        <td className="px-3 py-2 text-right">{l.bills}</td>
                        <td className="px-3 py-2 text-right font-mono">{formatINR(l.amount)}</td>
                      </tr>))}
                    <tr className="border-t border-border bg-surface-raised font-bold"><td className="px-3 py-2" colSpan={2}>Total</td><td className="px-3 py-2 text-right font-mono">{formatINR(d.total)}</td></tr>
                  </tbody>
                </table>
              </div>
              {d.pending > 0 && <p className="text-error font-semibold" role="alert">{d.pending} bill(s) of this month are still waiting in Pending. Post them to Tally first, then pay.</p>}
              {d.paid && <p className="text-success font-semibold">{supplier ? `${supplier}'s TDS of this month` : 'This month'} is already marked paid{d.challan_no ? ` (challan ${d.challan_no})` : ''}.</p>}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="block"><span className="block text-xs font-bold text-text-muted mb-1">Paid from (bank)</span>
                  <select aria-label="Bank" value={chosenBank} onChange={(e) => setBank(e.target.value)} className={input}>
                    {banks.length === 0 && <option value="">No bank ledger in Tally</option>}
                  {banks.length > 1 && !chosenBank && <option value="">Choose the bank</option>}
                    {banks.map((b) => <option key={b} value={b}>{b}</option>)}
                  </select></label>
                <label className="block"><span className="block text-xs font-bold text-text-muted mb-1">Date on the challan</span>
                  <input type="date" aria-label="Date on the challan" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} className={input} /></label>
                <label className="block sm:col-span-2"><span className="block text-xs font-bold text-text-muted mb-1">Challan number (CIN, or BSR code and challan serial)</span>
                  <input aria-label="Challan number" value={challan} onChange={(e) => setChallan(e.target.value)} placeholder="e.g. 0510308 05122026 12345" className={`${input} font-mono`} /></label>
              </div>
              {problem && <p className="text-error" role="alert">{problem}</p>}
            </>
          )}
        </div>
        <div className="flex justify-end gap-2 px-5 py-4 border-t border-border">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-lg border border-border text-text font-semibold hover:bg-surface-raised">Cancel</button>
          <button type="button" onClick={pay} disabled={busy || blocked}
            className="px-4 py-2 rounded-lg bg-primary hover:bg-primary-hover text-white font-bold disabled:opacity-50">{busy ? 'Posting to Tally...' : `Pay ${d ? formatINR(d.total) : ''} and post to Tally`}</button>
        </div>
      </div>
    </div>
  );
};
