import React, { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, X } from 'lucide-react';
import { api } from '../../services/api';
import { apiError } from '../../utils/customerChanges';
import { formatINR } from '../../utils/formatters';
import { gstInside, splitGst } from '../../utils/gst';

const RATES = ['5', '12', '18', '28'] as const;
type RateChoice = typeof RATES[number] | 'other';

interface Preview {
  done: null | { voucher_no: string | null; date: string; gst: number; gst_kind: string; lines: [string, number][]; item_ledger: string; at: string; by: string };
  bill?: { supplier: string; ref: string; date: string; voucher_no: string; type: string; total: number; item_ledger: string; item_amount: number; paid: number };
  gst: number; gst_kind?: 'intra' | 'inter'; taxable?: number; rate?: number | null; gst_paid_for_month?: boolean; date?: string;
}

const dmy = (s?: string | null) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s || '');
const money2 = (n: number) => Math.round(n * 100) / 100;
const input = 'w-full bg-background border border-border text-text text-sm rounded-lg px-3 py-2 focus:outline-none focus:border-primary';

/** Move the GST of a bill (booked inside its item ledger) to Input GST with one Journal; the bill and its payment stay. */
export const GstFixModal: React.FC<{ company: string; supplier: string; billRef: string; onClose: () => void; onDone: (msg: string) => void }> = ({
  company, supplier, billRef, onClose, onDone,
}) => {
  const q = useQuery<Preview>({
    queryKey: ['gst-correction', company, supplier, billRef],
    queryFn: async () => (await api.get('/reports/gst-correction', { params: { company, supplier, ref: billRef } })).data,
    retry: false,
  });
  const p = q.data;
  const [gst, setGst] = useState('');          // typed only with "Other amount"
  const [rateChoice, setRateChoice] = useState<RateChoice>('other');
  const [recorded, setRecorded] = useState<string>('');   // the rate the bill was entered with
  const [kind, setKind] = useState<'intra' | 'inter'>('intra');
  const [date, setDate] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [sure, setSure] = useState(false);
  useEffect(() => {
    if (p && !p.done) {
      setGst(String(p.gst)); setKind(p.gst_kind || 'intra'); setDate(p.date || '');
      const rec = RATES.find((r) => p.bill && Math.abs(gstInside(p.bill.item_amount, Number(r)) - p.gst) < 0.02) || '';
      setRecorded(rec); setRateChoice(rec || 'other');
    }
  }, [p]);

  const g = rateChoice === 'other' ? money2(parseFloat(gst) || 0) : gstInside(p?.bill?.item_amount || 0, Number(rateChoice));
  const [cgst, sgst] = splitGst(g);            // the same split the server posts
  const lines: [string, number][] = kind === 'inter' ? [['Input IGST', g]] : [['Input CGST', cgst], ['Input SGST', sgst]];
  const taxable = p?.bill ? money2(p.bill.item_amount - g) : 0;
  const rate = taxable > 0 ? money2((g / taxable) * 100) : 0;

  const post = async () => {
    setBusy(true); setProblem('');
    try {
      const r = (await api.post('/reports/gst-correction', { company, supplier, ref: billRef, gst_kind: kind, gst: g, date })).data;
      onDone(r.message);
    } catch (e) { setProblem(apiError(e, 'Tally did not accept the correction.')); }
    finally { setBusy(false); }
  };
  const undo = async () => {
    setBusy(true); setProblem('');
    try {
      const r = (await api.delete('/reports/gst-correction', { data: { company, supplier, ref: billRef, reason: 'Undone from the GST page' } })).data;
      onDone(r.message);
    } catch (e) { setProblem(apiError(e, 'Could not delete the correction.')); }
    finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label={`GST correction for bill ${billRef}`}>
      <div className="w-full max-w-lg bg-surface border border-border rounded-xl shadow-xl">
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-border">
          <h3 className="font-bold text-sm text-text">GST correction · bill {billRef} of {supplier}</h3>
          <button type="button" onClick={onClose} className="p-1 text-text-muted hover:text-text" aria-label="Close"><X className="w-4 h-4" /></button>
        </div>
        <div className="p-5 space-y-3 text-sm">
          {q.isLoading && <div className="text-text-muted">Reading the bill from Tally...</div>}
          {q.isError && <div className="text-error" role="alert">{apiError(q.error, 'Could not read the bill from Tally.')}</div>}
          {p?.done && (
            <div className="space-y-2" data-testid="gst-fix-done">
              <div className="rounded-lg border border-success/40 bg-success/10 p-3">
                Already corrected on {dmy(p.done.date)}: Journal {p.done.voucher_no || ''} moved {formatINR(p.done.gst)} from {p.done.item_ledger} to{' '}
                {p.done.lines.map(([n, a]) => `${n} ${formatINR(a)}`).join(' + ')}.
              </div>
              {!sure ? <button type="button" onClick={() => setSure(true)} className="px-3 py-1.5 rounded-lg border border-error/40 text-error text-xs font-bold">Undo this correction</button>
                : <button type="button" onClick={undo} disabled={busy} className="px-3 py-1.5 rounded-lg bg-error text-white text-xs font-bold disabled:opacity-50">{busy ? 'Deleting...' : 'Yes, delete the Journal from Tally'}</button>}
            </div>
          )}
          {p?.bill && !p.done && (
            <>
              <div className="rounded-lg border border-border bg-surface-raised p-3 text-xs space-y-0.5" data-testid="gst-fix-bill">
                <div><b>{p.bill.type} {p.bill.voucher_no}</b> · {dmy(p.bill.date)} · {p.bill.supplier} · bill total {formatINR(p.bill.total)}</div>
                <div>Item line: {p.bill.item_ledger} {formatINR(p.bill.item_amount)} (the GST is inside this amount)</div>
                <div>{p.bill.paid > 0.004 ? `Paid ${formatINR(p.bill.paid)}: the bill and its payment are not changed.` : 'Not paid yet: the bill is not changed.'}</div>
              </div>
              <div>
                <span className="block text-xs font-semibold text-text-muted mb-1">GST rate on the supplier's bill</span>
                <div className="grid grid-cols-5 gap-1.5" role="radiogroup" aria-label="GST rate">
                  {[...RATES, 'other' as const].map((r) => (
                    <button key={r} type="button" role="radio" aria-checked={rateChoice === r} onClick={() => setRateChoice(r)}
                      className={`rounded-lg border px-2 py-1.5 text-xs font-bold ${rateChoice === r ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:text-text'}`}>
                      {r === 'other' ? 'Other amount' : `${r}%`}
                      {r === recorded && <span className="block text-[10px] font-semibold opacity-80">as recorded</span>}
                    </button>))}
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                {rateChoice === 'other' ? (
                  <label><span className="block text-xs font-semibold text-text-muted mb-1">GST on the bill (₹)</span>
                    <input aria-label="GST amount" type="number" step="0.01" min="0.01" value={gst} onChange={(e) => setGst(e.target.value)} className={`${input} font-mono`} /></label>
                ) : (
                  <div><span className="block text-xs font-semibold text-text-muted mb-1">GST inside {formatINR(p.bill.item_amount)}</span>
                    <div className={`${input} font-mono font-bold`} data-testid="gst-fix-amount">{formatINR(g)}</div></div>
                )}
                <label><span className="block text-xs font-semibold text-text-muted mb-1">Date of the correction</span>
                  <input aria-label="Correction date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={input} /></label>
              </div>
              <div className="text-xs text-text-muted">That is {rate}% GST on {formatINR(taxable)}. Check the rate on the supplier's bill (for example, machinery rent is usually 18%).
                {recorded && rateChoice !== recorded && rateChoice !== 'other' && <b className="text-warn"> The bill was entered with {recorded}%: its TDS was worked out on the amount without that GST; ask your CA if it needs a change.</b>}</div>
              <div className="flex rounded-lg border border-border overflow-hidden text-xs font-bold" role="radiogroup" aria-label="GST type">
                {([['intra', 'Same state: CGST + SGST'], ['inter', 'Other state: IGST']] as ['intra' | 'inter', string][]).map(([k, t]) => (
                  <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => setKind(k)}
                    className={`flex-1 px-2 py-1.5 ${kind === k ? 'bg-primary text-white' : 'text-text-muted hover:text-text'}`}>{t}</button>))}
              </div>
              {p.gst_paid_for_month && (
                <div className="flex gap-2 rounded-lg border border-warn/40 bg-warn/10 p-2 text-xs"><AlertTriangle className="w-4 h-4 text-warn shrink-0" />
                  The GST of {p.bill.date.slice(0, 7)} is already paid from TallyFlow. Date the correction in a month that is not paid yet, and ask your CA.</div>)}
              <div className="rounded-lg border border-border p-3 text-xs" data-testid="gst-fix-entry">
                <div className="font-bold text-text-muted mb-1">JOURNAL MADE IN TALLY (reference {billRef})</div>
                {lines.map(([n, a]) => <div key={n} className="flex justify-between"><span>Dr {n}</span><span className="font-mono">{formatINR(a)}</span></div>)}
                <div className="flex justify-between"><span>Cr {p.bill.item_ledger}</span><span className="font-mono">{formatINR(g)}</span></div>
              </div>
            </>
          )}
          {problem && <div className="text-xs text-error" role="alert">{problem}</div>}
        </div>
        <div className="flex justify-end gap-2 px-5 py-3.5 border-t border-border">
          <button type="button" onClick={onClose} className="px-4 py-2 text-sm font-semibold border border-border rounded-lg text-text hover:bg-surface-raised">Close</button>
          {p?.bill && !p.done && (
            <button type="button" onClick={post} disabled={busy || g <= 0 || !date}
              className="px-4 py-2 text-sm font-bold rounded-lg bg-primary hover:bg-primary-hover text-white disabled:opacity-50">{busy ? 'Posting...' : `Post correction of ${formatINR(g)}`}</button>)}
        </div>
      </div>
    </div>
  );
};
