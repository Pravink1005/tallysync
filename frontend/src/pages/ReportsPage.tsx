import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { BarChart3, Building2, FileSpreadsheet, FileText, RefreshCw, Users } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { DateRangePicker } from '../components/Common/DateRangePicker';
import { formatINR } from '../utils/formatters';
import type { MastersData } from '../types';

interface PayLine { vch_no: string; date: string; amount: number; ref: string; mode: string }
interface BillRow {
  vendor: string; date: string; bill_ref: string; vch_type: string; vch_no: string; item: string;
  amount: number; paid: number; balance: number; status: 'SETTLED' | 'PARTIALLY_PAID' | 'UNPAID';
  status_label: string; age_days: number | null; payments: PayLine[];
  due_date: string; due_source: string; overdue_days: number | null;
}
interface LedgerLine { date: string; vch_type: string; vch_no: string; ref: string; bill: number; paid: number; balance: number }
interface SupplierRow {
  vendor: string; bills_count: number; bills_amount: number; paid_on_bills: number; balance_on_bills: number;
  unpaid_count: number; oldest_unpaid_days: number | null; advances: number;
  opening_due: number; billed_in_period: number; paid_in_period: number; closing_due: number; ledger: LedgerLine[];
}
interface Report {
  company: string; vendor: string | null; date_from: string; date_to: string; as_of: string;
  suppliers: SupplierRow[]; bills: BillRow[];
  advances: { vendor: string; date: string; vch_no: string; amount: number; ref: string; mode: string }[];
  pending: { kind: string; vendor: string; date: string; ref: string; amount: number; mode: string; status: string }[];
  totals: Omit<SupplierRow, 'vendor' | 'oldest_unpaid_days' | 'ledger'>;
}
type Status = 'all' | 'paid' | 'part' | 'unpaid' | 'open';
type View = 'bills' | 'ledger';

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);

/** Quick periods; the financial year runs April to March. */
function period(key: string): [string, string] {
  const t = new Date();
  const y = t.getFullYear();
  const m = t.getMonth();
  const fyStart = m >= 3 ? y : y - 1;
  switch (key) {
    case 'last-month':
      return [iso(new Date(y, m - 1, 1)), iso(new Date(y, m, 0))];
    case 'quarter': {
      const q = Math.floor(m / 3) * 3;
      return [iso(new Date(y, q, 1)), iso(new Date(y, q + 3, 0))];
    }
    case 'fy':
      return [iso(new Date(fyStart, 3, 1)), iso(new Date(fyStart + 1, 2, 31))];
    case 'last-fy':
      return [iso(new Date(fyStart - 1, 3, 1)), iso(new Date(fyStart, 2, 31))];
    default:
      return [iso(new Date(y, m, 1)), iso(new Date(y, m + 1, 0))];
  }
}

const PERIODS = [
  ['month', 'This month'],
  ['last-month', 'Last month'],
  ['quarter', 'This quarter'],
  ['fy', 'This financial year'],
  ['last-fy', 'Last financial year'],
] as const;

const STATUSES: [Status, string][] = [
  ['all', 'All'],
  ['paid', 'Paid'],
  ['part', 'Part paid'],
  ['unpaid', 'Unpaid'],
  ['open', 'Not fully paid'],
];

const STATUS_STYLE: Record<BillRow['status'], string> = {
  SETTLED: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30',
  PARTIALLY_PAID: 'bg-amber-500/10 text-amber-400 border-amber-500/30',
  UNPAID: 'bg-rose-500/10 text-rose-400 border-rose-500/30',
};

const Money: React.FC<{ v: number; className?: string }> = ({ v, className = '' }) => (
  <span className={`font-mono whitespace-nowrap ${className}`}>{formatINR(v)}</span>
);

const Card: React.FC<{ label: string; value: number; note?: string; tone?: string }> = ({ label, value, note, tone = 'text-text' }) => (
  <div className="bg-surface border border-border rounded-xl p-3">
    <div className="text-2xs font-bold uppercase tracking-wider text-text-muted">{label}</div>
    <div className={`text-lg font-bold font-mono mt-1 ${tone}`}>{formatINR(value)}</div>
    {note && <div className="text-2xs text-text-muted mt-0.5">{note}</div>}
  </div>
);

