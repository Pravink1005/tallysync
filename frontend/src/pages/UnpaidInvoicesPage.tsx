import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Download, Hourglass, Search, WifiOff } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { downloadError, downloadFile, SORTS } from '../utils/download';
import { useCompanies } from '../components/Common/useCompanies';
import { formatINR } from '../utils/formatters';
import { dmy, type OpenInvoice } from './ReceivePaymentPage';

type Due = '' | 'late' | 'week';

export const UnpaidInvoicesPage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { hasPermission } = useAuth();
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  const [due, setDue] = useState<Due>('');
  const [sort, setSort] = useState(() => { try { return localStorage.getItem('tf_unpaid_invoices_sort') || 'date_new'; } catch { return 'date_new'; } });
  const [busy, setBusy] = useState(false);
  const { error } = useToast();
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

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-text flex items-center gap-2"><Hourglass className="w-6 h-6 text-amber-400" /> Unpaid Invoices</h2>
          <p className="text-sm text-text-muted mt-1">Money customers still owe you, from the sales invoices in Tally.</p>
        </div>
        <select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
          className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          {companies.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>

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

      {d?.as_of && (
        <div className="flex items-center gap-2 text-xs text-amber-300 p-3 rounded-lg border border-amber-500/30 bg-amber-500/5">
          <WifiOff className="w-4 h-4" /> Tally Prime is offline: this is the last copy read ({d.as_of}), plus invoices waiting in Pending.
        </div>
      )}

      {q.isFetching && !d && <div className="text-xs text-text-muted p-6 text-center">Reading Tally Prime...</div>}
      {q.isError && !d && (
        <div className="text-xs text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
          {(q.error as any)?.response?.data?.detail || 'Could not read the invoices from Tally Prime.'}
        </div>
      )}

      {d && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="bg-surface border border-border rounded-xl p-5">
              <div className="text-sm font-semibold text-text-muted">To collect</div>
              <div className="text-2xl font-bold font-mono mt-1.5 text-text">{formatINR(d.total)}</div>
              <div className="text-sm text-text-muted mt-1">{d.count} invoice{d.count === 1 ? '' : 's'}</div>
            </div>
            <div className="bg-surface border border-border rounded-xl p-5">
              <div className="text-sm font-semibold text-text-muted">Late</div>
              <div className={`text-2xl font-bold font-mono mt-1.5 ${d.late_total > 0.01 ? 'text-rose-400' : 'text-emerald-400'}`}>{formatINR(d.late_total)}</div>
              <div className="text-sm text-text-muted mt-1">{d.late_count ? `${d.late_count} invoice${d.late_count === 1 ? '' : 's'} past the due date` : 'Nothing is late'}</div>
            </div>
          </div>

          <section className="bg-surface border border-border rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-surface-raised text-text-muted">
                  <tr>
                    <th className="text-left p-2.5">Invoice date</th><th className="text-left p-2.5">Customer</th><th className="text-left p-2.5">Invoice no</th>
                    <th className="text-right p-2.5">Amount</th><th className="text-right p-2.5">Received</th><th className="text-right p-2.5">To collect</th>
                    <th className="text-left p-2.5">Due</th><th className="px-4 py-3" />
                  </tr>
                </thead>
                <tbody>
                  {d.items.map((i) => (
                    <tr key={`${i.customer}|${i.ref}`} className="border-t border-border">
                      <td className="px-4 py-3 font-mono">{dmy(i.date)}</td>
                      <td className="px-4 py-3 font-bold">{i.customer}
                        {i.billwise_off && <div className="text-2xs font-normal text-amber-300" title="Bill-wise is off for this customer in Tally">bill-wise off</div>}</td>
                      <td className="px-4 py-3"><div className="font-bold">{i.ref}</div><div className={`text-2xs ${i.pending ? 'text-amber-300' : 'text-text-muted'}`}>{i.pending ? 'Waiting in Pending' : i.is_opening ? 'Opening balance' : `Tally Sales ${i.voucher_no}`}</div></td>
                      <td className="px-4 py-3 text-right font-mono">{formatINR(i.original_amount)}</td>
                      <td className="px-4 py-3 text-right font-mono text-emerald-400">{i.paid_amount > 0.01 ? formatINR(i.paid_amount) : '-'}
                        {(i.payments?.filter((x) => !x.is_note).length || 0) > 1 && <div className="text-2xs text-text-muted font-sans">{i.payments!.filter((x) => !x.is_note).length} payments</div>}
                        {(i.notes_amount || 0) > 0.01 && <div className="text-2xs text-amber-300 font-sans">+ {formatINR(i.notes_amount || 0)} credit note</div>}</td>
                      <td className="px-4 py-3 text-right font-mono font-bold text-rose-400">{formatINR(i.amount)}</td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {i.overdue_days ? <span className="text-rose-400 font-bold">Late {i.overdue_days} days</span>
                          : i.due_date ? <span className="text-text-muted">{i.days_to_due === 0 ? 'Today' : `Due ${dmy(i.due_date)}`}</span> : '-'}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {hasPermission('receive_payment') && (
                          <button type="button"
                            onClick={() => navigate(`/receive-payment?company=${encodeURIComponent(company)}&customer=${encodeURIComponent(i.customer)}&invoice=${encodeURIComponent(i.ref)}`)}
                            className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold">Receive</button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {d.items.length === 0 && (
                    <tr><td colSpan={8} className="p-6 text-center text-text-muted">{due ? 'No invoices here.' : 'Customers owe you nothing.'}</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
};
