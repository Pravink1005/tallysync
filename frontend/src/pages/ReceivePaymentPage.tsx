import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { CheckCircle2, Clock, FileText, HandCoins, Search, WifiOff, X } from 'lucide-react';
import { api } from '../services/api';
import { useToast } from '../context/ToastContext';
import { useCompanies } from '../components/Common/useCompanies';
import { AttachmentPicker } from '../components/Attachments/AttachmentPicker';
import { uploadFiles, useRefreshAttachments } from '../components/Attachments/attachments';
import { formatINR } from '../utils/formatters';
import type { MastersData } from '../types';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { PageHeader } from '../components/Common/PageHeader';
import { GroupTag, groupFor } from '../components/Common/GroupTag';
import { AddBankModal } from '../components/Banking/AddBankModal';
import { DirectEntryForm, NoBillTick } from '../components/Entry/DirectEntryForm';
import { useAuth } from '../context/AuthContext';
import { canAddBank } from '../utils/canAddBank';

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
  payments?: { voucher_no: string; date: string; amount: number; type?: string; is_note?: boolean }[];
  notes_amount?: number; is_opening?: boolean; billwise_off?: boolean; pending?: boolean;
  master_id?: string; can_change?: boolean;
}

const today = () => new Date().toISOString().slice(0, 10);
/** dd-mm-yyyy from YYYY-MM-DD or YYYYMMDD */
export const dmy = (s: string) => {
  const d = String(s || '').replace(/-/g, '');
  return d.length === 8 ? `${d.slice(6, 8)}-${d.slice(4, 6)}-${d.slice(0, 4)}` : s;
};
const num = (v: string) => (v.trim() === '' ? 0 : Math.round(parseFloat(v) * 100) / 100 || 0);
const input = 'w-full bg-background border border-border text-text text-sm rounded-lg px-3 py-2.5 focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20 transition';
const lbl = 'block text-xs font-semibold text-text-muted mb-1.5';

const DueChip: React.FC<{ inv: OpenInvoice }> = ({ inv }) =>
  inv.overdue_days ? (
    <span className="px-2 py-0.5 rounded-full text-2xs font-bold bg-error/15 text-error">Late {inv.overdue_days} days</span>
  ) : inv.due_date ? (
    <span className="px-2 py-0.5 rounded-full text-2xs font-semibold bg-surface-raised text-text-muted">Due {dmy(inv.due_date)}</span>
  ) : null;

