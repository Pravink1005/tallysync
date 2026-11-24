import React, { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { AlertTriangle, Building2, CalendarClock, LayoutDashboard, RefreshCw, Wallet, Banknote } from 'lucide-react';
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
  due_next: { vendor: string; bill_ref: string; vch_type: string; vch_no: string; due_date: string; due_source: string; balance: number; days: number }[];
  more_due: number;
  advances: number;
  credit_days_default: number;
}

const dmy = (s: string) => (s && s.length >= 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`;

const TileCard: React.FC<{
  label: string; value: number; note: string; tone?: string; icon: React.ReactNode; to?: string; title?: string;
}> = ({ label, value, note, tone = 'text-text', icon, to, title }) => {
  const body = (
    <>
      <div className="flex items-center justify-between text-2xs font-bold uppercase tracking-wider text-text-muted">
        <span>{label}</span>{icon}
      </div>
      <div className={`text-2xl font-bold font-mono mt-1.5 ${tone}`}>{formatINR(value)}</div>
      <div className="text-2xs text-text-muted mt-1">{note}</div>
    </>
  );
  const cls = 'block bg-surface border border-border rounded-xl p-4 transition-colors';
  return to ? (
    <Link to={to} title={title} className={`${cls} hover:border-primary/50 hover:bg-surface-raised`}>{body}</Link>
  ) : (
    <div className={cls} title={title}>{body}</div>
  );
};

export const DashboardPage: React.FC = () => {
  const { selectedCompany, isAdmin, hasPermission } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [company, setCompany] = useState(selectedCompany || '');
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
    if (companies.length && !companies.includes(company)) setCompany(selectedCompany && companies.includes(selectedCompany) ? selectedCompany : companies[0]);
  }, [companies, company, selectedCompany]);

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
      const fresh = (await api.get<Dashboard>('/dashboard', { params: { company, refresh: true } })).data;
      qc.setQueryData(['dashboard', company], fresh);
    } catch {
      // message shown by the api layer
    } finally {
      setRefreshing(false);
    }
  };

  const d = q.data;
  const all = d ? `/reports?company=${encodeURIComponent(company)}&status=open&from=2000-01-01&to=${d.today}` : undefined;
  const maxUnpaid = Math.max(1, ...(d?.top_suppliers || []).map((s) => s.unpaid));
  const canPay = hasPermission('pay_bill');

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-text flex items-center gap-2">
            <LayoutDashboard className="w-5 h-5 text-primary" /> Dashboard
          </h2>
          <p className="text-xs text-text-muted mt-0.5">What you owe suppliers, what is due and what you paid in cash. Read from Tally Prime.</p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <Building2 className="w-4 h-4 text-primary" />
          <select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
            className="bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-bold text-xs focus:outline-none focus:border-primary">
            {companies.length === 0 && <option value="">No company open in Tally Prime</option>}
            {companies.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          {d && <span className="text-text-muted hidden sm:inline">Updated {d.updated_at.slice(11, 16)}</span>}
          <button type="button" onClick={refresh} disabled={refreshing || q.isFetching || !company} title="Read Tally again"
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
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <TileCard label="Total unpaid" value={d.total_unpaid.amount} to={all} title="Show the unpaid bills in Reports"
              note={d.total_unpaid.count ? plural(d.total_unpaid.count, 'bill') : 'Nothing unpaid'}
              tone={d.total_unpaid.amount > 0.01 ? 'text-text' : 'text-emerald-400'}
              icon={<Wallet className="w-4 h-4 text-primary" />} />
            <TileCard label="Due this week" value={d.due_this_week.amount}
              note={d.due_this_week.count ? `${plural(d.due_this_week.count, 'bill')} · till ${dmy(d.week_end)}` : 'Nothing due this week'}
              tone={d.due_this_week.amount > 0.01 ? 'text-amber-400' : 'text-emerald-400'}
              icon={<CalendarClock className="w-4 h-4 text-amber-400" />} />
            <TileCard label="Overdue" value={d.overdue.amount}
              note={d.overdue.count ? `${plural(d.overdue.count, 'bill')} past the due date` : 'Nothing overdue'}
              tone={d.overdue.amount > 0.01 ? 'text-rose-400' : 'text-emerald-400'}
              icon={<AlertTriangle className={`w-4 h-4 ${d.overdue.amount > 0.01 ? 'text-rose-400' : 'text-text-muted'}`} />} />
            <TileCard label={`Cash paid (${d.month})`} value={d.cash_this_month.amount}
              to={isAdmin() ? '/audit-logs' : undefined} title={isAdmin() ? 'Cash report: Audit Log > Cash report' : undefined}
              note={d.cash_this_month.days_above_limit
                ? `${plural(d.cash_this_month.days_above_limit, 'day')} above ${formatINR(d.cash_this_month.day_limit)} (s.40A(3))`
                : `${plural(d.cash_this_month.count, 'payment')} to suppliers`}
              tone={d.cash_this_month.days_above_limit ? 'text-amber-400' : 'text-text'}
              icon={<Banknote className="w-4 h-4 text-emerald-400" />} />
          </div>

          <div className="grid gap-3 lg:grid-cols-2">
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-4 py-2.5 text-xs font-bold text-text border-b border-border flex items-center justify-between">
                <span>Top suppliers (unpaid)</span>
                {all && <Link to={all} className="text-2xs text-primary font-bold">See all</Link>}
              </h3>
              {d.top_suppliers.length === 0 ? (
                <div className="p-6 text-center text-xs text-text-muted">No unpaid bills.</div>
              ) : (
                <ul className="divide-y divide-border">
                  {d.top_suppliers.map((s) => (
                    <li key={s.vendor}>
                      <Link to={`/reports?company=${encodeURIComponent(company)}&vendor=${encodeURIComponent(s.vendor)}&status=open&from=2000-01-01&to=${d.today}`}
                        className="block px-4 py-2.5 hover:bg-surface-raised">
                        <div className="flex items-center justify-between gap-3 text-xs">
                          <span className="font-bold text-text truncate">{s.vendor}</span>
                          <span className="font-mono font-bold text-text whitespace-nowrap">{formatINR(s.unpaid)}</span>
                        </div>
                        <div className="mt-1.5 h-1.5 rounded-full bg-surface-raised overflow-hidden" aria-hidden="true">
                          <div className="h-full rounded-full bg-primary/70" style={{ width: `${Math.max(3, (s.unpaid / maxUnpaid) * 100)}%` }} />
                        </div>
                        <div className="mt-1 text-2xs text-text-muted">
                          {plural(s.bills, 'bill')}{s.overdue > 0.01 && <span className="text-rose-400 font-bold"> · {formatINR(s.overdue)} overdue</span>}
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
              {d.more_suppliers > 0 && <div className="px-4 py-2 text-2xs text-text-muted border-t border-border">+ {plural(d.more_suppliers, 'more supplier')}</div>}
            </section>

            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-4 py-2.5 text-xs font-bold text-text border-b border-border flex items-center justify-between">
                <span>Due next (overdue and next 7 days)</span>
                {all && <Link to={all} className="text-2xs text-primary font-bold">See all</Link>}
              </h3>
              {d.due_next.length === 0 ? (
                <div className="p-6 text-center text-xs text-text-muted">Nothing due in the next 7 days.</div>
              ) : (
                <table className="w-full text-xs">
                  <tbody className="divide-y divide-border">
                    {d.due_next.map((b) => (
                      <tr key={`${b.vendor}|${b.vch_no}|${b.bill_ref}`}
                        className={canPay ? 'hover:bg-surface-raised cursor-pointer' : ''}
                        title={canPay ? 'Pay this bill' : undefined}
                        onClick={() => canPay && navigate(`/pay-bill?ref=${encodeURIComponent(b.bill_ref)}&vendor=${encodeURIComponent(b.vendor)}&amount=${b.balance}&company=${encodeURIComponent(company)}`)}>
                        <td className="px-4 py-2 whitespace-nowrap">
                          <div className="font-mono">{dmy(b.due_date)}</div>
                          <div className={`text-2xs ${b.days < 0 ? 'text-rose-400 font-bold' : b.days === 0 ? 'text-amber-400 font-bold' : 'text-text-muted'}`}>
                            {b.days < 0 ? `${-b.days} days late` : b.days === 0 ? 'today' : `in ${plural(b.days, 'day')}`}
                          </div>
                        </td>
                        <td className="px-2 py-2">
                          <div className="font-bold">{b.bill_ref}</div>
                          <div className="text-2xs text-text-muted truncate">{b.vendor} · {b.vch_type} {b.vch_no}</div>
                        </td>
                        <td className="px-4 py-2 text-right font-mono font-bold whitespace-nowrap">{formatINR(b.balance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {d.more_due > 0 && <div className="px-4 py-2 text-2xs text-text-muted border-t border-border">+ {plural(d.more_due, 'more bill')} due by {dmy(d.week_end)}</div>}
            </section>
          </div>

          <p className="text-2xs text-text-muted">
            Due date: the bill's Credit Period in Tally, otherwise bill date + credit days ({d.credit_days_default} days by default
            {isAdmin() ? ', change in Settings ⚙️ > Credit days' : ''}).
            {d.advances > 0.01 ? ` Advance / on-account payments not set against a bill: ${formatINR(d.advances)}.` : ''}
          </p>
        </>
      )}
    </div>
  );
};
