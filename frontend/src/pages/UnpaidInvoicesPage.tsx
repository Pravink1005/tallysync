import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Hourglass, Search } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useCompanies } from '../components/Common/useCompanies';
import { formatINR } from '../utils/formatters';
import type { OpenInvoice } from './ReceivePaymentPage';

const dmy = (s: string) => (s && s.length >= 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
type Due = '' | 'late' | 'week';

export const UnpaidInvoicesPage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { hasPermission } = useAuth();
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  const [due, setDue] = useState<Due>('');

  const q = useQuery<{ items: OpenInvoice[]; count: number; total: number; late_total: number; late_count: number }>({
    queryKey: ['unpaid-invoices', company, 'list', search, due],
    queryFn: async () => (await api.get('/customers/unpaid', { params: { company, search: search || undefined, due: due || undefined } })).data,
    enabled: !!company,
    retry: false,
  });
  const d = q.data;

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-text flex items-center gap-2"><Hourglass className="w-5 h-5 text-amber-400" /> Unpaid Invoices</h2>
        <p className="text-xs text-text-muted mt-0.5">Money customers still owe you, from the sales invoices in Tally.</p>
      </div>

      <div className="bg-surface border border-border rounded-xl p-3.5 flex flex-wrap items-center gap-3 text-xs">
        <select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
          className="bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-bold focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          {companies.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <div className="relative flex-1 min-w-[200px] max-w-md">
          <Search className="w-4 h-4 text-text-muted absolute left-3 top-2" />
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search customer or invoice no..."
            className="w-full bg-surface-raised border border-border rounded-lg pl-9 pr-3 py-1.5 text-text focus:outline-none focus:border-primary" />
        </div>
        <div className="flex rounded-lg border border-border overflow-hidden" role="group" aria-label="Due">
          {([['', 'All'], ['late', 'Late'], ['week', 'Due this week']] as [Due, string][]).map(([k, text]) => (
            <button key={k || 'all'} type="button" aria-pressed={due === k} onClick={() => setDue(k)}
              className={`px-3 py-1.5 font-bold ${due === k ? (k === 'late' ? 'bg-rose-500 text-white' : 'bg-primary text-white') : 'text-text-muted hover:bg-surface-raised'}`}>
              {text}
            </button>
          ))}
        </div>
      </div>

      {q.isFetching && !d && <div className="text-xs text-text-muted p-6 text-center">Reading Tally Prime...</div>}
      {q.isError && !d && (
        <div className="text-xs text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
          {(q.error as any)?.response?.data?.detail || 'Could not read the invoices from Tally Prime.'}
        </div>
      )}

      {d && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="bg-surface border border-border rounded-xl p-4">
              <div className="text-xs font-bold text-text-muted">To collect</div>
              <div className="text-2xl font-bold font-mono mt-1 text-text">{formatINR(d.total)}</div>
              <div className="text-xs text-text-muted mt-0.5">{d.count} invoice{d.count === 1 ? '' : 's'}</div>
            </div>
            <div className="bg-surface border border-border rounded-xl p-4">
              <div className="text-xs font-bold text-text-muted">Late</div>
              <div className={`text-2xl font-bold font-mono mt-1 ${d.late_total > 0.01 ? 'text-rose-400' : 'text-emerald-400'}`}>{formatINR(d.late_total)}</div>
              <div className="text-xs text-text-muted mt-0.5">{d.late_count ? `${d.late_count} invoice${d.late_count === 1 ? '' : 's'} past the due date` : 'Nothing is late'}</div>
            </div>
          </div>

          <section className="bg-surface border border-border rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-surface-raised text-text-muted">
                  <tr>
                    <th className="text-left p-2.5">Invoice date</th><th className="text-left p-2.5">Customer</th><th className="text-left p-2.5">Invoice no</th>
                    <th className="text-right p-2.5">Amount</th><th className="text-right p-2.5">Received</th><th className="text-right p-2.5">To collect</th>
                    <th className="text-left p-2.5">Due</th><th className="p-2.5" />
                  </tr>
                </thead>
                <tbody>
                  {d.items.map((i) => (
                    <tr key={`${i.customer}|${i.ref}`} className="border-t border-border">
                      <td className="p-2.5 font-mono">{dmy(i.date)}</td>
                      <td className="p-2.5 font-bold">{i.customer}</td>
                      <td className="p-2.5"><div className="font-bold">{i.ref}</div><div className="text-2xs text-text-muted">Tally Sales {i.voucher_no}</div></td>
                      <td className="p-2.5 text-right font-mono">{formatINR(i.original_amount)}</td>
                      <td className="p-2.5 text-right font-mono text-emerald-400">{formatINR(i.paid_amount)}</td>
                      <td className="p-2.5 text-right font-mono font-bold text-rose-400">{formatINR(i.amount)}</td>
                      <td className="p-2.5 whitespace-nowrap">
                        {i.overdue_days ? <span className="text-rose-400 font-bold">Late {i.overdue_days} days</span>
                          : i.due_date ? <span className="text-text-muted">{i.days_to_due === 0 ? 'Today' : `Due ${dmy(i.due_date)}`}</span> : '-'}
                      </td>
                      <td className="p-2.5 text-right">
                        {hasPermission('receive_payment') && (
                          <button type="button"
                            onClick={() => navigate(`/receive-payment?customer=${encodeURIComponent(i.customer)}&invoice=${encodeURIComponent(i.ref)}`)}
                            className="px-3 py-1 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold">Receive</button>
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
