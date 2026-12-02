import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { BarChart3, FileSpreadsheet, FileText } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { formatINR } from '../utils/formatters';
import { ListSearch, Pager, pageOf } from '../components/Common/Pager';
import type { MastersData } from '../types';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { PageHeader } from '../components/Common/PageHeader';

interface PayLine { vch_no: string; date: string; amount: number; ref: string; mode: string; type?: string; is_note?: boolean }
interface BillRow {
  vendor: string; date: string; bill_ref: string; vch_type: string; vch_no: string; item: string;
  amount: number; paid: number; balance: number; status: 'SETTLED' | 'PARTIALLY_PAID' | 'UNPAID';
  status_label: string; payments: PayLine[]; due_date: string; overdue_days: number | null;
}
interface SupplierRow {
  vendor: string; bills_count: number; bills_amount: number; paid_on_bills: number; balance_on_bills: number;
  unpaid_count: number; late_amount: number; late_count: number;
}
interface Report {
  company: string; date_from: string; date_to: string; as_of: string;
  suppliers: SupplierRow[]; bills: BillRow[];
  advances: { vendor: string; date: string; vch_no: string; amount: number; ref: string; mode: string }[];
  pending: { kind: string; vendor: string; date: string; ref: string; amount: number; mode: string }[];
  totals: { bills_count: number; bills_amount: number; paid_on_bills: number; balance_on_bills: number;
    unpaid_count: number; late_amount: number; late_count: number; advances: number };
}
type Show = 'all' | 'paid' | 'part' | 'unpaid' | 'open';

const SHOW: [Show, string][] = [
  ['all', 'All bills'],
  ['open', 'Still to pay (not paid + partly paid)'],
  ['unpaid', 'Not paid'],
  ['part', 'Partly paid'],
  ['paid', 'Fully paid'],
];
const STATUS_STYLE: Record<BillRow['status'], string> = {
  SETTLED: 'bg-success/10 text-success border-success/30',
  PARTIALLY_PAID: 'bg-warn/10 text-warn border-warn/30',
  UNPAID: 'bg-error/10 text-error border-error/30',
};

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
const isDate = (v: string | null) => !!v && /^\d{4}-\d{2}-\d{2}$/.test(v);
const Money: React.FC<{ v: number; className?: string }> = ({ v, className = '' }) => (
  <span className={`font-mono whitespace-nowrap ${className}`}>{formatINR(v)}</span>
);
const field = 'bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text text-xs font-semibold focus:outline-none focus:border-primary';

