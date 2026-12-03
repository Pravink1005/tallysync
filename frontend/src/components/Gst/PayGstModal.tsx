import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Landmark, X } from 'lucide-react';
import { api } from '../../services/api';
import { formatINR } from '../../utils/formatters';
import type { MastersData } from '../../types';

type Head = 'IGST' | 'CGST' | 'SGST';
const HEADS: Head[] = ['IGST', 'CGST', 'SGST'];
interface HeadRow { head: Head; output: number; input: number; opening: number; credit: number; paid_by_credit: number; credit_used: number; cash: number; carry: number }
export interface GstPlan {
  company: string; month: string; label: string; due_date: string; heads: HeadRow[];
  setoff: { credit: Head; tax: Head; amount: number }[];
  totals: { output: number; credit: number; credit_used: number; cash: number; carry: number };
  opening: Record<Head, number>; opening_from: string | null;
  journal: { dr: [string, number][]; cr: [string, number][] }; payment: { dr: [string, number][] };
  problems: string[];
  paid: null | { challan_no: string | null; bank_account: string | null; paid_on: string | null; cash: number; journal_id: string | null; payment_id: string | null; later_paid: boolean };
}
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
const monthName = (m: string) => new Date(Number(m.slice(0, 4)), Number(m.slice(5, 7)) - 1, 1).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' });

