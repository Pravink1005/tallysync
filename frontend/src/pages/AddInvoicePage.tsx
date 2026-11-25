import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, FileText, Plus, Search, X } from 'lucide-react';
import { api } from '../services/api';
import { useToast } from '../context/ToastContext';
import { useAuth } from '../context/AuthContext';
import { useCompanies } from '../components/Common/useCompanies';
import { formatINR } from '../utils/formatters';
import { dmy } from './ReceivePaymentPage';

interface Setup {
  next_invoice_no: string; customers: string[]; customer_groups: string[]; income_ledgers: string[];
  gst_rates: number[]; credit_days: { default: number; suppliers: Record<string, number> };
}

const today = () => new Date().toISOString().slice(0, 10);
const input = 'w-full bg-background border border-border text-text text-sm rounded-lg px-3 py-2.5 focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20 transition';
const lbl = 'block text-xs font-semibold text-text-muted mb-1.5';
const norm = (s: string) => s.trim().replace(/\s+/g, ' ').toLowerCase();
const remembered = (key: string) => { try { return localStorage.getItem(key) || ''; } catch { return ''; } };
const remember = (key: string, v: string) => { try { localStorage.setItem(key, v); } catch { /* not important */ } };

const Step: React.FC<{ n: number; title: string; done?: boolean; children: React.ReactNode }> = ({ n, title, done, children }) => (
  <section className="bg-surface border border-border rounded-xl p-5">
    <h3 className="flex items-center gap-2.5 text-sm font-bold text-text mb-4">
      <span className={`w-6 h-6 rounded-full grid place-items-center text-xs ${done ? 'bg-emerald-500 text-white' : 'bg-primary/15 text-primary'}`}>{done ? '✓' : n}</span>
      {title}
    </h3>
    {children}
  </section>
);

