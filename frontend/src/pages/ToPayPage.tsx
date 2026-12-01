import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { Download, Edit2, IndianRupee, Landmark, Trash2, WifiOff } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { downloadError, downloadFile } from '../utils/download';
import { useCompanies } from '../components/Common/useCompanies';
import { formatINR } from '../utils/formatters';
import type { BillItem } from '../types';
import { BillAttachments } from '../components/Attachments/BillAttachments';
import { BillDeleteModal, BillEditModal } from '../components/Bills/BillChangeModals';
import { ListSearch, Pager, pageOf } from '../components/Common/Pager';
import { CompanyOptions } from '../components/Common/CompanyOptions';

interface Item {
  id: string; kind: 'bill' | 'tds'; party: string; what: string; ref: string; date: string; due_date: string;
  days_to_due: number | null; overdue_days: number | null; status: 'late' | 'week' | 'later' | 'paid'; amount: number; pending: boolean; paid?: boolean;
  bill?: BillItem;
}
interface Report {
  company: string; today: string; as_of: string | null; items: Item[];
  totals: { total: number; late: number; week: number; later: number; suppliers: number; government: number; count: number; late_count: number };
}
type Kind = 'suppliers' | 'government';
type Due = '' | 'late' | 'week';

const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s || '-');
const STATUS: Record<Item['status'], { text: (i: Item) => string; cls: string }> = {
  late: { text: (i) => `Late ${i.overdue_days} day${i.overdue_days === 1 ? '' : 's'}`, cls: 'bg-rose-500/10 text-rose-400 border-rose-500/30' },
  week: { text: (i) => (i.days_to_due === 0 ? 'Today' : `In ${i.days_to_due} day${i.days_to_due === 1 ? '' : 's'}`), cls: 'bg-amber-500/10 text-amber-400 border-amber-500/30' },
  later: { text: () => 'Later', cls: 'bg-surface-raised text-text-muted border-border' },
  paid: { text: () => 'Paid', cls: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30' },
};

export const ToPayPage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { hasPermission } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [find, setFind] = useState('');
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);
  const [sort, setSort] = useState(() => { try { return localStorage.getItem('tf_to_pay_sort') || 'due'; } catch { return 'due'; } });
  const [editBill, setEditBill] = useState<BillItem | null>(null);
  const [deleteBill, setDeleteBill] = useState<BillItem | null>(null);
  const { error } = useToast();
  const canGov = hasPermission('reports');                       // the government TDS rows are for people who may see Reports
  const [kindChoice, setKind] = useState<Kind>('suppliers');
  const kind: Kind = canGov ? kindChoice : 'suppliers';
  const [due, setDue] = useState<Due>('');
  const [busy, setBusy] = useState(false);
  const params = { company, kind, due: due || undefined };

  const q = useQuery<Report>({
    queryKey: ['unpaid_bills', 'to-pay', company, kind, due],   // starts with 'unpaid_bills' so saving or paying a bill refreshes it
    queryFn: async () => (await api.get('/reports/to-pay', { params })).data,
    enabled: !!company,
    retry: false,
  });
  const d = q.data;
  useEffect(() => { setPage(1); }, [find, sort, kind, due, company, size]);
  const rows = useMemo(() => {
    const f = find.trim().toLowerCase();
    const list = (d?.items || []).filter((i) => !f || `${i.party} ${i.what} ${i.ref} ${i.bill?.item || ''}`.toLowerCase().includes(f));
    const by: Record<string, (a: Item, b: Item) => number> = {
      amount_high: (a, b) => b.amount - a.amount,
      amount_low: (a, b) => a.amount - b.amount,
      name: (a, b) => a.party.localeCompare(b.party, undefined, { sensitivity: 'base' }),
      date_new: (a, b) => (b.date || '').localeCompare(a.date || ''),
      date_old: (a, b) => (a.date || '').localeCompare(b.date || ''),
    };
    return by[sort] ? [...list].sort(by[sort]) : list;   // 'due' keeps the server's order: soonest due first
  }, [d, find, sort]);
  const view = pageOf(rows, page, size);
  const refreshBills = () => { setEditBill(null); setDeleteBill(null); qc.invalidateQueries({ queryKey: ['unpaid_bills'] }); };

  const tick = useMutation({
    mutationFn: async (v: { month: string; paid: boolean }) => (await api.put('/reports/to-pay/tds-paid', { company, ...v })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['unpaid_bills'] }),
    onError: (e: any) => error('Could not save', e?.response?.data?.detail || 'Try again.'),
  });
  const exportExcel = async () => {
    setBusy(true);
    try { await downloadFile('/reports/to-pay', { ...params, format: 'xlsx' }, 'What_to_pay.xlsx'); }
    catch (e) { error('Download failed', await downloadError(e, 'Could not make the Excel file.')); }
    finally { setBusy(false); }
  };
  const payNow = (i: Item) =>
    navigate(`/pay-bill?company=${encodeURIComponent(company)}&vendor=${encodeURIComponent(i.party)}&ref=${encodeURIComponent(i.ref)}&amount=${i.amount}`);

  const Tile: React.FC<{ label: string; value: number; sub: string; tone?: string }> = ({ label, value, sub, tone = 'text-text' }) => (
    <div className="bg-surface border border-border rounded-xl p-5">
      <div className="text-sm font-semibold text-text-muted">{label}</div>
      <div className={`text-2xl font-bold font-mono mt-1.5 ${tone}`}>{formatINR(value)}</div>
      <div className="text-sm text-text-muted mt-1">{sub}</div>
    </div>
  );

  return (
    <div className="space-y-5">
      {editBill && <BillEditModal bill={editBill} company={company} onClose={() => setEditBill(null)} onDone={refreshBills} />}
      {deleteBill && <BillDeleteModal bill={deleteBill} company={company} onClose={() => setDeleteBill(null)} onDone={refreshBills} />}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-text flex items-center gap-2"><Landmark className="w-6 h-6 text-primary" /> What to Pay</h2>
          <p className="text-sm text-text-muted mt-1">Two things to pay: the supplier bills still unpaid, and the TDS you deducted that is still to be paid to the government.</p>
        </div>
        <select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
          className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          <CompanyOptions companies={companies} />
        </select>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-sm">
        <div className="flex rounded-lg border border-border overflow-hidden" role="group" aria-label="Pay to">
          {([['suppliers', 'Unpaid bills'], ['government', 'Government TDS']] as [Kind, string][]).filter(([k]) => k === 'suppliers' || canGov).map(([k, t]) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}
              className={`px-4 py-2.5 font-semibold ${kind === k ? 'bg-primary text-white' : 'bg-surface text-text-muted hover:text-text'}`}>{t}</button>
          ))}
        </div>
        <div className="flex rounded-lg border border-border overflow-hidden" role="group" aria-label="Due">
          {([['', 'Any date'], ['late', 'Late'], ['week', 'Due this week']] as [Due, string][]).map(([k, t]) => (
            <button key={k || 'any'} type="button" aria-pressed={due === k} onClick={() => setDue(k)}
              className={`px-4 py-2.5 font-semibold ${due === k ? (k === 'late' ? 'bg-rose-500 text-white' : 'bg-primary text-white') : 'bg-surface text-text-muted hover:text-text'}`}>{t}</button>
          ))}
        </div>
        <ListSearch value={find} onChange={setFind} placeholder="Search supplier or bill no..." label="Search" />
        <select value={sort} aria-label="Sort" onChange={(e) => { setSort(e.target.value); try { localStorage.setItem('tf_to_pay_sort', e.target.value); } catch { /* ok */ } }}
          className="bg-surface border border-border rounded-lg px-3 py-2.5 text-text font-semibold focus:outline-none focus:border-primary">
          <option value="due">Soonest due first</option>
          <option value="amount_high">Amount: high to low</option>
          <option value="amount_low">Amount: low to high</option>
          <option value="name">Name A-Z</option>
          <option value="date_new">Newest bill first</option>
          <option value="date_old">Oldest bill first</option>
        </select>
        <button type="button" onClick={exportExcel} disabled={busy || !d || d.items.length === 0}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg border border-border bg-surface text-text font-semibold hover:bg-surface-raised disabled:opacity-50">
          <Download className="w-4 h-4" /> {busy ? 'Making...' : 'Excel'}
        </button>
      </div>

      {d?.as_of && (
        <div className="flex items-center gap-2 text-xs text-amber-300 p-3 rounded-lg border border-amber-500/30 bg-amber-500/5">
          <WifiOff className="w-4 h-4" /> Tally Prime is offline: supplier bills are the last copy read ({d.as_of}), plus bills waiting in Pending.
        </div>
      )}
      {q.isFetching && !d && <div className="text-xs text-text-muted p-6 text-center">Reading Tally Prime...</div>}
      {q.isError && !d && (
        <div className="text-xs text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
          {(q.error as any)?.response?.data?.detail || 'Could not work out what to pay.'}
        </div>
      )}

      {d && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <Tile label={kind === 'government' ? 'TDS to pay the government' : 'Unpaid to suppliers'} value={d.totals.total} sub={`${d.totals.count} ${kind === 'government' ? (d.totals.count === 1 ? 'month' : 'months') : (d.totals.count === 1 ? 'bill' : 'bills')}`} />
            <Tile label="Late" value={d.totals.late} sub={d.totals.late_count ? `${d.totals.late_count} past the due date` : 'Nothing is late'} tone={d.totals.late > 0.01 ? 'text-rose-400' : 'text-emerald-400'} />
            <Tile label="Due this week" value={d.totals.week} sub="Today and the next 6 days" tone={d.totals.week > 0.01 ? 'text-amber-400' : 'text-text'} />
            <Tile label="Later" value={d.totals.later} sub="Not due yet" />
          </div>

          <section className="bg-surface border border-border rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-surface-raised text-text-muted">
                  <tr>
                    <th className="text-left px-4 py-3">Due</th><th className="text-left px-4 py-3">Pay to</th><th className="text-left px-4 py-3">For</th>
                    <th className="text-left px-4 py-3">Status</th><th className="text-right px-4 py-3">Amount</th><th className="px-4 py-3" />
                  </tr>
                </thead>
                <tbody>
                  {view.rows.map((i) => (
                    <tr key={i.id} className={`border-t border-border ${i.status === 'paid' ? 'opacity-60' : ''}`}>
                      <td className="px-4 py-3 font-mono whitespace-nowrap">{dmy(i.due_date)}</td>
                      <td className="px-4 py-3 font-bold">{i.party}</td>
                      <td className="px-4 py-3">{i.what}
                        {i.bill && <div className="text-2xs text-text-muted">{i.bill.item || 'Goods/Services'}{i.bill.partially_paid ? ` · part paid, bill was ${formatINR(i.bill.original_amount ?? i.bill.amount)}` : ''}
                          {i.bill.tds_outcome === 'DEDUCTED' ? ` · TDS ${formatINR(i.bill.tds_amount || 0)} deducted` : ''}</div>}
                        {i.pending && <div className="text-2xs text-amber-300">Waiting in Pending</div>}
                        {i.kind === 'tds' && <div className="text-2xs text-text-muted">Usual due date. Confirm with your CA.</div>}</td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        <span className={`inline-block px-2 py-0.5 rounded-full border text-xs font-bold ${STATUS[i.status].cls}`}>{STATUS[i.status].text(i)}</span>
                      </td>
                      <td className="px-4 py-3 text-right font-mono font-bold">{formatINR(i.amount)}</td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        {i.kind === 'bill' && i.bill && (
                          <span className="inline-flex items-center gap-1.5">
                            {!i.pending && hasPermission('pay_bill') && (
                              <button type="button" onClick={() => payNow(i)} title="Pay this bill now"
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary hover:bg-primary-hover text-white text-xs font-bold"><IndianRupee className="w-3 h-3" /> Pay now</button>
                            )}
                            {i.pending && <Link to="/pending" className="text-2xs text-amber-300 underline whitespace-nowrap">Edit in Pending</Link>}
                            <BillAttachments company={company} billRef={i.bill.ref} vendor={i.bill.vendor} allowAdd={hasPermission('add_bill')} />
                            {hasPermission('add_bill') && !i.pending && (
                              <>
                                <button type="button" onClick={() => setEditBill(i.bill!)} aria-label={`Edit bill ${i.ref}`} title="Edit this bill"
                                  className="p-1.5 rounded text-text-muted hover:text-primary hover:bg-surface-raised"><Edit2 className="w-3.5 h-3.5" /></button>
                                <button type="button" onClick={() => setDeleteBill(i.bill!)} aria-label={`Delete bill ${i.ref}`} title="Delete this bill"
                                  className="p-1.5 rounded text-text-muted hover:text-error hover:bg-surface-raised"><Trash2 className="w-3.5 h-3.5" /></button>
                              </>
                            )}
                          </span>
                        )}
                        {i.kind === 'tds' && (
                          <button type="button" disabled={tick.isPending} onClick={() => tick.mutate({ month: i.ref, paid: !i.paid })}
                            className="px-3.5 py-1.5 rounded-lg border border-border text-text text-xs font-bold hover:bg-surface-raised disabled:opacity-50">
                            {i.paid ? 'Mark not paid' : 'Mark as paid'}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr><td colSpan={6} className="p-6 text-center text-text-muted">{find ? `Nothing matches "${find}".` : due ? 'Nothing here.' : kind === 'government' ? 'No TDS to pay.' : 'No unpaid bills.'}</td></tr>
                  )}
                </tbody>
                {d.items.length > 0 && (
                  <tfoot>
                    <tr className="border-t border-border bg-surface-raised font-bold">
                      <td className="px-4 py-3" colSpan={4}>{kind === 'government' ? 'Total TDS to pay' : 'Total unpaid'}</td>
                      <td className="px-4 py-3 text-right font-mono">{formatINR(d.totals.total)}</td><td />
                    </tr>
                  </tfoot>
                )}
              </table>
            </div>
            <Pager total={rows.length} page={view.page} size={size} onPage={setPage} onSize={setSize} noun="items" />
          </section>
          <p className="text-xs text-text-muted">
            Not included yet: GST payable, salary, rent and bank balance. Those are not read from Tally. TDS counts only what TallyFlow recorded; tick a month once the challan is paid.
          </p>
        </>
      )}
    </div>
  );
};