/** Pay one month's GST: credit used against each tax (in the order the law sets), the cash to pay, and the Tally entries. */
export const PayGstModal: React.FC<{ company: string; month: string; onClose: () => void; onDone: (message: string) => void }> = ({ company, month, onClose, onDone }) => {
  const [typed, setTyped] = useState<Record<Head, string> | null>(null);       // credit brought forward, when the user types it
  const [draft, setDraft] = useState<Record<Head, string>>({ IGST: '', CGST: '', SGST: '' });
  const [editOpening, setEditOpening] = useState(false);
  const opening = typed ? { opening_igst: Number(typed.IGST) || 0, opening_cgst: Number(typed.CGST) || 0, opening_sgst: Number(typed.SGST) || 0 } : {};
  const q = useQuery<GstPlan>({
    queryKey: ['gst-pay', company, month, typed],
    queryFn: async () => (await api.get('/reports/gst-pay', { params: { company, month, ...opening } })).data, retry: false,
  });
  const masters = useQuery<MastersData>({ queryKey: ['masters', company], queryFn: async () => (await api.get(`/masters?company=${encodeURIComponent(company)}`)).data, staleTime: 15000 });
  const banks = masters.data?.bank_ledgers ?? masters.data?.banks ?? [];   // only banks that exist in Tally
  const [bank, setBank] = useState('');
  const [paidOn, setPaidOn] = useState(today());
  const [challan, setChallan] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [sureUndo, setSureUndo] = useState(false);
  const chosenBank = bank || (banks.length === 1 ? banks[0] : '');   // with two or more banks the user picks one
  const d = q.data;
  const cash = d?.totals.cash ?? 0;

  const pay = async () => {
    setProblem('');
    if (cash > 0 && challan.trim().length < 5) { setProblem('Type the challan number (CPIN, or the CIN after paying) from the GST challan.'); return; }
    if (cash > 0 && !chosenBank) { setProblem('Choose the bank the GST challan was paid from.'); return; }
    setBusy(true);
    try {
      const r = await api.post('/reports/gst-pay', {
        company, month, paid_on: paidOn, bank_account: cash > 0 ? chosenBank : '', challan_no: cash > 0 ? challan.trim() : '',
        ...(typed ? { opening: { IGST: Number(typed.IGST) || 0, CGST: Number(typed.CGST) || 0, SGST: Number(typed.SGST) || 0 } } : {}),
      });
      onDone(r.data?.message || 'GST paid.');
    } catch (e: any) {
      setProblem(e?.response?.data?.detail || 'The GST payment could not be posted to Tally.');
    } finally { setBusy(false); }
  };
  const undo = async () => {
    if (!sureUndo) { setSureUndo(true); return; }
    setBusy(true); setProblem('');
    try { const r = await api.delete('/reports/gst-pay', { params: { company, month } }); onDone(r.data?.message || 'Removed.'); }
    catch (e: any) { setProblem(e?.response?.data?.detail || 'Could not remove the payment from Tally.'); setSureUndo(false); }
    finally { setBusy(false); }
  };

  const input = 'w-full bg-background border border-border rounded-lg px-3 py-2 text-sm text-text focus:outline-none focus:border-primary';
  const th = 'px-3 py-2 font-semibold text-right', td = 'px-3 py-2 text-right font-mono';
  const label = monthName(month);
  const payText = cash > 0 ? `Pay ${formatINR(cash)} and post to Tally` : (d?.totals.credit_used ?? 0) > 0 ? 'Post the set-off to Tally' : 'Save: nothing to pay';
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label={`Pay GST of ${label}`}>
      <div className="w-full max-w-3xl max-h-[92vh] flex flex-col bg-surface border border-border rounded-xl shadow-xl">
        <div className="flex items-center justify-between px-5 py-4 border-b border-border">
          <h3 className="font-bold text-text flex items-center gap-2"><Landmark className="w-5 h-5 text-primary" /> Pay GST of {label}</h3>
          <button type="button" onClick={onClose} aria-label="Close" className="text-text-muted hover:text-text"><X className="w-5 h-5" /></button>
        </div>
        <div className="p-5 space-y-4 text-sm overflow-y-auto">
          {q.isError && <p className="text-error" role="alert">{(q.error as any)?.response?.data?.detail || 'Could not read the GST of this month from Tally.'}</p>}
          {!d && !q.isError && <p className="text-text-muted">Reading the GST of {label} from Tally...</p>}
          {d && (
            <>
              <p className="text-text-muted">Due by <b className="text-text">{dmy(d.due_date)}</b> (GSTR-3B for monthly filers; confirm with your CA). Input credit is used in the order the law sets: IGST credit first; CGST credit never pays SGST, and SGST credit never pays CGST.</p>
              <div className="rounded-lg border border-border overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-surface-raised text-text-muted"><tr>
                    <th className="px-3 py-2 text-left font-semibold">Tax</th><th className={th}>On sales</th><th className={th}>Credit this month</th>
                    <th className={th}>Brought forward</th><th className={th}>Paid from credit</th><th className={th}>Pay in cash</th><th className={th}>Carried forward</th></tr></thead>
                  <tbody>
                    {d.heads.map((h) => (
                      <tr key={h.head} className="border-t border-border" data-testid={`gst-head-${h.head}`}>
                        <td className="px-3 py-2 font-bold text-text">{h.head}</td><td className={td}>{formatINR(h.output)}</td><td className={`${td} text-success`}>{formatINR(h.input)}</td>
                        <td className={td}>{formatINR(h.opening)}</td><td className={td}>{formatINR(h.paid_by_credit)}</td>
                        <td className={`${td} font-bold ${h.cash > 0 ? 'text-error' : ''}`}>{formatINR(h.cash)}</td><td className={td}>{formatINR(h.carry)}</td>
                      </tr>))}
                    <tr className="border-t border-border bg-surface-raised font-bold">
                      <td className="px-3 py-2">Total</td><td className={td}>{formatINR(d.totals.output)}</td><td className={td} colSpan={2}>{formatINR(d.totals.credit)} credit</td>
                      <td className={td}>{formatINR(d.totals.credit_used)}</td><td className={`${td} text-error`}>{formatINR(d.totals.cash)}</td><td className={td}>{formatINR(d.totals.carry)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              {d.setoff.length > 0 && (
                <div aria-label="How credit is used"><div className="text-xs font-bold text-text-muted mb-1">How the credit is used</div>
                  <ul className="text-text space-y-0.5">{d.setoff.map((s, i) => <li key={i}>• {s.credit} credit {formatINR(s.amount)} pays {s.tax}</li>)}</ul></div>
              )}
              <div className="rounded-lg border border-border p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs text-text-muted">Credit brought forward: <b className="text-text">{HEADS.map((h) => `${h} ${formatINR(d.opening[h])}`).join(' · ')}</b>{' '}
                    {d.opening_from === 'typed' ? '(typed)' : d.opening_from ? `(left after the ${monthName(d.opening_from)} payment)` : '(no earlier GST payment in TallyFlow)'}</span>
                  {!d.paid && <button type="button" onClick={() => { setDraft({ IGST: String(d.opening.IGST || ''), CGST: String(d.opening.CGST || ''), SGST: String(d.opening.SGST || '') }); setEditOpening((v) => !v); }}
                    className="text-xs font-bold text-primary hover:underline">{editOpening ? 'Close' : 'Change'}</button>}
                </div>
                {editOpening && !d.paid && (
                  <div className="mt-2 flex flex-wrap items-end gap-2">
                    {HEADS.map((h) => (
                      <label key={h} className="text-xs font-bold text-text-muted">{h} credit
                        <input aria-label={`${h} credit brought forward`} inputMode="decimal" value={draft[h]} onChange={(e) => setDraft({ ...draft, [h]: e.target.value.replace(/[^0-9.]/g, '') })}
                          className={`${input} w-32 mt-1 font-mono`} /></label>))}
                    <button type="button" onClick={() => { setTyped(draft); setEditOpening(false); }} className="px-3 py-2 rounded-lg border border-border text-xs font-bold text-text hover:bg-surface-raised">Use these</button>
                    <span className="text-2xs text-text-muted w-full">Take it from the electronic credit ledger on the GST portal if TallyFlow did not pay the month before.</span>
                  </div>)}
              </div>
              {(d.journal.dr.length > 0 || d.payment.dr.length > 0) && (
                <div aria-label="What is posted in Tally"><div className="text-xs font-bold text-text-muted mb-1">What is posted in Tally</div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
                    {d.journal.dr.length > 0 && (
                      <div className="rounded-lg border border-border p-2.5"><div className="font-bold text-text mb-1">Journal (set-off)</div>
                        {d.journal.dr.map(([n, a]) => <div key={`d${n}`} className="flex justify-between"><span>Dr {n}</span><span className="font-mono">{formatINR(a)}</span></div>)}
                        {d.journal.cr.map(([n, a]) => <div key={`c${n}`} className="flex justify-between text-text-muted"><span>Cr {n}</span><span className="font-mono">{formatINR(a)}</span></div>)}</div>)}
                    {d.payment.dr.length > 0 && (
                      <div className="rounded-lg border border-border p-2.5"><div className="font-bold text-text mb-1">Payment (challan)</div>
                        {d.payment.dr.map(([n, a]) => <div key={n} className="flex justify-between"><span>Dr {n}</span><span className="font-mono">{formatINR(a)}</span></div>)}
                        <div className="flex justify-between text-text-muted"><span>Cr {d.paid?.bank_account || chosenBank || 'bank'}</span><span className="font-mono">{formatINR(cash)}</span></div></div>)}
                  </div></div>)}
              {d.problems.map((p) => <p key={p} className="text-error font-semibold" role="alert">{p}</p>)}
              {d.paid ? (
                <p className="text-success font-semibold">Paid{d.paid.paid_on ? ` on ${dmy(d.paid.paid_on)}` : ''}{d.paid.challan_no ? ` · challan ${d.paid.challan_no}` : ''}{d.paid.bank_account ? ` · from ${d.paid.bank_account}` : ''}.
                  {d.paid.later_paid && <span className="block text-xs text-text-muted font-normal">A later month is paid too; undo that one first to change this month.</span>}</p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {cash > 0 && (
                    <label className="block"><span className="block text-xs font-bold text-text-muted mb-1">Paid from (bank)</span>
                      <select aria-label="Bank" value={chosenBank} onChange={(e) => setBank(e.target.value)} className={input}>
                        {banks.length === 0 && <option value="">No bank ledger in Tally</option>}
                        {banks.length > 1 && !chosenBank && <option value="">Choose the bank</option>}
                        {banks.map((b) => <option key={b} value={b}>{b}</option>)}
                      </select></label>)}
                  <label className="block"><span className="block text-xs font-bold text-text-muted mb-1">{cash > 0 ? 'Date on the challan' : 'Date of the set-off'}</span>
                    <input type="date" aria-label="Date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} className={input} /></label>
                  {cash > 0 && (
                    <label className="block sm:col-span-2"><span className="block text-xs font-bold text-text-muted mb-1">Challan number (CPIN, or the CIN after paying)</span>
                      <input aria-label="Challan number" value={challan} onChange={(e) => setChallan(e.target.value)} placeholder="e.g. 26112700012345" className={`${input} font-mono`} /></label>)}
                </div>
              )}
              {problem && <p className="text-error" role="alert">{problem}</p>}
            </>
          )}
        </div>
        <div className="flex justify-end gap-2 px-5 py-4 border-t border-border">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-lg border border-border text-text font-semibold hover:bg-surface-raised">{d?.paid ? 'Close' : 'Cancel'}</button>
          {d?.paid && !d.paid.later_paid && (
            <button type="button" onClick={undo} disabled={busy}
              className="px-4 py-2 rounded-lg border border-error/50 text-error font-bold hover:bg-error/10 disabled:opacity-50">{sureUndo ? 'Yes, delete it from Tally' : 'Undo this payment'}</button>)}
          {d && !d.paid && (
            <button type="button" onClick={pay} disabled={busy || d.problems.length > 0}
              className="px-4 py-2 rounded-lg bg-primary hover:bg-primary-hover text-white font-bold disabled:opacity-50">{busy ? 'Posting to Tally...' : payText}</button>)}
        </div>
      </div>
    </div>
  );
};