export const AddInvoicePage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { hasPermission } = useAuth();
  const { success } = useToast();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const [date, setDate] = useState(today());
  const [customer, setCustomer] = useState('');
  const [listOpen, setListOpen] = useState(false);
  const [group, setGroup] = useState('');
  const [newGroup, setNewGroup] = useState('');
  const [ownNo, setOwnNo] = useState(false);
  const [invoiceNo, setInvoiceNo] = useState('');
  const [creditDays, setCreditDays] = useState('');
  const [ledger, setLedger] = useState('');
  const [description, setDescription] = useState('');
  const [amount, setAmount] = useState('');
  const [gstOn, setGstOn] = useState(false);
  const [rate, setRate] = useState(18);
  const [kind, setKind] = useState<'intra' | 'inter'>('intra');
  const [tried, setTried] = useState(false);
  const [done, setDone] = useState<null | { no: string; customer: string; total: number; vch: string | null; created: string[] }>(null);

  const setup = useQuery<Setup>({
    queryKey: ['invoice-setup', company, date],
    queryFn: async () => (await api.get('/customers/invoice-setup', { params: { company, invoice_date: date } })).data,
    enabled: !!company,
    retry: false,
  });
  const s = setup.data;
  useEffect(() => {
    if (!s) return;
    if (!ledger) setLedger(remembered(`tf_invoice_ledger|${company}`) || s.income_ledgers[0] || 'Sales');
    if (!group) setGroup(remembered(`tf_invoice_group|${company}`) || 'Sundry Debtors');
  }, [s]); // eslint-disable-line react-hooks/exhaustive-deps

  const existing = s?.customers.find((c) => norm(c) === norm(customer));
  const isNew = !!customer.trim() && !existing;
  const matches = useMemo(() => {
    const q = norm(customer);
    return (s?.customers || []).filter((c) => !q || norm(c).includes(q)).slice(0, 40);
  }, [s, customer]);
  const daysDefault = s ? (existing && s.credit_days.suppliers[existing] !== undefined ? s.credit_days.suppliers[existing] : s.credit_days.default) : 30;
  const days = creditDays.trim() === '' ? daysDefault : parseInt(creditDays, 10) || 0;
  const due = (() => {
    const [y, m, d] = date.split('-').map(Number);
    if (!y) return '';
    const x = new Date(y, m - 1, d + days);
    return `${String(x.getDate()).padStart(2, '0')}-${String(x.getMonth() + 1).padStart(2, '0')}-${x.getFullYear()}`;
  })();
  const finalGroup = group === '__new__' ? newGroup.trim() : group;
  const ledgerIsNew = !!ledger.trim() && !!s && !s.income_ledgers.some((l) => norm(l) === norm(ledger));

  const taxable = Math.round((parseFloat(amount) || 0) * 100) / 100;
  const taxes = gstOn
    ? kind === 'inter' ? [['IGST', Math.round(taxable * rate) / 100]] as [string, number][]
      : [['CGST', Math.round(taxable * rate / 2) / 100], ['SGST', Math.round(taxable * rate / 2) / 100]] as [string, number][]
    : [];
  const total = Math.round((taxable + taxes.reduce((a, [, v]) => a + v, 0)) * 100) / 100;

  const problems = useMemo(() => {
    const p: string[] = [];
    if (!customer.trim()) p.push('Enter the customer.');
    if (isNew && !finalGroup) p.push('Choose a group for the new customer.');
    if (ownNo && !invoiceNo.trim()) p.push('Type the invoice number, or use the automatic one.');
    if (!ledger.trim()) p.push('Choose the sales / income ledger.');
    if (taxable <= 0) p.push('Enter the amount.');
    return p;
  }, [customer, isNew, finalGroup, ownNo, invoiceNo, ledger, taxable]);

  const save = useMutation({
    mutationFn: async () => (await api.post('/customers/invoices', {
      company, customer: existing || customer, customer_group: finalGroup || 'Sundry Debtors',
      invoice_no: ownNo ? invoiceNo.trim() : '', invoice_date: date, sales_ledger: ledger.trim(),
      description: description.trim(), amount: taxable, gst_rate: gstOn ? rate : 0, gst_kind: kind,
      credit_days: creditDays.trim() === '' ? null : days,
    })).data,
    onSuccess: (r) => {
      remember(`tf_invoice_ledger|${company}`, ledger.trim());
      if (isNew && finalGroup) remember(`tf_invoice_group|${company}`, finalGroup);
      setDone({ no: r.invoice_no, customer: r.customer, total: r.total, vch: r.voucher_no ? `${r.vch_type} ${r.voucher_no}` : null, created: r.created || [] });
      success('Invoice saved', r.message);
      qc.invalidateQueries({ queryKey: ['invoice-setup'] });
      qc.invalidateQueries({ queryKey: ['unpaid-invoices'] });
      qc.invalidateQueries({ queryKey: ['masters', company] });
      setCustomer(''); setInvoiceNo(''); setOwnNo(false); setCreditDays(''); setDescription(''); setAmount(''); setTried(false); setNewGroup('');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    },
  });
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setTried(true);
    if (!problems.length) save.mutate();
  };

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-text flex items-center gap-2"><FileText className="w-6 h-6 text-primary" /> Add Invoice</h2>
          <p className="text-sm text-text-muted mt-1">A sales invoice to a customer, saved in Tally. New customers are created for you.</p>
        </div>
        <select value={company} aria-label="Company" onChange={(e) => { setCompany(e.target.value); setLedger(''); setGroup(''); setCustomer(''); }}
          className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          {companies.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>

      {done && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4" role="status">
          <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
          <div className="flex-1 min-w-[240px] text-sm">
            <div className="font-bold text-text">Invoice {done.no} for {formatINR(done.total)} saved to {done.customer}.</div>
            <div className="text-text-muted mt-0.5">
              Tally Vch No.: <b className="font-mono text-text">{done.vch || 'not read yet'}</b>
              {done.created.length > 0 && <> · Created in Tally: {done.created.join(', ')}</>}
            </div>
          </div>
          {hasPermission('receive_payment') && (
            <button type="button" onClick={() => navigate(`/receive-payment?company=${encodeURIComponent(company)}&customer=${encodeURIComponent(done.customer)}&invoice=${encodeURIComponent(done.no)}`)}
              className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-bold">Receive payment now</button>
          )}
          <button type="button" onClick={() => setDone(null)} aria-label="Close" className="text-text-muted hover:text-text"><X className="w-4 h-4" /></button>
        </div>
      )}

      {setup.isError && (
        <div className="text-sm text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
          {(setup.error as any)?.response?.data?.detail || 'Could not read the company from Tally Prime.'}
        </div>
      )}

      <form className="grid gap-5 lg:grid-cols-[1fr_340px]" onSubmit={submit} noValidate>
        <div className="space-y-5">
          {/* 1. Customer */}
          <Step n={1} title="Customer" done={!!customer.trim() && (!isNew || !!finalGroup)}>
            <div className="relative">
              <Search className="w-4 h-4 text-text-muted absolute left-3 top-3.5" />
              <input value={customer} aria-label="Customer" autoComplete="off" placeholder="Search a customer, or type a new name"
                onChange={(e) => { setCustomer(e.target.value); setListOpen(true); }} onFocus={() => setListOpen(true)}
                onBlur={() => setTimeout(() => setListOpen(false), 150)} className={`${input} pl-9`} />
              {listOpen && (matches.length > 0 || isNew) && (
                <ul className="absolute z-10 mt-1 w-full max-h-64 overflow-y-auto rounded-lg border border-border bg-surface shadow-xl divide-y divide-border" role="listbox">
                  {isNew && (
                    <li role="option" aria-selected="false">
                      <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => setListOpen(false)}
                        className="w-full flex items-center gap-2 px-4 py-2.5 text-left text-sm text-primary font-semibold hover:bg-primary/10">
                        <Plus className="w-4 h-4" /> New customer "{customer.trim()}"
                      </button>
                    </li>
                  )}
                  {matches.map((c) => (
                    <li key={c} role="option" aria-selected={c === existing}>
                      <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => { setCustomer(c); setListOpen(false); }}
                        className="w-full px-4 py-2.5 text-left text-sm text-text hover:bg-surface-raised">{c}</button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {existing && <p className="text-xs text-emerald-400 mt-2">Existing customer in Tally.</p>}
            {isNew && (
              <div className="mt-3 rounded-lg border border-primary/30 bg-primary/5 p-3 space-y-2">
                <div className="text-sm text-text"><b>New customer:</b> "{customer.trim()}" will be created in Tally (bill-wise on).</div>
                <label className={lbl} htmlFor="inv-group">Put in group</label>
                <div className="flex flex-wrap gap-2">
                  <select id="inv-group" value={group} onChange={(e) => setGroup(e.target.value)} className={`${input} max-w-xs`}>
                    {(s?.customer_groups || ['Sundry Debtors']).map((g) => <option key={g} value={g}>{g}</option>)}
                    <option value="__new__">+ New group...</option>
                  </select>
                  {group === '__new__' && (
                    <input value={newGroup} onChange={(e) => setNewGroup(e.target.value)} placeholder="e.g. Students 2026" aria-label="New group name"
                      className={`${input} max-w-xs`} />
                  )}
                </div>
                {group === '__new__' && <p className="text-xs text-text-muted">The group is created inside Sundry Debtors.</p>}
              </div>
            )}
          </Step>

          {/* 2. Invoice */}
          <Step n={2} title="Invoice">
            <div className="grid gap-4 sm:grid-cols-3">
              <div className="sm:col-span-1">
                <span className={lbl}>Invoice number</span>
                {ownNo ? (
                  <input aria-label="Invoice number" value={invoiceNo} onChange={(e) => setInvoiceNo(e.target.value)} className={`${input} font-mono`} placeholder="Your number" />
                ) : (
                  <div className={`${input} font-mono bg-surface-raised`} aria-label="Automatic invoice number">{s?.next_invoice_no || '...'}</div>
                )}
                <button type="button" onClick={() => { setOwnNo(!ownNo); setInvoiceNo(''); }} className="text-xs text-primary font-semibold mt-1 hover:underline">
                  {ownNo ? 'Use the automatic number' : 'Type my own number'}
                </button>
              </div>
              <div>
                <label className={lbl} htmlFor="inv-date">Invoice date</label>
                <input id="inv-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={input} />
              </div>
              <div>
                <label className={lbl} htmlFor="inv-days">Credit days</label>
                <input id="inv-days" type="number" min="0" max="365" value={creditDays} placeholder={String(daysDefault)}
                  onChange={(e) => setCreditDays(e.target.value.replace(/[^0-9]/g, '').slice(0, 3))} className={`${input} font-mono`} />
                <p className="text-xs text-text-muted mt-1">Due {due}</p>
              </div>
            </div>
          </Step>

          {/* 3. What was sold */}
          <Step n={3} title="What was sold">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className={lbl} htmlFor="inv-ledger">Sales / income ledger</label>
                <input id="inv-ledger" list="inv-ledgers" value={ledger} onChange={(e) => setLedger(e.target.value)} className={input} autoComplete="off" />
                <datalist id="inv-ledgers">{(s?.income_ledgers || []).map((l) => <option key={l} value={l} />)}</datalist>
                {ledgerIsNew && <p className="text-xs text-primary mt-1">New ledger: created under Sales Accounts.</p>}
              </div>
              <div>
                <label className={lbl} htmlFor="inv-desc">Description (optional)</label>
                <input id="inv-desc" value={description} onChange={(e) => setDescription(e.target.value)} className={input} placeholder="e.g. Course fee, November" />
              </div>
              <div>
                <label className={lbl} htmlFor="inv-amount">Amount (₹){gstOn ? ' before GST' : ''}</label>
                <input id="inv-amount" type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)}
                  className={`${input} font-mono text-lg font-bold`} placeholder="0.00" />
              </div>
            </div>

            <div className="mt-4 rounded-lg bg-surface-raised p-3">
              <label className="flex items-center gap-2.5 text-sm font-semibold text-text cursor-pointer">
                <input type="checkbox" checked={gstOn} onChange={(e) => setGstOn(e.target.checked)} className="w-4 h-4" />
                Add GST
              </label>
              {gstOn && (
                <div className="mt-3 space-y-3">
                  <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="GST rate">
                    {(s?.gst_rates || [5, 12, 18, 28]).map((r) => (
                      <button key={r} type="button" role="radio" aria-checked={rate === r} onClick={() => setRate(r)}
                        className={`px-4 py-2 rounded-lg border text-sm font-semibold ${rate === r ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:text-text'}`}>{r}%</button>
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Customer state">
                    {([['intra', 'Same state (CGST + SGST)'], ['inter', 'Other state (IGST)']] as const).map(([k, t]) => (
                      <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => setKind(k)}
                        className={`px-3 py-2 rounded-lg border text-sm font-semibold ${kind === k ? 'bg-primary/10 text-primary border-primary' : 'border-border text-text-muted hover:text-text'}`}>{t}</button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </Step>
        </div>

        {/* Summary */}
        <aside className="lg:sticky lg:top-4 h-fit bg-surface border border-border rounded-xl p-5">
          <h3 className="text-sm font-bold text-text mb-3">Summary</h3>
          <dl className="text-sm space-y-2">
            <div className="flex justify-between gap-3"><dt className="text-text-muted">Customer</dt>
              <dd className="font-semibold text-right truncate">{customer.trim() || '-'}{isNew && <span className="ml-1 text-2xs text-primary font-bold">NEW</span>}</dd></div>
            <div className="flex justify-between gap-3"><dt className="text-text-muted">Invoice</dt><dd className="font-mono">{ownNo ? invoiceNo || '-' : s?.next_invoice_no || '-'}</dd></div>
            <div className="flex justify-between"><dt className="text-text-muted">Amount</dt><dd className="font-mono">{formatINR(taxable)}</dd></div>
            {taxes.map(([n, v]) => (
              <div key={n} className="flex justify-between"><dt className="text-text-muted">{n} {kind === 'inter' ? rate : rate / 2}%</dt><dd className="font-mono">{formatINR(v)}</dd></div>
            ))}
            <div className="flex justify-between border-t border-border pt-2 mt-1 font-bold"><dt>Total</dt><dd className="font-mono text-primary">{formatINR(total)}</dd></div>
            <div className="flex justify-between"><dt className="text-text-muted">Due</dt><dd>{due}</dd></div>
          </dl>
          {tried && problems.length > 0 && (
            <ul className="mt-3 text-xs text-rose-400 space-y-1" role="alert">{problems.map((p) => <li key={p}>• {p}</li>)}</ul>
          )}
          <button type="submit" disabled={save.isPending || !s}
            className="mt-4 w-full py-3 rounded-lg bg-primary hover:bg-primary-hover text-white text-sm font-bold disabled:opacity-60 transition">
            {save.isPending ? 'Saving in Tally...' : `Save invoice${total > 0 ? ` of ${formatINR(total)}` : ''}`}
          </button>
        </aside>
      </form>
    </div>
  );
};