export const ReceivePaymentPage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { success } = useToast();
  const qc = useQueryClient();
  const refreshAttachments = useRefreshAttachments();
  const [sp] = useSearchParams();

  const [customer, setCustomer] = useState(sp.get('customer') || '');
  const [query, setQuery] = useState('');
  const [listOpen, setListOpen] = useState(false);
  const [hi, setHi] = useState(0);
  const [invoiceRef, setInvoiceRef] = useState(sp.get('invoice') || '');
  const navigate = useNavigate();
  const backTo = sp.get('back') || '';                       // opened from a bank line: back to that reconciliation after posting
  const [mode, setMode] = useState<Mode>(() => (MODES.find(([m]) => m === sp.get('mode'))?.[0] as Mode) || 'UPI');   // from the bank line: UPI / NEFT / cheque
  const [date, setDate] = useState(() => (/^\d{4}-\d{2}-\d{2}$/.test(sp.get('date') || '') ? sp.get('date')! : today()));   // the day the bank got the money
  const [amount, setAmount] = useState(sp.get('amount') || '');          // amount / utr / bank: from bank reconciliation
  const bankAmount = useRef(sp.get('amount') || '');   // the amount the bank received: picking an invoice does not replace it
  const [bank, setBank] = useState(sp.get('bank') || '');
  const [addingBank, setAddingBank] = useState(false);
  const [direct, setDirect] = useState(false);           // money with no invoice at all (a loan, capital...)
  const { user } = useAuth();                          // only an administrator may create a ledger in Tally
  const [instRef, setInstRef] = useState(sp.get('utr') || '');
  const [instDate, setInstDate] = useState('');
  const [hasTds, setHasTds] = useState(false);
  const [tds, setTds] = useState('');
  const [writeOff, setWriteOff] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [tried, setTried] = useState(false);
  const [done, setDone] = useState<null | { message: string; vch: string | null; left: number | null; queued: boolean }>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  // a link can name the company (?company=...): use it on every tab
  useEffect(() => {
    const c = sp.get('company');
    if (c && c !== company) setCompany(c);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const { data: masters } = useQuery<MastersData & { customers?: string[]; bank_ledgers?: string[]; billwise_off?: string[] }>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get('/masters', { params: { company } })).data,
    enabled: !!company,
  });


  // Every open invoice of the company: totals per customer for the search list, and the chosen customer's invoices
  const { data: allOpen, isFetching: loadingOpen } = useQuery<{ items: OpenInvoice[]; as_of?: string | null }>({
    queryKey: ['unpaid-invoices', company, 'all'],
    queryFn: async () => (await api.get('/customers/unpaid', { params: { company } })).data,
    enabled: !!company,
    retry: false,
  });
  // customers in Tally, plus new ones whose invoice is still waiting in Pending (Tally offline)
  const customers = useMemo(() => {
    const list = [...(masters?.customers || [])];
    for (const i of allOpen?.items || []) if (i.pending && !list.some((c) => c.toLowerCase() === i.customer.toLowerCase())) list.push(i.customer);
    return list;
  }, [masters, allOpen]);
  const banks = masters?.bank_ledgers || [];
  const offlineAsOf = allOpen?.as_of || (masters as any)?.as_of || null;
  useEffect(() => {
    if (!bank && banks.length) setBank(banks[0]);
  }, [banks, bank]);
  const owed = useMemo(() => {
    const m: Record<string, { total: number; count: number; late: number }> = {};
    for (const i of allOpen?.items || []) {
      const o = (m[i.customer] ||= { total: 0, count: 0, late: 0 });
      o.total += i.amount;
      o.count += 1;
      if (i.overdue_days) o.late += i.amount;
    }
    return m;
  }, [allOpen]);
  const { data: rules } = useQuery<{ writeoff_limit: number; cash_limit: number }>({
    queryKey: ['receipt-rules'],
    queryFn: async () => (await api.get('/customers/receipt-rules')).data,
  });

  const known = customers.find((c) => c.toLowerCase() === customer.trim().toLowerCase());
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q ? customers.filter((c) => c.toLowerCase().includes(q)) : customers;
    return [...list].sort((a, b) => (owed[b]?.total || 0) - (owed[a]?.total || 0) || a.localeCompare(b)).slice(0, 50);
  }, [customers, query, owed]);
  const invoices = (allOpen?.items || []).filter((i) => i.customer === known).sort((a, b) => (a.date < b.date ? -1 : 1));
  const invoice = invoices.find((i) => i.ref === invoiceRef);

  // choosing an invoice (or its balance changing after a part payment) fills in what is left
  useEffect(() => {
    if (invoice && !bankAmount.current) setAmount(String(invoice.amount));
    setWriteOff(false);
  }, [invoice?.ref, invoice?.amount]); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = (c: string) => {
    setCustomer(c);
    setQuery('');
    setListOpen(false);
    setInvoiceRef('');
    setAmount(bankAmount.current);
    setDone(null);
  };

  const received = num(amount);
  const tdsAmt = hasTds ? num(tds) : 0;
  const left = invoice ? Math.round((invoice.amount - received - tdsAmt) * 100) / 100 : 0;
  const canWriteOff = !!invoice && left > 0.004 && left <= (rules?.writeoff_limit ?? 100) + 0.004;
  const wo = writeOff && canWriteOff ? left : 0;
  const over = invoice ? received + tdsAmt + wo - invoice.amount > 0.004 : false;
  const needsRef = mode !== 'Cash';

  const problems = useMemo(() => {
    const p: string[] = [];
    if (!known) p.push('Choose the customer who paid.');
    if (received <= 0) p.push('Enter the amount received.');
    if (over) p.push(`More than the ${formatINR(invoice!.amount)} left on ${invoice!.ref}. Record the extra as an advance.`);
    if (mode === 'Cash' && received >= (rules?.cash_limit ?? 200000)) p.push('₹2,00,000 or more in cash is not allowed (s.269ST). Take UPI, NEFT or cheque.');
    if (needsRef && !bank) p.push('Choose the bank account.');
    if (needsRef && !instRef.trim()) p.push(mode === 'Bank Cheque' ? 'Enter the cheque number.' : 'Enter the UTR / reference number.');
    if (mode === 'UPI' && instRef.trim() && instRef.trim().length !== 12) p.push('A UPI reference has 12 characters.');
    return p;
  }, [known, received, over, invoice, mode, rules, needsRef, bank, instRef]);

  const save = useMutation({
    mutationFn: async () => {
      const ids = files.length ? await uploadFiles(company, files) : [];
      return (await api.post('/customers/receipts', {
        company, customer: known, invoice_ref: invoiceRef, receipt_mode: mode, receipt_date: date,
        amount: received, bank_account: mode === 'Cash' ? null : bank, instrument_ref: needsRef ? instRef.trim() : null,
        instrument_date: mode === 'Bank Cheque' && instDate ? instDate : null,
        tds_amount: tdsAmt, writeoff_amount: wo, attachment_ids: ids,
      })).data;
    },
    onSuccess: (r) => {
      setDone({ message: r.message, vch: r.voucher_no ? `${r.vch_type} ${r.voucher_no}` : null, left: r.queued ? null : r.invoice_balance_after, queued: !!r.queued });
      success(r.queued ? 'Saved in Pending' : 'Payment received', r.message);
      qc.invalidateQueries({ queryKey: ['pending'] });
      qc.invalidateQueries({ queryKey: ['unpaid-invoices'] });
      qc.invalidateQueries({ queryKey: ['customer-statement'] });
      qc.invalidateQueries({ queryKey: ['customer-summary'] });
      refreshAttachments();
      // keep the customer (and the invoice if something is left) for the next part payment
      if (!r.invoice_balance_after) setInvoiceRef('');
      bankAmount.current = ''; setAmount(''); setInstRef(''); setInstDate(''); setTds(''); setHasTds(false); setWriteOff(false); setFiles([]); setTried(false);
      if (backTo && !r.queued) navigate(`/bank-reconcile?open=${encodeURIComponent(backTo)}`);
    },
  });
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setTried(true);
    if (problems.length) return;
    if (!invoice && !window.confirm(`There is NO INVOICE for this receipt.\n\nIt will be saved as an advance from ${known}. Continue?`)) return;
    save.mutate();
  };

  return (
    <div className="space-y-3">
      {addingBank && <AddBankModal company={company} onClose={() => setAddingBank(false)}
        onAdded={(name) => { setAddingBank(false); setBank(name); qc.invalidateQueries({ queryKey: ['masters', company] }); qc.invalidateQueries({ queryKey: ['bank-accounts'] }); }} />}
      <PageHeader compact icon={HandCoins} tone="success" title="Receive Payment" subtitle={direct ? 'Money received with no invoice (loan, capital, interest...), saved in Tally as a Receipt.' : 'Money received from a customer, saved in Tally as a Receipt against the invoice.'}
        actions={<select value={company} aria-label="Company" onChange={(e) => { setCompany(e.target.value); pick(''); setBank(''); }}
          className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          <CompanyOptions companies={companies} />
        </select>} />

      {direct && <DirectEntryForm key={company} company={company} direction="in" tick={<NoBillTick doc="invoice" checked onChange={setDirect} />} />}
      <div className={direct ? 'hidden' : 'space-y-3'}>
      {known && !invoice && (
        <div className="rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm" role="alert" data-testid="no-invoice-alert">
          <b className="text-text">No invoice is picked.</b> <span className="text-text-muted">This money will be saved as an advance from {known}, not against any invoice.</span></div>
      )}

      {offlineAsOf && (
        <div className="flex items-start gap-3 rounded-xl border border-warn/40 bg-warn/10 p-4 text-sm" role="status">
          <WifiOff className="w-5 h-5 text-warn shrink-0" />
          <div><b className="text-text">Tally Prime is offline.</b> <span className="text-text-muted">
            Receipts you save now wait in Pending and are posted when Tally is back. Invoices shown are from the last copy read ({offlineAsOf}).</span></div>
        </div>
      )}

      {done && (
        <div className={`flex items-start gap-3 rounded-xl border p-4 ${done.queued ? 'border-warn/40 bg-warn/10' : 'border-success/40 bg-success/10'}`} role="status">
          {done.queued ? <Clock className="w-5 h-5 text-warn shrink-0 mt-0.5" /> : <CheckCircle2 className="w-5 h-5 text-success shrink-0 mt-0.5" />}
          <div className="flex-1 text-sm">
            <div className="font-bold text-text">{done.message}</div>
            {!done.queued && <div className="text-text-muted mt-0.5">
              Tally Vch No.: <b className="font-mono text-text">{done.vch || 'not read yet'}</b>
              {done.left !== null && <> · Left on the invoice: <b className="font-mono text-text">{formatINR(done.left)}</b></>}
            </div>}
          </div>
          <button type="button" onClick={() => setDone(null)} aria-label="Close" className="text-text-muted hover:text-text"><X className="w-4 h-4" /></button>
        </div>
      )}

      <form className="grid grid-cols-1 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-4 w-full items-start" onSubmit={submit} noValidate>
        {/* Left: the receipt, in one box */}
        <div className="bg-surface border border-border rounded-xl shadow-xs p-4 space-y-4 min-w-0">
          <div>
            <span className={lbl}>Received from (customer) <span className="text-error">*</span></span>
            {known && !listOpen ? (
              <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-surface-raised px-4 py-3">
                <div>
                  <div className="text-base font-bold text-text">{known}</div>
                  {masters?.ledger_groups?.[known] && <div className="text-xs text-text-muted mt-0.5" data-testid="party-group">Tally group: <b className="text-text">{masters.ledger_groups[known]}</b></div>}
                  {(masters?.billwise_off || []).includes(known) && (
                    <div className="text-xs text-warn mt-1">Bill-wise is off for this customer in Tally: the money is recorded against the customer, not a single invoice.</div>
                  )}
                  <div className="text-xs text-text-muted mt-0.5">
                    {owed[known] ? <>Owes <b className="text-text">{formatINR(owed[known].total)}</b> on {owed[known].count} invoice{owed[known].count === 1 ? '' : 's'}
                      {owed[known].late > 0.01 && <span className="text-error font-semibold"> · {formatINR(owed[known].late)} late</span>}</>
                      : 'No open invoices'}
                  </div>
                </div>
                <button type="button" onClick={() => { setListOpen(true); setTimeout(() => searchRef.current?.focus(), 0); }}
                  className="text-sm font-semibold text-primary hover:underline">Change</button>
              </div>
            ) : (
              <div className="relative">
                <Search className="w-4 h-4 text-text-muted absolute left-3 top-3.5" />
                <input
                  ref={searchRef}
                  value={query}
                  onChange={(e) => { setQuery(e.target.value); setListOpen(true); setHi(0); }}
                  onFocus={() => setListOpen(true)}
                  onKeyDown={(e) => {
                    if (e.key === 'ArrowDown') { e.preventDefault(); setHi((h) => Math.min(h + 1, matches.length - 1)); }
                    else if (e.key === 'ArrowUp') { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
                    else if (e.key === 'Enter' && listOpen && matches[hi]) { e.preventDefault(); pick(matches[hi]); }
                    else if (e.key === 'Escape') setListOpen(false);
                  }}
                  placeholder={customers.length ? `Search ${customers.length} customer${customers.length === 1 ? '' : 's'}...` : 'No customers in this company'}
                  aria-label="Customer"
                  aria-expanded={listOpen}
                  className={`${input} pl-9`}
                />
                {listOpen && (
                  <ul className="mt-2 max-h-72 overflow-y-auto rounded-lg border border-border divide-y divide-border" role="listbox" aria-label="Customers">
                    {matches.map((c, i) => (
                      <li key={c} role="option" aria-selected={i === hi}>
                        <button type="button" onMouseEnter={() => setHi(i)} onClick={() => pick(c)}
                          className={`w-full flex items-center justify-between gap-3 px-4 py-2.5 text-left ${i === hi ? 'bg-primary/10' : 'hover:bg-surface-raised'}`}>
                          <span className="text-sm font-semibold text-text">{c}</span>
                          <span className="text-xs text-right">
                            {owed[c] ? <><b className="font-mono text-text">{formatINR(owed[c].total)}</b>
                              {owed[c].late > 0.01 && <span className="ml-2 text-error font-semibold">late</span>}</>
                              : <span className="text-text-muted">nothing due</span>}
                          </span>
                        </button>
                      </li>
                    ))}
                    {matches.length === 0 && (
                      <li className="px-4 py-3 text-sm text-text-muted">
                        No customer matches "{query}". Customers are ledgers under <b>Sundry Debtors</b> (or a group inside it) in Tally.
                      </li>
                    )}
                  </ul>
                )}
              </div>
            )}
            <div className="mt-2"><NoBillTick doc="invoice" checked={false} onChange={setDirect} /></div>
          </div>

          <div>
            <span className={lbl}>For which invoice?</span>
            {!known ? (
              <p className="text-sm text-text-muted">Choose the customer first.</p>
            ) : loadingOpen && !allOpen ? (
              <p className="text-sm text-text-muted">Reading invoices from Tally...</p>
            ) : (
              <div className="space-y-2 max-h-[38vh] overflow-y-auto pr-1" role="radiogroup" aria-label="Invoice">
                {invoices.map((i) => (
                  <label key={i.ref} className={`flex items-center gap-3 rounded-lg border px-4 py-3 cursor-pointer transition ${
                    invoiceRef === i.ref ? 'border-primary bg-primary/5 ring-2 ring-primary/20' : 'border-border hover:bg-surface-raised'}`}>
                    <input type="radio" name="invoice" checked={invoiceRef === i.ref} onChange={() => setInvoiceRef(i.ref)} className="w-4 h-4" />
                    <div className="flex-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-bold text-text">{i.ref}</span>
                        <span className="text-xs text-text-muted">{dmy(i.date)} · {formatINR(i.original_amount)}</span>
                        <DueChip inv={i} />
                        {i.is_opening && <span className="px-2 py-0.5 rounded-full text-2xs font-semibold bg-warn/15 text-warn">Opening balance</span>}
                        {i.pending && <span className="px-2 py-0.5 rounded-full text-2xs font-semibold bg-warn/15 text-warn">Waiting in Pending</span>}
                      </div>
                      {i.paid_amount > 0.01 && (
                        <div className="text-xs text-success mt-0.5">
                          Received {formatINR(i.paid_amount)} in {i.payments?.filter((p) => !p.is_note).length || 1} payment{(i.payments?.filter((p) => !p.is_note).length || 1) === 1 ? '' : 's'}
                        </div>
                      )}
                      {(i.notes_amount || 0) > 0.01 && <div className="text-xs text-warn mt-0.5">Credit note {formatINR(i.notes_amount || 0)} (return)</div>}
                    </div>
                    <div className="text-right">
                      <div className="font-mono font-bold text-text">{formatINR(i.amount)}</div>
                      <div className="text-2xs text-text-muted">left</div>
                    </div>
                  </label>
                ))}
                <label className={`flex items-center gap-3 rounded-lg border px-4 py-3 cursor-pointer transition ${
                  invoiceRef === '' ? 'border-primary bg-primary/5 ring-2 ring-primary/20' : 'border-border hover:bg-surface-raised'}`}>
                  <input type="radio" name="invoice" checked={invoiceRef === ''} onChange={() => setInvoiceRef('')} className="w-4 h-4" />
                  <div>
                    <div className="font-semibold text-text">Advance (no invoice)</div>
                    <div className="text-xs text-text-muted">Money received before the invoice, kept on the customer's account.</div>
                  </div>
                </label>
              </div>
            )}
          </div>

          <div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className={lbl} htmlFor="rp-amount">Amount received (₹)</label>
                <input id="rp-amount" type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)}
                  className={`${input} font-mono text-lg font-bold`} placeholder="0.00" />
                {invoice && received > 0 && received + tdsAmt < invoice.amount - 0.004 && !canWriteOff && (
                  <p className="text-xs text-text-muted mt-1">Part payment: {formatINR(invoice.amount - received - tdsAmt)} stays due on {invoice.ref}.</p>
                )}
              </div>
              <div>
                <label className={lbl} htmlFor="rp-date">Date received</label>
                <input id="rp-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={input} />
              </div>
            </div>

            <div className="mt-4">
              <span className={lbl}>Received by</span>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" role="radiogroup" aria-label="Received by">
                {MODES.map(([m, text]) => (
                  <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
                    className={`py-2.5 rounded-lg border text-sm font-semibold transition ${mode === m ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:bg-surface-raised hover:text-text'}`}>
                    {text}
                  </button>
                ))}
              </div>
            </div>

            {mode !== 'Cash' ? (
              <div className="grid gap-4 sm:grid-cols-2 mt-4">
                <div>
                  <label className={lbl} htmlFor="rp-bank">Into bank account</label>
                  <select id="rp-bank" value={bank} onChange={(e) => setBank(e.target.value)} className={input}>
                    {banks.length === 0 && <option value="">No bank ledger in Tally</option>}
                    {banks.map((b) => <option key={b} value={b}>{b}</option>)}
                    {bank && !banks.includes(bank) && <option value={bank}>{bank}</option>}
                  </select>
                  {canAddBank(user) && company && <button type="button" onClick={() => setAddingBank(true)} className="mt-1 text-xs font-bold text-primary hover:underline">+ Add a new bank</button>}
                </div>
                <div>
                  <label className={lbl} htmlFor="rp-ref">{mode === 'Bank Cheque' ? 'Cheque number' : 'UTR / reference number'}</label>
                  <input id="rp-ref" value={instRef} onChange={(e) => setInstRef(e.target.value)} className={`${input} font-mono`}
                    placeholder={mode === 'UPI' ? '12 characters' : ''} />
                </div>
                {mode === 'Bank Cheque' && (
                  <div>
                    <label className={lbl} htmlFor="rp-chq">Cheque date</label>
                    <input id="rp-chq" type="date" value={instDate} onChange={(e) => setInstDate(e.target.value)} className={input} />
                  </div>
                )}
              </div>
            ) : (
              <p className="text-xs text-text-muted mt-3">Cash of ₹2,00,000 or more from one customer in a day is not allowed (Income Tax s.269ST).</p>
            )}

            <div className="mt-4 rounded-lg bg-surface-raised p-3">
              <label className="flex items-center gap-2.5 text-sm font-semibold text-text cursor-pointer">
                <input type="checkbox" checked={hasTds} onChange={(e) => setHasTds(e.target.checked)} className="w-4 h-4" />
                The customer deducted TDS
              </label>
              {hasTds && (
                <div className="flex flex-wrap items-center gap-2 mt-3">
                  <input aria-label="TDS amount" type="number" min="0" step="0.01" value={tds} onChange={(e) => setTds(e.target.value)}
                    className={`${input} max-w-[170px] font-mono`} placeholder="TDS amount" />
                  {invoice && [1, 2, 10].map((p) => (
                    <button key={p} type="button" onClick={() => setTds(String(Math.round(invoice.original_amount * p) / 100))}
                      className="px-2.5 py-1.5 rounded-md border border-border text-xs font-semibold hover:bg-surface">{p}%</button>
                  ))}
                  <span className="text-xs text-text-muted w-full">Goes to your TDS Receivable ledger; the invoice counts as paid.</span>
                </div>
              )}
            </div>

            <div className="mt-4">
              <AttachmentPicker label="Payment proof" hint="Optional: UTR screenshot, cheque or bank advice (JPG, PNG or PDF, up to 10 MB)."
                files={files} onChange={setFiles} />
            </div>
          </div>

          <div className="border-t border-border pt-3 flex flex-col gap-3">
            {canWriteOff && (
              <label className="mt-3 flex items-start gap-2 text-xs text-text cursor-pointer rounded-lg bg-warn/10 border border-warn/30 p-2.5">
                <input type="checkbox" checked={writeOff} onChange={(e) => setWriteOff(e.target.checked)} className="mt-0.5" />
                <span>Write off the last <b>{formatINR(left)}</b> as discount and close the invoice.</span>
              </label>
            )}

            {tried && problems.length > 0 && (
              <ul className="mt-3 text-xs text-error space-y-1" role="alert">{problems.map((p) => <li key={p}>• {p}</li>)}</ul>
            )}
            <button type="submit" disabled={save.isPending}
              className="w-full sm:w-auto sm:self-end px-7 py-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-bold disabled:opacity-60 transition">
              {save.isPending ? 'Saving in Tally...' : `Save receipt${received > 0 ? ` of ${formatINR(received)}` : ''}`}
            </button>
          </div>
        </div>

        {/* Right: what goes into Tally */}
        <aside className="space-y-3 min-w-0">
          <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs space-y-2.5 text-xs" data-testid="receipt-preview">
            <div className="flex items-center gap-2 pb-2 border-b border-border">
              <FileText className="w-3.5 h-3.5 text-success" />
              <h3 className="font-bold text-2xs uppercase tracking-wider text-text">Receipt Voucher Preview</h3>
            </div>
            <div className="bg-surface-raised rounded-lg p-2.5 border border-border space-y-2">
              <div className="flex justify-between gap-2"><span className="text-text-muted">Company:</span><b className="text-text">{company}</b></div>
              <div className="flex justify-between gap-2"><span className="text-text-muted">Voucher Date:</span><span className="font-semibold text-text">{date || 'N/A'}</span></div>
              <div className="flex justify-between gap-2"><span className="text-text-muted">Against invoice:</span><span className="font-mono font-bold text-primary">{invoice ? invoice.ref : 'Advance'}</span></div>
              <div className="border-t border-border pt-2 space-y-1.5">
                {([
                  ['Dr', mode === 'Cash' ? 'Cash' : bank || 'Bank', received, mode === 'Cash' ? 'Cash-in-Hand' : groupFor(masters?.ledger_groups, bank, 'Bank Accounts')],
                  ...(tdsAmt > 0 ? [['Dr', 'TDS Receivable', tdsAmt, groupFor(masters?.ledger_groups, 'TDS Receivable')]] : []),
                  ...(wo > 0 ? [['Dr', 'Discount (written off)', wo, '']] : []),
                  ['Cr', known || 'Customer', received + tdsAmt + wo, groupFor(masters?.ledger_groups, known || '', 'Sundry Debtors')],
                ] as [string, string, number, string][]).map(([side, who, value, under]) => (
                  <div key={side + who} className="flex justify-between items-center gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className={`text-3xs font-bold px-1 rounded ${side === 'Dr' ? 'text-primary bg-primary/10' : 'text-success bg-success/10'}`}>{side}</span>
                      <span className="text-text truncate">{who}</span>
                      <GroupTag group={under} />
                    </div>
                    <span className="font-mono font-bold text-text">{formatINR(value)}</span>
                  </div>))}
              </div>
              <div className="border-t border-border pt-2 flex justify-between items-baseline">
                <span className="text-2xs uppercase font-bold text-text-muted">Total received:</span>
                <span className="text-base font-mono font-bold text-success">{formatINR(received)}</span>
              </div>
              {invoice && (
                <>
                  <div className="flex justify-between"><span className="text-text-muted">Due now</span><span className="font-mono">{formatINR(invoice.amount)}</span></div>
                  <div className="flex justify-between font-bold"><span>Left after this</span>
                    <span className={`font-mono ${left - wo > 0.004 ? 'text-warn' : 'text-success'}`}>{formatINR(Math.max(0, left - wo))}</span></div>
                </>
              )}
            </div>
          </div>

          {invoice && (invoice.payments?.length || 0) > 0 && (
            <div className="bg-surface border border-border rounded-xl p-5">
              <h3 className="text-sm font-bold text-text mb-3">Already received for {invoice.ref}</h3>
              <ol className="space-y-2 text-sm">
                {invoice.payments!.map((p, idx) => (
                  <li key={p.voucher_no + p.date} className="flex justify-between gap-2">
                    <span className="text-text-muted">{idx + 1}. {dmy(p.date)} · {p.type || 'Receipt'} {p.voucher_no}</span>
                    <span className={`font-mono ${p.is_note ? 'text-warn' : 'text-success'}`}>{formatINR(p.amount)}</span>
                  </li>
                ))}
                <li className="flex justify-between border-t border-border pt-2 font-bold">
                  <span>Total settled</span><span className="font-mono">{formatINR(invoice.paid_amount + (invoice.notes_amount || 0))}</span>
                </li>
              </ol>
            </div>
          )}
        </aside>
      </form>
      </div>
    </div>
  );
};