export const ReportsPage: React.FC = () => {
  const { selectedCompany, setSelectedCompany } = useAuth();
  const [sp] = useSearchParams();
  const today = iso(new Date());
  const monthStart = today.slice(0, 8) + '01';
  const [vendor, setVendor] = useState(sp.get('vendor') || '');
  const [from, setFrom] = useState(isDate(sp.get('from')) ? sp.get('from')! : monthStart);
  const [to, setTo] = useState(isDate(sp.get('to')) ? sp.get('to')! : today);
  const [show, setShow] = useState<Show>((SHOW.map((s) => s[0]) as string[]).includes(sp.get('status') || '') ? (sp.get('status') as Show) : 'all');

  // One company for every tab (a link from the Dashboard can choose it too)
  useEffect(() => {
    const c = sp.get('company');
    if (c && c !== selectedCompany) setSelectedCompany(c);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const company = sp.get('company') && !selectedCompany ? sp.get('company')! : selectedCompany;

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

  const { data: masters } = useQuery<MastersData>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get<MastersData>('/masters', { params: { company } })).data,
    enabled: !!company,
  });

  const badRange = !isDate(from) || !isDate(to) || from > to;
  const params = useMemo(() => ({ company, date_from: from, date_to: to, status: show, ...(vendor ? { vendor } : {}) }),
    [company, from, to, show, vendor]);
  const report = useQuery<Report>({
    queryKey: ['bills-payments-report', params],
    queryFn: async () => (await api.get<Report>('/reports/bills-payments', { params })).data,
    enabled: !!company && !badRange,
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

  const allEntries = useMutation({
    mutationFn: async () => {
      const res = await api.get('/reports/entries-export', { params: { company }, responseType: 'blob' });
      const cd = String(res.headers['content-disposition'] || '');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(res.data);
      a.download = /filename="([^"]+)"/.exec(cd)?.[1] || 'TallyFlow_Entries.xlsx';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    },
  });

  const r = report.data;
  const t = r?.totals;

  // Long lists: search, sort by a column, and pages (the totals above are always for everything)
  const [supQ, setSupQ] = useState('');
  const [supPage, setSupPage] = useState(1);
  const [supSize, setSupSize] = useState(25);
  const [supSort, setSupSort] = useState<{ key: keyof SupplierRow; dir: 1 | -1 }>({ key: 'vendor', dir: 1 });
  const [billQ, setBillQ] = useState('');
  const [billPage, setBillPage] = useState(1);
  const [billSize, setBillSize] = useState(25);
  const [billSort, setBillSort] = useState<{ key: keyof BillRow; dir: 1 | -1 } | null>(null);
  useEffect(() => { setSupPage(1); setBillPage(1); }, [r, vendor, supQ, billQ, supSize, billSize]);
  const cmp = (a: unknown, b: unknown) => (typeof a === 'number' && typeof b === 'number' ? a - b : String(a ?? '').localeCompare(String(b ?? ''), undefined, { sensitivity: 'base' }));
  const suppliers = useMemo(() => {
    const q = supQ.trim().toLowerCase();
    return (r?.suppliers || []).filter((x) => x.bills_count > 0 && (!q || x.vendor.toLowerCase().includes(q)))
      .sort((a, b) => cmp(a[supSort.key], b[supSort.key]) * supSort.dir);
  }, [r, supQ, supSort]);
  const bills = useMemo(() => {
    const q = billQ.trim().toLowerCase();
    const rows = (r?.bills || []).filter((b) => !q || `${b.vendor} ${b.bill_ref} ${b.vch_no} ${b.item || ''}`.toLowerCase().includes(q));
    return billSort ? [...rows].sort((a, b) => cmp(a[billSort.key], b[billSort.key]) * billSort.dir) : rows;
  }, [r, billQ, billSort]);
  const supView = pageOf(suppliers, supPage, supSize);
  const billView = pageOf(bills, billPage, billSize);
  const SortTh = <K extends string>({ label, k, sort, set, right }: { label: string; k: K; sort: { key: K; dir: 1 | -1 } | null; set: (s: { key: K; dir: 1 | -1 }) => void; right?: boolean }) => (
    <th className={`p-2.5 ${right ? 'text-right' : 'text-left'}`} aria-sort={sort?.key === k ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none'}>
      <button type="button" onClick={() => set({ key: k, dir: sort?.key === k && sort.dir === 1 ? -1 : 1 })} className="font-bold hover:text-text">
        {label}{sort?.key === k ? (sort.dir === 1 ? ' ▲' : ' ▼') : ''}
      </button>
    </th>
  );

  return (
    <div className="space-y-4">
      <PageHeader icon={BarChart3} tone="info" title="Bills & Payments Report" subtitle="Bills dated between the two dates: how much was paid and how much is still to pay." />

      {/* Filters: one row */}
      <div className="bg-surface border border-border rounded-xl p-3.5 flex flex-wrap items-end gap-3 text-xs">
        <label className="flex flex-col gap-1 font-bold text-text-muted">Company
          <select value={company} onChange={(e) => { setSelectedCompany(e.target.value); setVendor(''); }} className={`${field} min-w-[150px]`}>
            {companies.length === 0 && <option value="">No company open in Tally</option>}
            <CompanyOptions companies={companies} />
          </select>
        </label>
        <label className="flex flex-col gap-1 font-bold text-text-muted">Supplier
          <select value={vendor} onChange={(e) => setVendor(e.target.value)} className={`${field} min-w-[180px]`}>
            <option value="">All suppliers</option>
            {(masters?.vendors || []).map((v) => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 font-bold text-text-muted">From
          <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} className={field} />
        </label>
        <label className="flex flex-col gap-1 font-bold text-text-muted">To
          <input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} className={field} />
        </label>
        <label className="flex flex-col gap-1 font-bold text-text-muted">Show
          <select value={show} onChange={(e) => setShow(e.target.value as Show)} className={`${field} min-w-[200px]`}>
            {SHOW.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </label>
        <div className="flex gap-2 ml-auto">
          <button type="button" onClick={() => download.mutate('pdf')} disabled={!r || download.isPending}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border font-bold text-text hover:bg-surface-raised disabled:opacity-50">
            <FileText className="w-3.5 h-3.5 text-error" /> PDF
          </button>
          <button type="button" onClick={() => download.mutate('xlsx')} disabled={!r || download.isPending}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border font-bold text-text hover:bg-surface-raised disabled:opacity-50">
            <FileSpreadsheet className="w-3.5 h-3.5 text-success" /> Excel
          </button>
          <button type="button" onClick={() => allEntries.mutate()} disabled={!company || allEntries.isPending}
            title="Every bill, payment, invoice and receipt entered in TallyFlow, one sheet each"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border font-bold text-text hover:bg-surface-raised disabled:opacity-50">
            <FileSpreadsheet className="w-3.5 h-3.5 text-success" /> All entries
          </button>
        </div>
      </div>

      {badRange && <div className="text-xs text-error">Choose a From date that is on or before the To date.</div>}
      {report.isFetching && !r && <div className="text-xs text-text-muted p-6 text-center">Reading Tally Prime...</div>}
      {report.isError && !r && (
        <div className="text-xs text-error p-4 border border-error/30 rounded-xl bg-error/5">
          {(report.error as any)?.response?.data?.detail || 'Could not read the report from Tally Prime.'}
        </div>
      )}

      {r && t && !badRange && (
        <>
          {/* Three numbers */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="bg-surface border border-border rounded-xl p-4">
              <div className="text-xs font-bold text-text-muted">Bills</div>
              <div className="text-2xl font-bold font-mono mt-1 text-text">{formatINR(t.bills_amount)}</div>
              <div className="text-xs text-text-muted mt-0.5">{t.bills_count} bill{t.bills_count === 1 ? '' : 's'} from {dmy(r.date_from)} to {dmy(r.date_to)}</div>
            </div>
            <div className="bg-surface border border-border rounded-xl p-4">
              <div className="text-xs font-bold text-text-muted">Paid</div>
              <div className="text-2xl font-bold font-mono mt-1 text-success">{formatINR(t.paid_on_bills)}</div>
              <div className="text-xs text-text-muted mt-0.5">on these bills, up to today</div>
            </div>
            <div className="bg-surface border border-border rounded-xl p-4">
              <div className="text-xs font-bold text-text-muted">Still to pay</div>
              <div className={`text-2xl font-bold font-mono mt-1 ${t.balance_on_bills > 0.01 ? 'text-error' : 'text-success'}`}>{formatINR(t.balance_on_bills)}</div>
              <div className="text-xs text-text-muted mt-0.5">
                {t.unpaid_count ? `${t.unpaid_count} bill${t.unpaid_count === 1 ? '' : 's'}` : 'Nothing left to pay'}
                {t.late_amount > 0.01 && <span className="text-error font-bold"> · {formatINR(t.late_amount)} is late</span>}
              </div>
            </div>
          </div>

          {/* By supplier (all suppliers) */}
          {!vendor && r.suppliers.length > 0 && (
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <div className="px-4 py-2.5 border-b border-border flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-bold text-text">By supplier ({suppliers.length}{supQ ? ` of ${r.suppliers.filter((x) => x.bills_count > 0).length}` : ''})</h3>
                <ListSearch value={supQ} onChange={setSupQ} placeholder="Search supplier..." label="Search suppliers" />
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-surface-raised text-text-muted">
                    <tr>
                      <SortTh label="Supplier" k="vendor" sort={supSort} set={setSupSort} />
                      <SortTh label="Bills" k="bills_count" sort={supSort} set={setSupSort} right />
                      <SortTh label="Bill amount" k="bills_amount" sort={supSort} set={setSupSort} right />
                      <SortTh label="Paid" k="paid_on_bills" sort={supSort} set={setSupSort} right />
                      <SortTh label="Still to pay" k="balance_on_bills" sort={supSort} set={setSupSort} right />
                      <SortTh label="Late" k="late_amount" sort={supSort} set={setSupSort} right />
                    </tr>
                  </thead>
                  <tbody>
                    {supView.rows.map((s) => (
                      <tr key={s.vendor} onClick={() => setVendor(s.vendor)} title="Show this supplier's bills"
                        className="border-t border-border hover:bg-surface-raised cursor-pointer">
                        <td className="p-2.5 font-bold text-primary">{s.vendor}</td>
                        <td className="p-2.5 text-right">{s.bills_count}</td>
                        <td className="p-2.5 text-right"><Money v={s.bills_amount} /></td>
                        <td className="p-2.5 text-right"><Money v={s.paid_on_bills} className="text-success" /></td>
                        <td className="p-2.5 text-right"><Money v={s.balance_on_bills} className={s.balance_on_bills > 0.01 ? 'text-error font-bold' : ''} /></td>
                        <td className="p-2.5 text-right">{s.late_amount > 0.01 ? <Money v={s.late_amount} className="text-error" /> : '-'}</td>
                      </tr>
                    ))}
                    {suppliers.length === 0 && <tr><td colSpan={6} className="p-5 text-center text-text-muted">No supplier matches "{supQ}".</td></tr>}
                  </tbody>
                </table>
              </div>
              <Pager total={suppliers.length} page={supView.page} size={supSize} onPage={setSupPage} onSize={setSupSize} noun="suppliers" />
            </section>
          )}

          {/* Bills */}
          <section className="bg-surface border border-border rounded-xl overflow-hidden">
            <div className="px-4 py-2.5 border-b border-border flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-text">Bills{vendor ? ` - ${vendor}` : ''} ({bills.length}{billQ ? ` of ${r.bills.length}` : ''})</h3>
              <div className="flex items-center gap-3">
                {vendor && <button type="button" onClick={() => setVendor('')} className="text-xs text-primary font-bold">All suppliers</button>}
                <ListSearch value={billQ} onChange={setBillQ} placeholder="Search supplier, bill no or item..." label="Search bills" />
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-surface-raised text-text-muted">
                  <tr>
                    <SortTh label="Bill date" k="date" sort={billSort} set={setBillSort} />
                    {!vendor && <SortTh label="Supplier" k="vendor" sort={billSort} set={setBillSort} />}
                    <SortTh label="Bill no" k="bill_ref" sort={billSort} set={setBillSort} />
                    <SortTh label="Amount" k="amount" sort={billSort} set={setBillSort} right /><SortTh label="Paid" k="paid" sort={billSort} set={setBillSort} right /><SortTh label="Still to pay" k="balance" sort={billSort} set={setBillSort} right />
                    <th className="text-left p-2.5">Status</th><th className="text-left p-2.5">How it was paid</th>
                  </tr>
                </thead>
                <tbody>
                  {billView.rows.map((b) => (
                    <tr key={`${b.vendor}|${b.vch_no}|${b.bill_ref}`} className="border-t border-border align-top">
                      <td className="p-2.5 font-mono whitespace-nowrap">{dmy(b.date)}</td>
                      {!vendor && <td className="p-2.5">{b.vendor}</td>}
                      <td className="p-2.5">
                        <div className="font-bold">{b.bill_ref}</div>
                        <div className="text-2xs text-text-muted">Tally {b.vch_type} {b.vch_no}</div>
                      </td>
                      <td className="p-2.5 text-right"><Money v={b.amount} /></td>
                      <td className="p-2.5 text-right"><Money v={b.paid} className="text-success" /></td>
                      <td className="p-2.5 text-right"><Money v={b.balance} className={b.balance > 0.01 ? 'text-error font-bold' : ''} /></td>
                      <td className="p-2.5 whitespace-nowrap">
                        <span className={`px-2 py-0.5 rounded-full border text-2xs font-bold ${STATUS_STYLE[b.status]}`}>{b.status_label}</span>
                        {b.balance > 0.01 && b.due_date && (
                          <div className={`text-2xs mt-1 ${b.overdue_days ? 'text-error font-bold' : 'text-text-muted'}`}>
                            {b.overdue_days ? `Late by ${b.overdue_days} days` : `Due ${dmy(b.due_date)}`}
                          </div>
                        )}
                      </td>
                      <td className="p-2.5 text-2xs">
                        {b.payments.length === 0 ? <span className="text-text-muted">-</span> : b.payments.map((p) => (
                          <div key={p.vch_no + p.date} className={`whitespace-nowrap ${p.is_note ? 'text-warn' : ''}`}>
                            {dmy(p.date)} · {p.is_note ? `${p.type} (return) · ` : ''}<Money v={p.amount} />{p.mode ? ` · ${p.mode}` : ''}{p.ref ? ` · ${p.ref}` : ''}
                          </div>
                        ))}
                      </td>
                    </tr>
                  ))}
                  {bills.length === 0 && (
                    <tr><td colSpan={8} className="p-6 text-center text-text-muted">{billQ ? `No bill matches "${billQ}".` : 'No bills between these dates.'}</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            <Pager total={bills.length} page={billView.page} size={billSize} onPage={setBillPage} onSize={setBillSize} noun="bills" />
          </section>

          {r.advances.length > 0 && (
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Payments not against a bill (advance) ({r.advances.length})</h3>
              <table className="w-full text-xs">
                <tbody>
                  {r.advances.map((a) => (
                    <tr key={a.vendor + a.vch_no} className="border-t border-border">
                      <td className="p-2.5 font-mono">{dmy(a.date)}</td>
                      {!vendor && <td className="p-2.5">{a.vendor}</td>}
                      <td className="p-2.5">{[a.mode, a.ref].filter(Boolean).join(' · ')}</td>
                      <td className="p-2.5 text-right"><Money v={a.amount} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {r.pending.length > 0 && (
            <section className="bg-warn/5 border border-warn/30 rounded-xl overflow-hidden">
              <h3 className="px-4 py-2.5 text-sm font-bold text-warn border-b border-warn/30">
                Saved while Tally was offline, not in Tally yet ({r.pending.length}) - not in the totals
              </h3>
              <table className="w-full text-xs">
                <tbody>
                  {r.pending.map((p, i) => (
                    <tr key={i} className="border-t border-warn/20">
                      <td className="p-2.5 font-mono">{dmy(p.date)}</td><td className="p-2.5">{p.kind}</td><td className="p-2.5">{p.vendor}</td>
                      <td className="p-2.5">{p.ref}</td><td className="p-2.5 text-right"><Money v={p.amount} /></td>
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