export const ReportsPage: React.FC = () => {
  const { selectedCompany } = useAuth();
  // Dashboard links open the report pre-filtered: ?company=&vendor=&from=&to=&status=
  const [sp] = useSearchParams();
  const dateOk = (v: string | null) => !!v && /^\d{4}-\d{2}-\d{2}$/.test(v);
  const [company, setCompany] = useState(sp.get('company') || selectedCompany || '');
  const [vendor, setVendor] = useState(sp.get('vendor') || '');
  const [[from, to], setRange] = useState<[string, string]>(() =>
    dateOk(sp.get('from')) && dateOk(sp.get('to')) ? [sp.get('from')!, sp.get('to')!] : period('month'));
  const [periodKey, setPeriodKey] = useState<string>(dateOk(sp.get('from')) ? 'custom' : 'month');
  const [status, setStatus] = useState<Status>(
    (['all', 'paid', 'part', 'unpaid', 'open'] as Status[]).includes(sp.get('status') as Status) ? (sp.get('status') as Status) : 'all');
  const [view, setView] = useState<View>('bills');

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

  const { data: masters } = useQuery<MastersData>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get<MastersData>('/masters', { params: { company } })).data,
    enabled: !!company,
  });

  const params = useMemo(
    () => ({ company, date_from: from, date_to: to, status, ...(vendor ? { vendor } : {}) }),
    [company, from, to, status, vendor],
  );
  const report = useQuery<Report>({
    queryKey: ['bills-payments-report', params],
    queryFn: async () => (await api.get<Report>('/reports/bills-payments', { params })).data,
    enabled: !!company && !!from && !!to,
    staleTime: 15000,
    retry: false,
  });
  const download = useMutation({
    mutationFn: async (format: 'pdf' | 'xlsx') => {
      const res = await api.get('/reports/bills-payments', { params: { ...params, format }, responseType: 'blob' });
      const cd = String(res.headers['content-disposition'] || '');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(res.data);
      a.download = /filename="([^"]+)"/.exec(cd)?.[1] || `Bills_Payments_${from}_${to}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    },
  });

  const r = report.data;
  const t = r?.totals;
  const one = r && vendor ? r.suppliers.find((s) => s.vendor === vendor) : undefined;

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-text flex items-center gap-2">
          <BarChart3 className="w-5 h-5 text-violet-400" /> Bills &amp; Payments Report
        </h2>
        <p className="text-xs text-text-muted mt-0.5">
          What was billed, what was paid and what is still remaining, for any period, one supplier or all. Read from Tally Prime.
        </p>
      </div>

      {/* Filters */}
      <div className="bg-surface border border-border rounded-xl p-3.5 space-y-3">
        <div className="grid gap-3 md:grid-cols-[1fr_1.4fr_auto] items-center">
          <label className="flex items-center gap-2 text-xs">
            <Building2 className="w-4 h-4 text-primary shrink-0" />
            <span className="font-bold text-text-muted">Company:</span>
            <select value={company} onChange={(e) => { setCompany(e.target.value); setVendor(''); }}
              className="w-full bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-bold text-xs focus:outline-none focus:border-primary">
              {companies.length === 0 && <option value="">No company open in Tally Prime</option>}
              {companies.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-xs">
            <Users className="w-4 h-4 text-primary shrink-0" />
            <span className="font-bold text-text-muted">Supplier:</span>
            <select value={vendor} onChange={(e) => setVendor(e.target.value)} aria-label="Supplier"
              className="w-full bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-bold text-xs focus:outline-none focus:border-primary">
              <option value="">All suppliers</option>
              {(masters?.vendors || []).map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          </label>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => report.refetch()} disabled={report.isFetching || !company}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border text-xs font-bold text-text hover:bg-surface-raised disabled:opacity-50">
              <RefreshCw className={`w-3.5 h-3.5 ${report.isFetching ? 'animate-spin' : ''}`} /> Refresh
            </button>
            <button type="button" onClick={() => download.mutate('pdf')} disabled={!r || download.isPending}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border text-xs font-bold text-text hover:bg-surface-raised disabled:opacity-50">
              <FileText className="w-3.5 h-3.5 text-rose-400" /> PDF
            </button>
            <button type="button" onClick={() => download.mutate('xlsx')} disabled={!r || download.isPending}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border text-xs font-bold text-text hover:bg-surface-raised disabled:opacity-50">
              <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-400" /> Excel
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-bold text-text-muted">Period:</span>
          {PERIODS.map(([k, label]) => (
            <button key={k} type="button" aria-pressed={periodKey === k}
              onClick={() => { setPeriodKey(k); setRange(period(k)); }}
              className={`px-2.5 py-1 rounded-lg border ${periodKey === k ? 'bg-primary/10 text-primary border-primary/40 font-bold' : 'border-border text-text-muted hover:bg-surface-raised'}`}>
              {label}
            </button>
          ))}
          <DateRangePicker startDate={from} endDate={to}
            onChange={(s, e) => { if (s && e) { setPeriodKey('custom'); setRange([s, e]); } }} />
          <span className="text-text-muted">{dmy(from)} to {dmy(to)}</span>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-bold text-text-muted">Bills:</span>
            {STATUSES.map(([k, label]) => (
              <button key={k} type="button" aria-pressed={status === k} onClick={() => setStatus(k)}
                className={`px-2.5 py-1 rounded-lg border ${status === k ? 'bg-primary/10 text-primary border-primary/40 font-bold' : 'border-border text-text-muted hover:bg-surface-raised'}`}>
                {label}
              </button>
            ))}
          </div>
          <div className="flex items-center rounded-lg border border-border overflow-hidden" role="tablist" aria-label="View">
            {([['bills', 'Bills of the period'], ['ledger', 'Ledger view']] as [View, string][]).map(([k, label]) => (
              <button key={k} type="button" role="tab" aria-selected={view === k} onClick={() => setView(k)}
                className={`px-3 py-1 ${view === k ? 'bg-primary text-white font-bold' : 'text-text-muted hover:bg-surface-raised'}`}>
                {label}
              </button>
            ))}
          </div>
        </div>
        <p className="text-2xs text-text-muted">
          {view === 'bills'
            ? 'Bills dated in the period. Paid and remaining are as of today (payments made after the period count too).'
            : 'Like Tally: amount due at the start, bills and payments dated in the period, amount due at the end.'}
        </p>
      </div>

      {report.isFetching && !r && <div className="text-xs text-text-muted p-6 text-center">Reading Tally Prime...</div>}
      {report.isError && !r && (
        <div className="text-xs text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
          {(report.error as any)?.response?.data?.detail || 'Could not read the report from Tally Prime.'}
        </div>
      )}

      {r && t && (
        <>
          {/* Totals */}
          {view === 'bills' ? (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <Card label={`Bills (${t.bills_count})`} value={t.bills_amount} note={`${dmy(r.date_from)} to ${dmy(r.date_to)}`} />
              <Card label="Paid on these bills" value={t.paid_on_bills} tone="text-emerald-400" note={`as of ${dmy(r.as_of)}`} />
              <Card label={`Remaining (${t.unpaid_count} bills)`} value={t.balance_on_bills} tone={t.balance_on_bills > 0.01 ? 'text-rose-400' : 'text-emerald-400'} />
              <Card label="Advance / on-account paid" value={t.advances} note="in the period, not against a bill" />
            </div>
          ) : (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <Card label="Due at start" value={t.opening_due} note={`before ${dmy(r.date_from)}`} />
              <Card label="Billed in period" value={t.billed_in_period} />
              <Card label="Paid in period" value={t.paid_in_period} tone="text-emerald-400" />
              <Card label="Due at end" value={t.closing_due} tone={t.closing_due > 0.01 ? 'text-rose-400' : 'text-emerald-400'} note={`on ${dmy(r.date_to)}${t.closing_due < -0.01 ? ' (paid in advance)' : ''}`} />
            </div>
          )}

          {/* Supplier summary (all suppliers) */}
          {!vendor && (
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-3.5 py-2.5 text-xs font-bold text-text border-b border-border">Summary by supplier ({r.suppliers.length})</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider">
                    {view === 'bills' ? (
                      <tr><th className="text-left p-2">Supplier</th><th className="text-right p-2">Bills</th><th className="text-right p-2">Bill amount</th>
                        <th className="text-right p-2">Paid</th><th className="text-right p-2">Remaining</th><th className="text-right p-2">Oldest unpaid</th><th className="text-right p-2">Advance</th></tr>
                    ) : (
                      <tr><th className="text-left p-2">Supplier</th><th className="text-right p-2">Due at start</th><th className="text-right p-2">Billed</th>
                        <th className="text-right p-2">Paid</th><th className="text-right p-2">Due at end</th></tr>
                    )}
                  </thead>
                  <tbody>
                    {r.suppliers.map((s) => (
                      <tr key={s.vendor} className="border-t border-border hover:bg-surface-raised cursor-pointer" onClick={() => setVendor(s.vendor)}
                        title="Show this supplier's bills">
                        <td className="p-2 font-bold text-primary">{s.vendor}</td>
                        {view === 'bills' ? (
                          <>
                            <td className="p-2 text-right">{s.bills_count}</td>
                            <td className="p-2 text-right"><Money v={s.bills_amount} /></td>
                            <td className="p-2 text-right"><Money v={s.paid_on_bills} className="text-emerald-400" /></td>
                            <td className="p-2 text-right"><Money v={s.balance_on_bills} className={s.balance_on_bills > 0.01 ? 'text-rose-400 font-bold' : ''} /></td>
                            <td className="p-2 text-right">{s.oldest_unpaid_days != null ? `${s.oldest_unpaid_days} days` : '-'}</td>
                            <td className="p-2 text-right">{s.advances ? <Money v={s.advances} /> : '-'}</td>
                          </>
                        ) : (
                          <>
                            <td className="p-2 text-right"><Money v={s.opening_due} /></td>
                            <td className="p-2 text-right"><Money v={s.billed_in_period} /></td>
                            <td className="p-2 text-right"><Money v={s.paid_in_period} className="text-emerald-400" /></td>
                            <td className="p-2 text-right"><Money v={s.closing_due} className={s.closing_due > 0.01 ? 'text-rose-400 font-bold' : ''} /></td>
                          </>
                        )}
                      </tr>
                    ))}
                    {r.suppliers.length === 0 && (
                      <tr><td colSpan={7} className="p-6 text-center text-text-muted">No bills or payments in this period.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* Bills of the period */}
          {view === 'bills' && (
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-3.5 py-2.5 text-xs font-bold text-text border-b border-border flex items-center justify-between">
                <span>Bills in the period ({r.bills.length}){vendor ? ` - ${vendor}` : ''}</span>
                {vendor && <button type="button" onClick={() => setVendor('')} className="text-2xs text-primary font-bold">Show all suppliers</button>}
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider">
                    <tr>
                      <th className="text-left p-2">Bill date</th>
                      {!vendor && <th className="text-left p-2">Supplier</th>}
                      <th className="text-left p-2">Bill no</th><th className="text-left p-2">Tally Vch</th>
                      <th className="text-right p-2">Amount</th><th className="text-right p-2">Paid</th><th className="text-right p-2">Remaining</th>
                      <th className="text-left p-2">Status</th><th className="text-left p-2">Paid on</th>
                    </tr>
                  </thead>
                  <tbody>
                    {r.bills.map((b) => (
                      <tr key={`${b.vendor}|${b.vch_no}|${b.bill_ref}`} className="border-t border-border align-top">
                        <td className="p-2 font-mono whitespace-nowrap">{dmy(b.date)}</td>
                        {!vendor && <td className="p-2">{b.vendor}</td>}
                        <td className="p-2 font-bold">{b.bill_ref}<div className="text-2xs text-text-muted font-normal">{b.item}</div></td>
                        <td className="p-2 font-mono whitespace-nowrap">{b.vch_type} {b.vch_no}</td>
                        <td className="p-2 text-right"><Money v={b.amount} /></td>
                        <td className="p-2 text-right"><Money v={b.paid} className="text-emerald-400" /></td>
                        <td className="p-2 text-right"><Money v={b.balance} className={b.balance > 0.01 ? 'text-rose-400 font-bold' : ''} /></td>
                        <td className="p-2 whitespace-nowrap">
                          <span className={`px-1.5 py-0.5 rounded border text-2xs font-bold ${STATUS_STYLE[b.status]}`}>{b.status_label}</span>
                          {b.balance > 0.01 && b.due_date && (
                            <div className={`text-2xs mt-0.5 ${b.overdue_days ? 'text-rose-400 font-bold' : 'text-text-muted'}`}
                              title={b.due_source === 'tally' ? 'Due date from Tally (credit period)' : 'Bill date + credit days (Settings)'}>
                              {b.overdue_days ? `${b.overdue_days} days late` : `due ${dmy(b.due_date)}`}
                            </div>
                          )}
                        </td>
                        <td className="p-2 text-2xs">
                          {b.payments.length === 0 ? <span className="text-text-muted">-</span> : b.payments.map((p) => (
                            <div key={p.vch_no + p.date} className="whitespace-nowrap">
                              {dmy(p.date)} · Payment {p.vch_no} · <Money v={p.amount} />{p.mode ? ` · ${p.mode}` : ''}{p.ref ? ` · ${p.ref}` : ''}
                            </div>
                          ))}
                        </td>
                      </tr>
                    ))}
                    {r.bills.length === 0 && (
                      <tr><td colSpan={9} className="p-6 text-center text-text-muted">No bills dated in this period{status !== 'all' ? ' with this status' : ''}.</td></tr>
                    )}
                  </tbody>
                  {r.bills.length > 0 && (
                    <tfoot className="border-t-2 border-border font-bold">
                      <tr>
                        <td className="p-2" colSpan={vendor ? 3 : 4}>Total</td>
                        <td className="p-2 text-right"><Money v={t.bills_amount} /></td>
                        <td className="p-2 text-right"><Money v={t.paid_on_bills} /></td>
                        <td className="p-2 text-right"><Money v={t.balance_on_bills} /></td>
                        <td colSpan={2} />
                      </tr>
                    </tfoot>
                  )}
                </table>
              </div>
            </section>
          )}

          {/* Ledger of one supplier */}
          {view === 'ledger' && vendor && (
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-3.5 py-2.5 text-xs font-bold text-text border-b border-border flex items-center justify-between">
                <span>Ledger - {vendor}</span>
                <button type="button" onClick={() => setVendor('')} className="text-2xs text-primary font-bold">Show all suppliers</button>
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider">
                    <tr><th className="text-left p-2">Date</th><th className="text-left p-2">Tally Vch</th><th className="text-left p-2">Bill no / Ref</th>
                      <th className="text-right p-2">Bill</th><th className="text-right p-2">Paid</th><th className="text-right p-2">Due</th></tr>
                  </thead>
                  <tbody>
                    <tr className="border-t border-border text-text-muted">
                      <td className="p-2 font-mono">{dmy(r.date_from)}</td><td className="p-2" colSpan={4}>Due at start</td>
                      <td className="p-2 text-right"><Money v={one?.opening_due ?? 0} /></td>
                    </tr>
                    {(one?.ledger || []).map((e, i) => (
                      <tr key={i} className="border-t border-border">
                        <td className="p-2 font-mono">{dmy(e.date)}</td>
                        <td className="p-2 font-mono whitespace-nowrap">{e.vch_type} {e.vch_no}</td>
                        <td className="p-2">{e.ref}</td>
                        <td className="p-2 text-right">{e.bill ? <Money v={e.bill} /> : ''}</td>
                        <td className="p-2 text-right">{e.paid ? <Money v={e.paid} className="text-emerald-400" /> : ''}</td>
                        <td className="p-2 text-right"><Money v={e.balance} /></td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot className="border-t-2 border-border font-bold">
                    <tr>
                      <td className="p-2 font-mono">{dmy(r.date_to)}</td><td className="p-2" colSpan={2}>Due at end</td>
                      <td className="p-2 text-right"><Money v={one?.billed_in_period ?? 0} /></td>
                      <td className="p-2 text-right"><Money v={one?.paid_in_period ?? 0} /></td>
                      <td className="p-2 text-right"><Money v={one?.closing_due ?? 0} /></td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </section>
          )}

          {r.advances.length > 0 && view === 'bills' && (
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-3.5 py-2.5 text-xs font-bold text-text border-b border-border">Advance / on-account payments in the period ({r.advances.length})</h3>
              <table className="w-full text-xs">
                <tbody>
                  {r.advances.map((a) => (
                    <tr key={a.vendor + a.vch_no} className="border-t border-border">
                      <td className="p-2 font-mono">{dmy(a.date)}</td>
                      {!vendor && <td className="p-2">{a.vendor}</td>}
                      <td className="p-2 font-mono">Payment {a.vch_no}</td>
                      <td className="p-2">{[a.mode, a.ref].filter(Boolean).join(' · ')}</td>
                      <td className="p-2 text-right"><Money v={a.amount} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {r.pending.length > 0 && (
            <section className="bg-amber-500/5 border border-amber-500/30 rounded-xl overflow-hidden">
              <h3 className="px-3.5 py-2.5 text-xs font-bold text-amber-400 border-b border-amber-500/30">
                Saved in TallyFlow, not in Tally yet ({r.pending.length}) - not included in the totals above
              </h3>
              <table className="w-full text-xs">
                <tbody>
                  {r.pending.map((p, i) => (
                    <tr key={i} className="border-t border-amber-500/20">
                      <td className="p-2 font-mono">{dmy(p.date)}</td><td className="p-2">{p.kind}</td><td className="p-2">{p.vendor}</td>
                      <td className="p-2">{p.ref}{p.mode ? ` · ${p.mode}` : ''}</td>
                      <td className="p-2 text-right"><Money v={p.amount} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </>
      )}
    </div>
  );
};
