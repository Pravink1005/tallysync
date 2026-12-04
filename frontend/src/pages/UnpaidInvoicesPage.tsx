import React, { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { CalendarDays, Download, Hourglass, Pencil, Search, Trash2, WifiOff, X } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { downloadError, downloadFile, SORTS } from '../utils/download';
import { useCompanies } from '../components/Common/useCompanies';
import { formatINR } from '../utils/formatters';
import { dmy, type OpenInvoice } from './ReceivePaymentPage';
import { Pager, pageOf } from '../components/Common/Pager';
import { ConfirmDeleteModal } from '../components/Customers/ConfirmDeleteModal';
import { apiError, deleteInvoice, editInvoiceUrl } from '../utils/customerChanges';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { StatCard } from '../components/Common/StatCard';
import { PageHeader } from '../components/Common/PageHeader';

type Due = '' | 'late' | 'week';
type Age = '' | '0-30' | '31-60' | '61-90' | '90+';
const AGES: [Age, string][] = [['', 'All'], ['0-30', '0-30 days'], ['31-60', '31-60 days'], ['61-90', '61-90 days'], ['90+', '90+ days']];
/** How many days old the invoice is (by invoice date); opening balances count as the oldest. */
const ageOf = (i: OpenInvoice): Age => {
  if (!i.date) return '90+';
  const days = Math.floor((Date.now() - new Date(i.date + 'T00:00:00').getTime()) / 86400000);
  return days <= 30 ? '0-30' : days <= 60 ? '31-60' : days <= 90 ? '61-90' : '90+';
};

type DateOn = 'date' | 'due_date';
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
/** Quick periods for the calendar: [label, from, to] (the tax year runs April to March). */
const presets = (now = new Date()): [string, string, string][] => {
  const y = now.getFullYear(), m = now.getMonth();
  const fy = m >= 3 ? y : y - 1;
  return [
    ['This month', iso(new Date(y, m, 1)), iso(new Date(y, m + 1, 0))],
    ['Last month', iso(new Date(y, m - 1, 1)), iso(new Date(y, m, 0))],
    ['Last 3 months', iso(new Date(y, m - 2, 1)), iso(new Date(y, m + 1, 0))],
    ['This tax year', `${fy}-04-01`, `${fy + 1}-03-31`],
  ];
};

export const UnpaidInvoicesPage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { hasPermission } = useAuth();
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  const [due, setDue] = useState<Due>('');
  const [sort, setSort] = useState(() => { try { return localStorage.getItem('tf_unpaid_invoices_sort') || 'date_new'; } catch { return 'date_new'; } });
  const [age, setAge] = useState<Age>('');
  const [dateOn, setDateOn] = useState<DateOn>('date');      // the calendar filters by invoice date or by due date
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);
  const [busy, setBusy] = useState(false);
  const { error, success } = useToast();
  const qc = useQueryClient();
  const [del, setDel] = useState<OpenInvoice | null>(null);
  const [delBusy, setDelBusy] = useState(false);
  const [delError, setDelError] = useState('');
  const confirmDelete = async (reason: string) => {
    if (!del) return;
    setDelBusy(true); setDelError('');
    try {
      const r = await deleteInvoice(company, del.customer, del.ref, reason);
      success('Invoice deleted', r.message || 'Done.');
      setDel(null);
      qc.invalidateQueries({ queryKey: ['unpaid-invoices'] });
      qc.invalidateQueries({ queryKey: ['customer-statement'] });
      qc.invalidateQueries({ queryKey: ['customer-summary'] });
    } catch (e) { setDelError(apiError(e, 'Tally did not accept the change.')); }
    finally { setDelBusy(false); }
  };
  const params = { company, search: search || undefined, due: due || undefined, sort };
  const exportExcel = async () => {
    setBusy(true);
    try { await downloadFile('/customers/unpaid', { ...params, format: 'xlsx' }, 'Unpaid_invoices.xlsx'); }
    catch (e) { error('Download failed', await downloadError(e, 'Could not make the Excel file.')); }
    finally { setBusy(false); }
  };

  const q = useQuery<{ items: OpenInvoice[]; count: number; total: number; late_total: number; late_count: number; as_of?: string | null }>({
    queryKey: ['unpaid-invoices', company, 'list', search, due, sort],
    queryFn: async () => (await api.get('/customers/unpaid', { params })).data,
    enabled: !!company,
    retry: false,
  });
  const d = q.data;
  // invoices in the chosen dates (an invoice with no date, e.g. an opening balance, only when no date is chosen)
  const inDates = useMemo(() => (d?.items || []).filter((i) => {
    if (!from && !to) return true;
    const v = (dateOn === 'date' ? i.date : i.due_date) || '';
    return !!v && (!from || v >= from) && (!to || v <= to);
  }), [d, dateOn, from, to]);
  const ages = useMemo(() => {
    const out: Record<string, number> = { '': 0, '0-30': 0, '31-60': 0, '61-90': 0, '90+': 0 };
    for (const i of inDates) { out[''] += i.amount; out[ageOf(i)] += i.amount; }
    return out;
  }, [inDates]);
  const rows = useMemo(() => inDates.filter((i) => !age || ageOf(i) === age), [inDates, age]);
  // the figures at the top: for the invoices shown (dates, age, Late / Due this week and search all apply)
  const kpi = useMemo(() => {
    const sum = (xs: OpenInvoice[], f: (i: OpenInvoice) => number) => xs.reduce((a, i) => a + (f(i) || 0), 0);
    const late = rows.filter((i) => (i.overdue_days || 0) > 0);
    const week = rows.filter((i) => i.days_to_due != null && i.days_to_due >= 0 && i.days_to_due <= 6);
    return {
      invoiced: sum(rows, (i) => i.original_amount), count: rows.length,
      received: sum(rows, (i) => i.paid_amount + (i.notes_amount || 0)), paidCount: rows.filter((i) => i.paid_amount > 0.01).length,
      balance: sum(rows, (i) => i.amount), customers: new Set(rows.map((i) => i.customer.toLowerCase())).size,
      late: sum(late, (i) => i.amount), lateCount: late.length, week: sum(week, (i) => i.amount), weekCount: week.length,
    };
  }, [rows]);
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`;

  useEffect(() => { setPage(1); }, [search, due, sort, age, company, size, dateOn, from, to]);
  const pg = pageOf(rows, page, size);

  return (
    <div className="space-y-5">
      {del && (
        <ConfirmDeleteModal title={`Delete invoice ${del.ref}?`} confirmLabel="Delete invoice" busy={delBusy} error={delError}
          onClose={() => { setDel(null); setDelError(''); }} onConfirm={confirmDelete}>
          {formatINR(del.original_amount)} for {del.customer} will be removed from Tally. Nothing was received against it. Its number is not used again.
        </ConfirmDeleteModal>
      )}
      <PageHeader icon={Hourglass} tone="warn" title="What to Collect" subtitle="Money customers still owe you, from the sales invoices in Tally."
        actions={<select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
            className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
            {companies.length === 0 && <option value="">No company open in Tally</option>}
            <CompanyOptions companies={companies} />
        </select>} />

      <div className="flex flex-wrap items-center gap-3 text-sm">
        <div className="relative flex-1 min-w-[220px] max-w-md">
          <Search className="w-4 h-4 text-text-muted absolute left-3 top-3" />
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search customer or invoice no..."
            className="w-full bg-surface border border-border rounded-lg pl-9 pr-3 py-2.5 text-text focus:outline-none focus:border-primary" />
        </div>
        <div className="flex rounded-lg border border-border overflow-hidden" role="group" aria-label="Due">
          {([['', 'All'], ['late', 'Late'], ['week', 'Due this week']] as [Due, string][]).map(([k, text]) => (
            <button key={k || 'all'} type="button" aria-pressed={due === k} onClick={() => setDue(k)}
              className={`px-4 py-2.5 font-semibold ${due === k ? (k === 'late' ? 'bg-rose-500 text-white' : 'bg-primary text-white') : 'bg-surface text-text-muted hover:text-text'}`}>
              {text}
            </button>
          ))}
        </div>
        <select value={sort} aria-label="Sort" onChange={(e) => { setSort(e.target.value); try { localStorage.setItem('tf_unpaid_invoices_sort', e.target.value); } catch { /* ok */ } }}
          className="bg-surface border border-border rounded-lg px-3 py-2.5 text-text font-semibold focus:outline-none focus:border-primary">
          {SORTS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
        </select>
        <button type="button" onClick={exportExcel} disabled={busy || !d || d.items.length === 0}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg border border-border bg-surface text-text font-semibold hover:bg-surface-raised disabled:opacity-50">
          <Download className="w-4 h-4" /> {busy ? 'Making...' : 'Excel'}
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="Dates">
        <CalendarDays className="w-4 h-4 text-text-muted" />
        <select value={dateOn} onChange={(e) => setDateOn(e.target.value as DateOn)} aria-label="Date of"
          className="bg-surface border border-border rounded-lg px-3 py-2 text-text font-semibold focus:outline-none focus:border-primary">
          <option value="date">Invoice date</option>
          <option value="due_date">Due date</option>
        </select>
        <label className="flex items-center gap-1.5 text-text-muted">From
          <input type="date" aria-label="From" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)}
            className="bg-surface border border-border rounded-lg px-3 py-2 text-text focus:outline-none focus:border-primary" /></label>
        <label className="flex items-center gap-1.5 text-text-muted">To
          <input type="date" aria-label="To" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)}
            className="bg-surface border border-border rounded-lg px-3 py-2 text-text focus:outline-none focus:border-primary" /></label>
        {presets().map(([label, f, t]) => (
          <button key={label} type="button" aria-pressed={from === f && to === t} onClick={() => { setFrom(f); setTo(t); }}
            className={`px-3 py-2 rounded-lg border text-xs font-semibold ${from === f && to === t ? 'bg-primary text-white border-primary' : 'bg-surface border-border text-text-muted hover:text-text'}`}>{label}</button>
        ))}
        {(from || to) && (
          <button type="button" onClick={() => { setFrom(''); setTo(''); }} className="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-xs font-semibold text-text-muted hover:text-text">
            <X className="w-3.5 h-3.5" /> All dates</button>)}
      </div>

      {d?.as_of && (
        <div className="flex items-center gap-2 text-xs text-warn p-3 rounded-lg border border-warn/30 bg-warn/5">
          <WifiOff className="w-4 h-4" /> Tally Prime is offline: this is the last copy read ({d.as_of}), plus invoices waiting in Pending.
        </div>
      )}

      {q.isFetching && !d && <div className="text-xs text-text-muted p-6 text-center">Reading Tally Prime...</div>}
      {q.isError && !d && (
        <div className="text-xs text-error p-4 border border-error/30 rounded-xl bg-error/5">
          {(q.error as any)?.response?.data?.detail || 'Could not read the invoices from Tally Prime.'}
        </div>
      )}

      {d && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-5 gap-3" data-testid="kpis">
            <StatCard label="Total invoiced" value={formatINR(kpi.invoiced)} sub={`${plural(kpi.count, 'invoice')} · ${plural(kpi.customers, 'customer')}`} />
            <StatCard label="Received so far" value={formatINR(kpi.received)} tone="success"
              sub={kpi.paidCount ? `part paid on ${plural(kpi.paidCount, 'invoice')}` : 'Nothing received yet'} />
            <StatCard label="To collect" value={formatINR(kpi.balance)} tone={kpi.balance > 0.01 ? 'error' : 'success'}
              sub={`${plural(kpi.count, 'invoice')} still open`} />
            <StatCard label="Late" value={formatINR(kpi.late)} tone={kpi.late > 0.01 ? 'error' : 'success'}
              sub={kpi.lateCount ? `${plural(kpi.lateCount, 'invoice')} past the due date` : 'Nothing is late'} />
            <StatCard label="Due this week" value={formatINR(kpi.week)} tone={kpi.week > 0.01 ? 'warn' : 'default'}
              sub={kpi.weekCount ? `${plural(kpi.weekCount, 'invoice')}, today and the next 6 days` : 'Nothing due this week'} />
          </div>
          {(from || to) && <p className="text-xs text-text-muted -mt-2">Figures for {dateOn === 'date' ? 'invoices dated' : 'invoices due'} {from ? `from ${dmy(from)}` : ''} {to ? `to ${dmy(to)}` : ''}. The Excel file has every open invoice.</p>}

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2" role="group" aria-label="Invoice age">
            {AGES.map(([k, text]) => (
              <button key={k || 'all'} type="button" aria-pressed={age === k} onClick={() => setAge(k)}
                className={`text-left rounded-lg border px-3 py-2 ${age === k ? 'bg-primary/10 border-primary text-primary' : 'bg-surface border-border text-text-muted hover:text-text'}`}>
                <div className="text-xs font-semibold">{text}</div>
                <div className="font-mono font-bold text-sm">{formatINR(ages[k])}</div>
              </button>
            ))}
          </div>

          <section className="bg-surface border border-border rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-surface-raised text-text-muted">
                  <tr>
                    <th className="text-left px-4 py-3">Invoice date</th><th className="text-left px-4 py-3">Customer</th><th className="text-left px-4 py-3">Invoice no</th>
                    <th className="text-right px-4 py-3">Amount</th><th className="text-right px-4 py-3">Received</th><th className="text-right px-4 py-3">To collect</th>
                    <th className="text-left px-4 py-3">Due</th><th className="px-4 py-3" />
                  </tr>
                </thead>
                <tbody>
                  {pg.rows.map((i) => (
                    <tr key={`${i.customer}|${i.ref}`} className="border-t border-border">
                      <td className="px-4 py-3 font-mono">{dmy(i.date)}</td>
                      <td className="px-4 py-3 font-bold">{i.customer}
                        {i.billwise_off && <div className="text-2xs font-normal text-warn" title="Bill-wise is off for this customer in Tally">bill-wise off</div>}</td>
                      <td className="px-4 py-3"><div className="font-bold">{i.ref}</div><div className={`text-2xs ${i.pending ? 'text-warn' : 'text-text-muted'}`}>{i.pending ? 'Waiting in Pending' : i.is_opening ? 'Opening balance' : `Tally Sales ${i.voucher_no}`}</div></td>
                      <td className="px-4 py-3 text-right font-mono">{formatINR(i.original_amount)}</td>
                      <td className="px-4 py-3 text-right font-mono text-success">{i.paid_amount > 0.01 ? formatINR(i.paid_amount) : '-'}
                        {(i.payments?.filter((x) => !x.is_note).length || 0) > 1 && <div className="text-2xs text-text-muted font-sans">{i.payments!.filter((x) => !x.is_note).length} payments</div>}
                        {(i.notes_amount || 0) > 0.01 && <div className="text-2xs text-warn font-sans">+ {formatINR(i.notes_amount || 0)} credit note</div>}</td>
                      <td className="px-4 py-3 text-right font-mono font-bold text-error">{formatINR(i.amount)}</td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {i.overdue_days ? <span className="text-error font-bold">Late {i.overdue_days} days</span>
                          : i.due_date ? <span className="text-text-muted">{i.days_to_due === 0 ? 'Today' : `Due ${dmy(i.due_date)}`}</span> : '-'}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        {i.can_change && hasPermission('add_invoice') && (
                          <span className="inline-flex items-center gap-1 mr-2">
                            <button type="button" onClick={() => navigate(editInvoiceUrl(company, i.customer, i.ref))} aria-label={`Edit invoice ${i.ref}`} title="Edit this invoice"
                              className="p-1.5 rounded text-text-muted hover:text-text hover:bg-surface-raised"><Pencil className="w-3.5 h-3.5" /></button>
                            <button type="button" onClick={() => { setDelError(''); setDel(i); }} aria-label={`Delete invoice ${i.ref}`} title="Delete this invoice"
                              className="p-1.5 rounded text-error hover:bg-error/10"><Trash2 className="w-3.5 h-3.5" /></button>
                          </span>
                        )}
                        {hasPermission('receive_payment') && (
                          <button type="button"
                            onClick={() => navigate(`/receive-payment?company=${encodeURIComponent(company)}&customer=${encodeURIComponent(i.customer)}&invoice=${encodeURIComponent(i.ref)}`)}
                            className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold">Receive</button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr><td colSpan={8} className="p-6 text-center text-text-muted">{due || age || from || to ? 'No invoices here.' : 'Customers owe you nothing.'}</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            <Pager total={rows.length} page={pg.page} size={size} onPage={setPage} onSize={setSize} noun="invoices" />
          </section>
        </>
      )}
    </div>
  );
};
