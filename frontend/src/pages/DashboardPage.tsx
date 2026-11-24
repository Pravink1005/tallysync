import React, { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { LayoutDashboard, RefreshCw } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { formatINR } from '../utils/formatters';

interface Tile { amount: number; count: number }
interface Dashboard {
  company: string; today: string; week_end: string; month: string; updated_at: string;
  total_unpaid: Tile; due_this_week: Tile; overdue: Tile;
  cash_this_month: Tile & { days_above_limit: number; day_limit: number };
  top_suppliers: { vendor: string; unpaid: number; bills: number; overdue: number }[];
  more_suppliers: number;
  due_next: { vendor: string; bill_ref: string; due_date: string; balance: number; days: number }[];
  more_due: number;
}

const dmy = (s: string) => (s && s.length >= 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
const bills = (n: number) => `${n} bill${n === 1 ? '' : 's'}`;

const TileCard: React.FC<{ label: string; value: number; note: string; tone: string; to?: string }> = ({ label, value, note, tone, to }) => {
  const body = (
    <>
      <div className="text-sm font-bold text-text-muted">{label}</div>
      <div className={`text-3xl font-bold font-mono mt-2 ${tone}`}>{formatINR(value)}</div>
      <div className="text-xs text-text-muted mt-1.5">{note}</div>
    </>
  );
  const cls = 'block bg-surface border border-border rounded-xl p-5 transition-colors';
  return to ? <Link to={to} className={`${cls} hover:border-primary/50 hover:bg-surface-raised`}>{body}</Link> : <div className={cls}>{body}</div>;
};

export const DashboardPage: React.FC = () => {
  const { selectedCompany, setSelectedCompany, hasPermission } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const company = selectedCompany;
  const [refreshing, setRefreshing] = useState(false);

  const { data: companies = [] } = useQuery<string[]>({
    queryKey: ['companies'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/companies');
        if (Array.isArray(res.data)) return res.data;
        if (res.data && Array.isArray(res.data.companies)) return res.data.companies;
        return [];
      } catch {
        return [];
      }
    },
    staleTime: 60000,
  });
  useEffect(() => {
    if (companies.length && !companies.includes(company)) setSelectedCompany(companies[0]);
  }, [companies, company, setSelectedCompany]);

  const q = useQuery<Dashboard>({
    queryKey: ['dashboard', company],
    queryFn: async () => (await api.get<Dashboard>('/dashboard', { params: { company } })).data,
    enabled: !!company,
    staleTime: 60000,
    retry: false,
  });
  const refresh = async () => {
    setRefreshing(true);
    try {
      qc.setQueryData(['dashboard', company], (await api.get<Dashboard>('/dashboard', { params: { company, refresh: true } })).data);
    } catch {
      // message shown by the api layer
    } finally {
      setRefreshing(false);
    }
  };

  const d = q.data;
  const reportFor = (vendor?: string) =>
    d ? `/reports?company=${encodeURIComponent(company)}&status=open&from=2000-01-01&to=${d.today}${vendor ? `&vendor=${encodeURIComponent(vendor)}` : ''}` : undefined;
  const canPay = hasPermission('pay_bill');
  const pay = (b: Dashboard['due_next'][number]) =>
    navigate(`/pay-bill?ref=${encodeURIComponent(b.bill_ref)}&vendor=${encodeURIComponent(b.vendor)}&amount=${b.balance}&company=${encodeURIComponent(company)}`);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-text flex items-center gap-2">
            <LayoutDashboard className="w-5 h-5 text-primary" /> Dashboard
          </h2>
          <p className="text-xs text-text-muted mt-0.5">Money you owe your suppliers, from Tally Prime.</p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <select value={company} onChange={(e) => setSelectedCompany(e.target.value)} aria-label="Company"
            className="bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-bold text-xs focus:outline-none focus:border-primary">
            {companies.length === 0 && <option value="">No company open in Tally</option>}
            {companies.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <button type="button" onClick={refresh} disabled={refreshing || q.isFetching || !company}
            title={d ? `Updated ${d.updated_at.slice(11, 16)}. Click to read Tally again.` : 'Read Tally again'}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-border font-bold text-text hover:bg-surface-raised disabled:opacity-50">
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing || q.isFetching ? 'animate-spin' : ''}`} /> Refresh
          </button>
        </div>
      </div>

      {q.isFetching && !d && <div className="text-xs text-text-muted p-8 text-center">Reading Tally Prime...</div>}
      {q.isError && !d && (
        <div className="text-xs text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
          {(q.error as any)?.response?.data?.detail || 'Could not read the dashboard from Tally Prime.'}
        </div>
      )}

      {d && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
            <TileCard label="To pay" value={d.total_unpaid.amount} to={reportFor()}
              note={d.total_unpaid.count ? `${bills(d.total_unpaid.count)} not fully paid` : 'You owe nothing'}
              tone={d.total_unpaid.amount > 0.01 ? 'text-text' : 'text-emerald-400'} />
            <TileCard label="Late" value={d.overdue.amount}
              note={d.overdue.count ? `${bills(d.overdue.count)} past the due date` : 'Nothing is late'}
              tone={d.overdue.amount > 0.01 ? 'text-rose-400' : 'text-emerald-400'} />
            <TileCard label="Due in the next 7 days" value={d.due_this_week.amount}
              note={d.due_this_week.count ? `${bills(d.due_this_week.count)}, by ${dmy(d.week_end)}` : 'Nothing due this week'}
              tone={d.due_this_week.amount > 0.01 ? 'text-amber-400' : 'text-emerald-400'} />
            <TileCard label={`Cash paid in ${d.month}`} value={d.cash_this_month.amount}
              note={d.cash_this_month.days_above_limit
                ? `On ${d.cash_this_month.days_above_limit} day(s) one supplier got more than ${formatINR(d.cash_this_month.day_limit)} in cash`
                : `${d.cash_this_month.count} cash payment${d.cash_this_month.count === 1 ? '' : 's'} to suppliers`}
              tone={d.cash_this_month.days_above_limit ? 'text-amber-400' : 'text-text'} />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-4 py-3 text-sm font-bold text-text border-b border-border">Who you owe most</h3>
              {d.top_suppliers.length === 0 ? (
                <div className="p-6 text-center text-xs text-text-muted">You owe nothing.</div>
              ) : (
                <table className="w-full text-xs">
                  <thead className="bg-surface-raised text-text-muted">
                    <tr><th className="text-left px-4 py-2">Supplier</th><th className="text-right px-2 py-2">Bills</th>
                      <th className="text-right px-2 py-2">To pay</th><th className="text-right px-4 py-2">Late</th></tr>
                  </thead>
                  <tbody>
                    {d.top_suppliers.map((s) => (
                      <tr key={s.vendor} onClick={() => navigate(reportFor(s.vendor)!)} title="See this supplier's bills"
                        className="border-t border-border hover:bg-surface-raised cursor-pointer">
                        <td className="px-4 py-2.5 font-bold text-primary">{s.vendor}</td>
                        <td className="px-2 py-2.5 text-right">{s.bills}</td>
                        <td className="px-2 py-2.5 text-right font-mono font-bold">{formatINR(s.unpaid)}</td>
                        <td className="px-4 py-2.5 text-right font-mono">{s.overdue > 0.01 ? <span className="text-rose-400">{formatINR(s.overdue)}</span> : '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {d.more_suppliers > 0 && <div className="px-4 py-2 text-xs text-text-muted border-t border-border">and {d.more_suppliers} more</div>}
            </section>

            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-4 py-3 text-sm font-bold text-text border-b border-border">Pay soon</h3>
              {d.due_next.length === 0 ? (
                <div className="p-6 text-center text-xs text-text-muted">No bill is late or due in the next 7 days.</div>
              ) : (
                <table className="w-full text-xs">
                  <thead className="bg-surface-raised text-text-muted">
                    <tr><th className="text-left px-4 py-2">When</th><th className="text-left px-2 py-2">Bill</th>
                      <th className="text-right px-2 py-2">Amount</th><th className="px-4 py-2" /></tr>
                  </thead>
                  <tbody>
                    {d.due_next.map((b) => (
                      <tr key={`${b.vendor}|${b.bill_ref}`} className="border-t border-border">
                        <td className="px-4 py-2.5 whitespace-nowrap">
                          <span className={`font-bold ${b.days < 0 ? 'text-rose-400' : b.days === 0 ? 'text-amber-400' : 'text-text'}`}>
                            {b.days < 0 ? `Late ${-b.days} days` : b.days === 0 ? 'Today' : `In ${b.days} day${b.days === 1 ? '' : 's'}`}
                          </span>
                          <div className="text-2xs text-text-muted">due {dmy(b.due_date)}</div>
                        </td>
                        <td className="px-2 py-2.5"><div className="font-bold">{b.bill_ref}</div><div className="text-2xs text-text-muted">{b.vendor}</div></td>
                        <td className="px-2 py-2.5 text-right font-mono font-bold whitespace-nowrap">{formatINR(b.balance)}</td>
                        <td className="px-4 py-2.5 text-right">
                          {canPay && (
                            <button type="button" onClick={() => pay(b)}
                              className="px-3 py-1 rounded-md bg-primary text-white text-xs font-bold hover:bg-primary-hover">Pay</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {d.more_due > 0 && <div className="px-4 py-2 text-xs text-text-muted border-t border-border">and {bills(d.more_due)} more ({reportFor() && <Link to={reportFor()!} className="text-primary font-bold">see all</Link>})</div>}
            </section>
          </div>
        </>
      )}
    </div>
  );
};
