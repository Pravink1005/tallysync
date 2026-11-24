import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { CheckCircle2, HandCoins, X } from 'lucide-react';
import { api } from '../services/api';
import { useToast } from '../context/ToastContext';
import { useCompanies } from '../components/Common/useCompanies';
import { AttachmentPicker } from '../components/Attachments/AttachmentPicker';
import { uploadFiles, useRefreshAttachments } from '../components/Attachments/attachments';
import { formatINR } from '../utils/formatters';
import type { MastersData } from '../types';

const MODES = [
  ['UPI', 'UPI'],
  ['Net Banking (NEFT)', 'NEFT / RTGS'],
  ['Bank Cheque', 'Cheque'],
  ['Cash', 'Cash'],
] as const;
type Mode = (typeof MODES)[number][0];

export interface OpenInvoice {
  company: string; customer: string; ref: string; date: string; amount: number; original_amount: number;
  paid_amount: number; voucher_no: string; due_date: string; overdue_days: number | null; days_to_due: number | null;
}

const today = () => new Date().toISOString().slice(0, 10);
const dmy = (s: string) => (s && s.length >= 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
const num = (v: string) => (v.trim() === '' ? 0 : Math.round(parseFloat(v) * 100) / 100 || 0);
const field = 'w-full bg-background border border-border text-text text-sm rounded-md px-3 py-2 focus:outline-none focus:border-primary';
const label = 'block text-xs font-bold text-text-muted mb-1';

export const ReceivePaymentPage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { success } = useToast();
  const qc = useQueryClient();
  const refreshAttachments = useRefreshAttachments();
  const [sp] = useSearchParams();

  const [customer, setCustomer] = useState(sp.get('customer') || '');
  const [invoiceRef, setInvoiceRef] = useState(sp.get('invoice') || '');
  const [mode, setMode] = useState<Mode>('UPI');
  const [date, setDate] = useState(today());
  const [amount, setAmount] = useState('');
  const [bank, setBank] = useState('');
  const [instRef, setInstRef] = useState('');
  const [instDate, setInstDate] = useState('');
  const [hasTds, setHasTds] = useState(false);
  const [tds, setTds] = useState('');
  const [writeOff, setWriteOff] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [done, setDone] = useState<null | { message: string; vch: string | null; settled: number; left: number | null }>(null);

  const { data: masters } = useQuery<MastersData & { customers?: string[]; bank_ledgers?: string[] }>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get('/masters', { params: { company } })).data,
    enabled: !!company,
  });
  const customers = masters?.customers || [];
  const banks = masters?.bank_ledgers || []; // only banks that exist in Tally
  useEffect(() => {
    if (!bank && banks.length) setBank(banks[0]);
  }, [banks, bank]);
  const knownCustomer = customers.find((c) => c.toLowerCase() === customer.trim().toLowerCase());

  const { data: open } = useQuery<{ items: OpenInvoice[] }>({
    queryKey: ['unpaid-invoices', company, knownCustomer],
    queryFn: async () => (await api.get('/customers/unpaid', { params: { company, customer: knownCustomer } })).data,
    enabled: !!company && !!knownCustomer,
    retry: false,
  });
  const { data: rules } = useQuery<{ writeoff_limit: number; cash_limit: number }>({
    queryKey: ['receipt-rules'],
    queryFn: async () => (await api.get('/customers/receipt-rules')).data,
  });
  const invoices = open?.items || [];
  const invoice = invoices.find((i) => i.ref === invoiceRef);

  // a new invoice: fill in its balance
  useEffect(() => {
    if (invoice) setAmount(String(invoice.amount));
    setWriteOff(false);
  }, [invoice?.ref]); // eslint-disable-line react-hooks/exhaustive-deps

  const received = num(amount);
  const tdsAmt = hasTds ? num(tds) : 0;
  const left = invoice ? Math.round((invoice.amount - received - tdsAmt) * 100) / 100 : 0;
  const canWriteOff = !!invoice && left > 0.004 && left <= (rules?.writeoff_limit ?? 100) + 0.004;
  const wo = writeOff && canWriteOff ? left : 0;
  const over = invoice ? received + tdsAmt + wo - invoice.amount > 0.004 : false;
  const cashTooMuch = mode === 'Cash' && received >= (rules?.cash_limit ?? 200000);
  const needsRef = mode !== 'Cash';

  const problems = useMemo(() => {
    const p: string[] = [];
    if (!knownCustomer) p.push('Choose a customer.');
    if (received <= 0) p.push('Enter the amount received.');
    if (over) p.push(`Received + TDS is more than the invoice balance ${formatINR(invoice!.amount)}.`);
    if (cashTooMuch) p.push('Rs. 2,00,000 or more in cash is not allowed (s.269ST). Ask for UPI, NEFT or cheque.');
    if (needsRef && !instRef.trim()) p.push(mode === 'Bank Cheque' ? 'Enter the cheque number.' : 'Enter the UTR / reference number.');
    if (mode === 'UPI' && instRef.trim() && instRef.trim().length !== 12) p.push('The UPI reference has 12 characters.');
    return p;
  }, [knownCustomer, received, over, cashTooMuch, needsRef, instRef, mode, invoice]);

  const save = useMutation({
    mutationFn: async () => {
      const ids = files.length ? await uploadFiles(company, files) : [];
      return (await api.post('/customers/receipts', {
        company, customer: knownCustomer, invoice_ref: invoiceRef, receipt_mode: mode, receipt_date: date,
        amount: received, bank_account: mode === 'Cash' ? null : bank, instrument_ref: needsRef ? instRef.trim() : null,
        instrument_date: mode === 'Bank Cheque' && instDate ? instDate : null,
        tds_amount: tdsAmt, writeoff_amount: wo, attachment_ids: ids,
      })).data;
    },
    onSuccess: (r) => {
      setDone({ message: r.message, vch: r.voucher_no ? `${r.vch_type} ${r.voucher_no}` : null, settled: r.settled, left: r.invoice_balance_after });
      success('Payment received', r.message);
      qc.invalidateQueries({ queryKey: ['unpaid-invoices'] });
      qc.invalidateQueries({ queryKey: ['customer-statement'] });
      refreshAttachments();
      setInvoiceRef(''); setAmount(''); setInstRef(''); setInstDate(''); setTds(''); setHasTds(false); setWriteOff(false); setFiles([]);
    },
  });

  return (
    <div className="space-y-4 max-w-5xl">
      <div>
        <h2 className="text-lg font-bold text-text flex items-center gap-2"><HandCoins className="w-5 h-5 text-emerald-400" /> Receive Payment</h2>
        <p className="text-xs text-text-muted mt-0.5">Money received from a customer. It is posted to Tally as a Receipt against the invoice.</p>
      </div>

      <form
        className="grid gap-4 lg:grid-cols-[1.4fr_1fr]"
        onSubmit={(e) => { e.preventDefault(); if (!problems.length) save.mutate(); }}
      >
        <div className="bg-surface border border-border rounded-xl p-4 space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className={label} htmlFor="rp-company">Company</label>
              <select id="rp-company" value={company} onChange={(e) => { setCompany(e.target.value); setCustomer(''); setInvoiceRef(''); }} className={field}>
                {companies.length === 0 && <option value="">No company open in Tally</option>}
                {companies.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <div>
              <label className={label} htmlFor="rp-customer">Customer</label>
              <input id="rp-customer" list="rp-customers" value={customer} autoComplete="off" placeholder="Type or choose a customer"
                onChange={(e) => { setCustomer(e.target.value); setInvoiceRef(''); }} className={field} />
              <datalist id="rp-customers">{customers.map((c) => <option key={c} value={c} />)}</datalist>
              {customer && !knownCustomer && <p className="text-2xs text-rose-400 mt-1">Not a customer (Sundry Debtors) in {company}.</p>}
            </div>
          </div>

          <div>
            <label className={label} htmlFor="rp-invoice">Against invoice</label>
            <select id="rp-invoice" value={invoiceRef} onChange={(e) => setInvoiceRef(e.target.value)} className={field} disabled={!knownCustomer}>
              <option value="">No invoice (advance / on account)</option>
              {invoices.map((i) => (
                <option key={i.ref} value={i.ref}>
                  {i.ref} · {dmy(i.date)} · {formatINR(i.amount)} to receive{i.overdue_days ? ` · late ${i.overdue_days} days` : i.due_date ? ` · due ${dmy(i.due_date)}` : ''}
                </option>
              ))}
            </select>
            {knownCustomer && open && invoices.length === 0 && <p className="text-2xs text-text-muted mt-1">This customer has no open invoices.</p>}
          </div>

          <div>
            <span className={label}>Received by</span>
            <div className="grid grid-cols-4 gap-2" role="radiogroup" aria-label="Received by">
              {MODES.map(([m, text]) => (
                <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
                  className={`py-2 rounded-md border text-xs font-bold ${mode === m ? 'bg-primary/10 border-primary text-primary' : 'border-border text-text-muted hover:bg-surface-raised'}`}>
                  {text}
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className={label} htmlFor="rp-amount">Amount received (₹)</label>
              <input id="rp-amount" type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)}
                className={`${field} font-mono font-bold`} placeholder="0.00" />
            </div>
            <div>
              <label className={label} htmlFor="rp-date">Date received</label>
              <input id="rp-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={field} />
            </div>
          </div>

          {mode !== 'Cash' && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className={label} htmlFor="rp-bank">Into bank account</label>
                <select id="rp-bank" value={bank} onChange={(e) => setBank(e.target.value)} className={field}>
                  {banks.length === 0 && <option value="">No bank ledger in Tally</option>}
                  {banks.map((b) => <option key={b} value={b}>{b}</option>)}
                </select>
              </div>
              <div>
                <label className={label} htmlFor="rp-ref">{mode === 'Bank Cheque' ? 'Cheque number' : 'UTR / reference number'}</label>
                <input id="rp-ref" value={instRef} onChange={(e) => setInstRef(e.target.value)} className={`${field} font-mono`}
                  placeholder={mode === 'UPI' ? '12 characters' : ''} />
              </div>
              {mode === 'Bank Cheque' && (
                <div>
                  <label className={label} htmlFor="rp-chq">Cheque date</label>
                  <input id="rp-chq" type="date" value={instDate} onChange={(e) => setInstDate(e.target.value)} className={field} />
                </div>
              )}
            </div>
          )}
          {mode === 'Cash' && (
            <p className="text-2xs text-text-muted">Cash of ₹2,00,000 or more from one customer in a day is not allowed (Income Tax s.269ST).</p>
          )}

          <div className="rounded-lg border border-border p-3 space-y-2">
            <label className="flex items-center gap-2 text-sm font-semibold text-text cursor-pointer">
              <input type="checkbox" checked={hasTds} onChange={(e) => setHasTds(e.target.checked)} className="w-4 h-4" />
              The customer deducted TDS
            </label>
            {hasTds && (
              <div className="flex flex-wrap items-center gap-2">
                <input aria-label="TDS amount" type="number" min="0" step="0.01" value={tds} onChange={(e) => setTds(e.target.value)}
                  className={`${field} max-w-[180px] font-mono`} placeholder="TDS amount" />
                {invoice && [1, 2, 10].map((p) => (
                  <button key={p} type="button" onClick={() => setTds(String(Math.round(invoice.original_amount * p) / 100))}
                    className="px-2 py-1 rounded border border-border text-2xs font-bold hover:bg-surface-raised">{p}% of invoice</button>
                ))}
                <span className="text-2xs text-text-muted w-full">Posted to the TDS Receivable ledger, so the invoice is settled in full.</span>
              </div>
            )}
          </div>

          <AttachmentPicker label="Payment proof" hint="Optional: UTR screenshot, cheque, bank advice (JPG, PNG or PDF, up to 10 MB)."
            files={files} onChange={setFiles} />
        </div>

        {/* Summary */}
        <div className="bg-surface border border-border rounded-xl p-4 space-y-3 h-fit lg:sticky lg:top-4">
          <h3 className="text-sm font-bold text-text">Summary</h3>
          <dl className="text-sm space-y-1.5">
            <div className="flex justify-between"><dt className="text-text-muted">Invoice</dt><dd className="font-bold">{invoice ? invoice.ref : 'Advance (no invoice)'}</dd></div>
            {invoice && <div className="flex justify-between"><dt className="text-text-muted">To receive</dt><dd className="font-mono">{formatINR(invoice.amount)}</dd></div>}
            <div className="flex justify-between"><dt className="text-text-muted">Received</dt><dd className="font-mono text-emerald-400">{formatINR(received)}</dd></div>
            {tdsAmt > 0 && <div className="flex justify-between"><dt className="text-text-muted">TDS deducted</dt><dd className="font-mono">{formatINR(tdsAmt)}</dd></div>}
            {wo > 0 && <div className="flex justify-between"><dt className="text-text-muted">Written off</dt><dd className="font-mono">{formatINR(wo)}</dd></div>}
            {invoice && (
              <div className="flex justify-between border-t border-border pt-1.5 font-bold">
                <dt>Still to receive</dt>
                <dd className={`font-mono ${left - wo > 0.004 ? 'text-rose-400' : 'text-emerald-400'}`}>{formatINR(Math.max(0, left - wo))}</dd>
              </div>
            )}
          </dl>
          {canWriteOff && (
            <label className="flex items-start gap-2 text-xs text-text cursor-pointer rounded-md bg-amber-500/10 border border-amber-500/30 p-2">
              <input type="checkbox" checked={writeOff} onChange={(e) => setWriteOff(e.target.checked)} className="mt-0.5" />
              <span>Write off the small difference of <b>{formatINR(left)}</b> as discount (the invoice is then fully settled).</span>
            </label>
          )}
          {problems.length > 0 && (
            <ul className="text-2xs text-rose-400 space-y-0.5">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
          )}
          <button type="submit" disabled={problems.length > 0 || save.isPending}
            className="w-full py-2.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-bold disabled:opacity-50">
            {save.isPending ? 'Saving to Tally...' : 'Save receipt in Tally'}
          </button>
        </div>
      </form>

      {done && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Receipt saved">
          <div className="bg-surface border border-border rounded-xl shadow-2xl max-w-sm w-full p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-text flex items-center gap-2"><CheckCircle2 className="w-5 h-5 text-emerald-400" /> Receipt saved</h3>
              <button type="button" data-dialog-close onClick={() => setDone(null)} aria-label="Close"><X className="w-4 h-4" /></button>
            </div>
            <p className="text-sm text-text">{done.message}</p>
            <div className="text-sm flex justify-between"><span className="text-text-muted">Tally Vch No.:</span><b className="font-mono text-primary">{done.vch || 'not read yet'}</b></div>
            {done.left !== null && <div className="text-sm flex justify-between"><span className="text-text-muted">Still to receive on the invoice:</span><b className="font-mono">{formatINR(done.left)}</b></div>}
            <button type="button" onClick={() => setDone(null)} className="w-full py-2 rounded-md bg-primary text-white text-sm font-bold">Done</button>
          </div>
        </div>
      )}
    </div>
  );
};
