import React, { useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ChevronRight, Download, Pencil, Search, Trash2, Users } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { downloadError, downloadFile } from '../utils/download';
import { useCompanies } from '../components/Common/useCompanies';
import { formatINR } from '../utils/formatters';
import { dmy } from './ReceivePaymentPage';
import { Pager, pageOf } from '../components/Common/Pager';
import { ConfirmDeleteModal } from '../components/Customers/ConfirmDeleteModal';
import { ReceiptEditModal, type ReceiptValues } from '../components/Customers/ReceiptEditModal';
import { apiError, deleteInvoice, deleteReceipt, editInvoiceUrl, editReceipt } from '../utils/customerChanges';
import { CompanyOptions } from '../components/Common/CompanyOptions';

interface Row {
  invoice_ref: string; date: string; vch_no: string; amount: number; received: number; balance: number;
  status: string; due_date: string; is_opening?: boolean; master_id?: string; can_change?: boolean;
  receipts: ReceiptRow[];
}
interface ReceiptRow {
  vch_no: string; date: string; amount: number; ref: string; type?: string; is_note?: boolean;
  master_id?: string; can_delete?: boolean; can_edit?: boolean; account?: string; mode?: string; instrument_ref?: string; against?: string;
}
interface Statement {
  customer: string; invoices: Row[]; advances: ReceiptRow[];
  total_invoiced: number; total_received: number; balance: number; total_notes?: number; billwise_off?: boolean;
  late?: number; open_invoices?: number; last_received?: string; avg_pay_days?: number | null;
}

interface SummaryRow {
  customer: string; invoiced: number; received: number; notes: number; balance: number; late: number; open_invoices: number; billwise_off?: boolean; last_received?: string; oldest_late_days?: number;
}
interface Summary { customers: SummaryRow[]; totals: { invoiced: number; received: number; notes: number; balance: number; late: number } }

const STATUS: Record<string, string> = {
  Received: 'bg-emerald-500/15 text-emerald-400',
  'Partly received': 'bg-amber-500/15 text-amber-400',
  'Not received': 'bg-rose-500/15 text-rose-400',
};

export const CustomerStatementsPage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { hasPermission } = useAuth();
  const navigate = useNavigate();
  const [sp] = useSearchParams();
  const [customer, setCustomer] = useState(sp.get('customer') || '');  // '' = all customers
  const [find, setFind] = useState('');
  const [exporting, setExporting] = useState(false);
  const { error, success } = useToast();
  const qc = useQueryClient();
  const [delInvoice, setDelInvoice] = useState<Row | null>(null);
  const [delReceipt, setDelReceipt] = useState<ReceiptRow | null>(null);
  const [editRec, setEditRec] = useState<ReceiptRow | null>(null);
  const [busyChange, setBusyChange] = useState(false);
  const [changeError, setChangeError] = useState('');
  const closeChange = () => { setDelInvoice(null); setDelReceipt(null); setEditRec(null); setChangeError(''); };
  const changed = (title: string, message: string) => {
    success(title, message);
    closeChange();
    qc.invalidateQueries({ queryKey: ['customer-statement'] });
    qc.invalidateQueries({ queryKey: ['customer-summary'] });
    qc.invalidateQueries({ queryKey: ['unpaid-invoices'] });
  };
  const run = async (fn: () => Promise<{ message?: string }>, title: string) => {
    setBusyChange(true); setChangeError('');
    try { changed(title, (await fn()).message || 'Done.'); }
    catch (e) { setChangeError(apiError(e, 'Tally did not accept the change.')); }
    finally { setBusyChange(false); }
  };

  const { data: masters } = useQuery<{ customers?: string[] }>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get('/masters', { params: { company } })).data,
    enabled: !!company,
  });
  const customers = masters?.customers || [];
  useEffect(() => {
    if (customer && customers.length && !customers.includes(customer)) setCustomer('');
  }, [customers, customer]);

  const all = useQuery<Summary>({
    queryKey: ['customer-summary', company],
    queryFn: async () => (await api.get('/customers/summary', { params: { company } })).data,
    enabled: !!company && !customer,
    retry: false,
  });
  const shown = useMemo(() => {
    const f = find.trim().toLowerCase();
    return (all.data?.customers || []).filter((r) => !f || r.customer.toLowerCase().includes(f));
  }, [all.data, find]);
  const [custPage, setCustPage] = useState(1);
  const [custSize, setCustSize] = useState(25);
  useEffect(() => { setCustPage(1); }, [find, company, custSize]);
  const exportExcel = async () => {
    setExporting(true);
    try {
      await downloadFile('/customers/statement-export', { company, customer: customer || undefined },
        customer ? `Statement_${customer}.xlsx` : 'Customer_statements.xlsx');
    } catch (e) { error('Download failed', await downloadError(e, 'Could not make the Excel file.')); }
    finally { setExporting(false); }
  };

  const q = useQuery<Statement>({
    queryKey: ['customer-statement', company, customer],
    queryFn: async () => (await api.get(`/customers/${encodeURIComponent(customer)}/statement`, { params: { company } })).data,
    enabled: !!company && !!customer && customers.includes(customer),
    retry: false,
  });
  const s = q.data;
  const receive = (ref: string) =>
    navigate(`/receive-payment?company=${encodeURIComponent(company)}&customer=${encodeURIComponent(customer)}&invoice=${encodeURIComponent(ref)}`);

  const ReceiptActions: React.FC<{ r: ReceiptRow }> = ({ r }) => !hasPermission('receive_payment') ? null : (
    <span className="flex items-center gap-1">
      {r.can_edit && (
        <button type="button" onClick={() => { setChangeError(''); setEditRec(r); }} aria-label={`Edit receipt ${r.vch_no}`} title="Edit this receipt"
          className="p-1.5 rounded text-text-muted hover:text-text hover:bg-surface-raised"><Pencil className="w-3.5 h-3.5" /></button>
      )}
      {r.can_delete && (
        <button type="button" onClick={() => { setChangeError(''); setDelReceipt(r); }} aria-label={`Delete receipt ${r.vch_no}`} title="Delete this receipt"
          className="p-1.5 rounded text-rose-400 hover:bg-rose-500/10"><Trash2 className="w-3.5 h-3.5" /></button>
      )}
    </span>
  );

  return (
    <div className="space-y-5">
      {delInvoice && (
        <ConfirmDeleteModal title={`Delete invoice ${delInvoice.invoice_ref}?`} confirmLabel="Delete invoice" busy={busyChange} error={changeError} onClose={closeChange}
          onConfirm={(reason) => run(() => deleteInvoice(company, customer, delInvoice.invoice_ref, reason), 'Invoice deleted')}>
          {formatINR(delInvoice.amount)} for {customer} will be removed from Tally. Nothing was received against it. Its number is not used again.
        </ConfirmDeleteModal>
      )}
      {delReceipt && (
        <ConfirmDeleteModal title="Delete this receipt?" confirmLabel="Delete receipt" busy={busyChange} error={changeError} onClose={closeChange}
          onConfirm={(reason) => run(() => deleteReceipt(company, customer, delReceipt.master_id || '', reason), 'Receipt deleted')}>
          The receipt of {formatINR(delReceipt.amount)} ({dmy(delReceipt.date)}) is removed from Tally{delReceipt.against ? `, and invoice ${delReceipt.against} is open again` : (s?.invoices.some((i) => i.receipts.some((x) => x.master_id === delReceipt.master_id)) ? ', and the invoice it settled is open again' : '')}.
        </ConfirmDeleteModal>
      )}
      {editRec && (
        <ReceiptEditModal title={`Edit receipt ${editRec.vch_no}`} company={company} customer={customer} against={editRec.against || ''} busy={busyChange} error={changeError}
          initial={{ amount: String(editRec.amount), receipt_date: editRec.date, receipt_mode: editRec.mode || 'Net Banking (NEFT)', bank_account: editRec.account || '', instrument_ref: editRec.instrument_ref || '' }}
          onClose={closeChange}
          onSubmit={(v: ReceiptValues) => run(() => editReceipt(company, customer, editRec.master_id || '', editRec.against || '', v), 'Receipt changed')} />
      )}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-text flex items-center gap-2"><Users className="w-6 h-6 text-blue-400" /> Customer Statement</h2>
          <p className="text-sm text-text-muted mt-1">{customer ? 'Every invoice of a customer and each payment received against it.' : 'What every customer was invoiced, paid and still owes. Click a customer for the details.'}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <select value={company} aria-label="Company" onChange={(e) => { setCompany(e.target.value); setCustomer(''); }}
            className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
            {companies.length === 0 && <option value="">No company open in Tally</option>}
            <CompanyOptions companies={companies} />
          </select>
          <select value={customer} aria-label="Customer" onChange={(e) => setCustomer(e.target.value)}
            className="min-w-[220px] bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
            <option value="">{customers.length ? `All customers (${customers.length})` : 'No customers (Sundry Debtors)'}</option>
            {customers.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <button type="button" onClick={exportExcel} disabled={exporting || !company || customers.length === 0}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-border bg-surface text-sm text-text font-semibold hover:bg-surface-raised disabled:opacity-50">
            <Download className="w-4 h-4" /> {exporting ? 'Making...' : 'Excel'}
          </button>
        </div>
      </div>

      {!customer && (
        <>
          {all.isFetching && !all.data && <div className="text-sm text-text-muted p-8 text-center">Reading Tally Prime...</div>}
          {all.isError && !all.data && (
            <div className="text-sm text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
              {(all.error as any)?.response?.data?.detail || 'Could not read the customers from Tally Prime.'}
            </div>
          )}
          {all.data && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {([['Invoiced', all.data.totals.invoiced, 'text-text'], ['Received', all.data.totals.received, 'text-emerald-400'],
                  ['Still to receive', all.data.totals.balance, all.data.totals.balance > 0.01 ? 'text-rose-400' : 'text-emerald-400'],
                  ['Late', all.data.totals.late, all.data.totals.late > 0.01 ? 'text-rose-400' : 'text-emerald-400']] as [string, number, string][]).map(([label, v, tone]) => (
                  <div key={label} className="bg-surface border border-border rounded-xl p-5">
                    <div className="text-sm font-semibold text-text-muted">{label}</div>
                    <div className={`text-2xl font-bold font-mono mt-1.5 ${tone}`}>{formatINR(v)}</div>
                    {label === 'Late' && <div className="text-xs text-text-muted mt-1">{all.data!.totals.late > 0.01 ? 'Past the due date' : 'Nothing is late'}</div>}
                  </div>
                ))}
              </div>
              <section className="bg-surface border border-border rounded-xl overflow-hidden">
                <div className="p-3 border-b border-border">
                  <div className="relative max-w-sm">
                    <Search className="w-4 h-4 text-text-muted absolute left-3 top-2.5" />
                    <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a customer..." aria-label="Find a customer"
                      className="w-full bg-background border border-border rounded-lg pl-9 pr-3 py-2 text-sm text-text focus:outline-none focus:border-primary" />
                  </div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-surface-raised text-text-muted">
                      <tr>
                        <th className="text-left px-3 py-2.5">Customer</th><th className="text-right px-3 py-2.5">Invoiced</th><th className="text-right px-3 py-2.5">Received</th>
                        <th className="text-right px-3 py-2.5">Credit notes</th><th className="text-right px-3 py-2.5">Still to receive</th><th className="text-right px-3 py-2.5">Late</th>
                        <th className="text-left px-3 py-2.5">Oldest late</th><th className="text-left px-3 py-2.5">Last received</th>
                        <th className="text-right px-3 py-2.5">Open invoices</th><th className="p-2.5" />
                      </tr>
                    </thead>
                    <tbody>
                      {pageOf(shown, custPage, custSize).rows.map((r) => (
                        <tr key={r.customer} onClick={() => setCustomer(r.customer)} className="border-t border-border cursor-pointer hover:bg-surface-raised">
                          <td className="px-3 py-2.5 font-bold">{r.customer}{r.billwise_off && <div className="text-2xs font-normal text-amber-300">bill-wise off</div>}</td>
                          <td className="px-3 py-2.5 text-right font-mono">{formatINR(r.invoiced)}</td>
                          <td className="px-3 py-2.5 text-right font-mono text-emerald-400">{r.received > 0.01 ? formatINR(r.received) : '-'}</td>
                          <td className="px-3 py-2.5 text-right font-mono text-amber-300">{r.notes > 0.01 ? formatINR(r.notes) : '-'}</td>
                          <td className={`px-3 py-2.5 text-right font-mono font-bold ${r.balance > 0.01 ? 'text-rose-400' : r.balance < -0.01 ? 'text-emerald-400' : 'text-text-muted'}`}>
                            {r.balance < -0.01 ? `${formatINR(-r.balance)} advance` : formatINR(r.balance)}</td>
                          <td className="px-3 py-2.5 text-right font-mono text-rose-400">{r.late > 0.01 ? formatINR(r.late) : '-'}</td>
                          <td className="px-3 py-2.5 whitespace-nowrap">{r.oldest_late_days ? <span className="inline-block px-2 py-0.5 rounded-full border text-xs font-bold bg-rose-500/10 text-rose-400 border-rose-500/30">Late {r.oldest_late_days} days</span> : '-'}</td>
                          <td className="px-3 py-2.5 whitespace-nowrap text-text-muted">{r.last_received ? dmy(r.last_received) : '-'}</td>
                          <td className="px-3 py-2.5 text-right">{r.open_invoices || '-'}</td>
                          <td className="px-3 py-2.5 text-right"><ChevronRight className="w-4 h-4 text-text-muted inline" /></td>
                        </tr>
                      ))}
                      {shown.length === 0 && <tr><td colSpan={10} className="p-6 text-center text-text-muted">No customers found.</td></tr>}
                    </tbody>
                  </table>
                </div>
                <Pager total={shown.length} page={pageOf(shown, custPage, custSize).page} size={custSize} onPage={setCustPage} onSize={setCustSize} noun="customers" />
              </section>
            </>
          )}
        </>
      )}

      {customer && (
        <button type="button" onClick={() => setCustomer('')} className="text-sm text-primary font-semibold hover:underline">← All customers</button>
      )}

      {q.isFetching && !s && <div className="text-sm text-text-muted p-8 text-center">Reading Tally Prime...</div>}
      {q.isError && !s && (
        <div className="text-sm text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
          {(q.error as any)?.response?.data?.detail || 'Could not read the statement from Tally Prime.'}
        </div>
      )}

      {s && (
        <>
          {s.billwise_off && (
            <div className="p-4 rounded-xl border border-amber-500/40 bg-amber-500/10 text-sm text-amber-300" role="alert">
              <b>Bill-wise is off for this customer in Tally.</b> Tally keeps no invoice-by-invoice details for this ledger, so the
              invoice-wise amounts below are TallyFlow's best guess (oldest invoice first). The total is correct. To fix: in Tally, alter
              the ledger and set <i>Maintain balances bill-by-bill</i> to Yes.
            </div>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {[
              ['Invoiced', s.total_invoiced, 'text-text'],
              [s.total_notes ? 'Received (money)' : 'Received', s.total_received, 'text-emerald-400'],
              [s.balance >= 0 ? 'Still to receive' : 'Paid in advance', Math.abs(s.balance), s.balance > 0.01 ? 'text-rose-400' : 'text-emerald-400'],
            ].map(([label, v, tone]) => (
              <div key={label as string} className="bg-surface border border-border rounded-xl p-5">
                <div className="text-sm font-semibold text-text-muted">{label}</div>
                <div className={`text-2xl font-bold font-mono mt-1.5 ${tone}`}>{formatINR(v as number)}</div>
                {label === 'Received (money)' && <div className="text-xs text-amber-300 mt-1">+ {formatINR(s.total_notes || 0)} credit notes (returns)</div>}
                {label === 'Received' && s.last_received && <div className="text-xs text-text-muted mt-1">Last received {dmy(s.last_received)}</div>}
              </div>
            ))}
            <div className="bg-surface border border-border rounded-xl p-5">
              <div className="text-sm font-semibold text-text-muted">Late</div>
              <div className={`text-2xl font-bold font-mono mt-1.5 ${(s.late || 0) > 0.01 ? 'text-rose-400' : 'text-emerald-400'}`}>{formatINR(s.late || 0)}</div>
              <div className="text-xs text-text-muted mt-1">
                {s.avg_pay_days != null ? `Usually pays in about ${s.avg_pay_days} day${s.avg_pay_days === 1 ? '' : 's'}` : 'Not enough paid invoices to say how fast they pay'}
              </div>
            </div>
          </div>

          <div className="space-y-3">
            {s.invoices.map((r) => {
              const pct = r.amount > 0 ? Math.min(100, (r.received / r.amount) * 100) : 0;
              return (
                <article key={r.invoice_ref + r.vch_no} className="bg-surface border border-border rounded-xl p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-base font-bold text-text">{r.invoice_ref}</span>
                        <span className={`px-2 py-0.5 rounded-full text-xs font-bold ${STATUS[r.status] || ''}`}>{r.status}</span>
                        {r.is_opening && <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-300">Opening balance</span>}
                      </div>
                      <div className="text-xs text-text-muted mt-1">
                        {r.date ? dmy(r.date) : 'Opening'}{r.is_opening ? ' · from the ledger in Tally' : ` · Tally Sales ${r.vch_no}`}{r.due_date ? ` · due ${dmy(r.due_date)}` : ''}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-mono font-bold text-text">{formatINR(r.amount)}</div>
                      {r.balance > 0.01 && <div className="text-xs text-rose-400 font-semibold">{formatINR(r.balance)} left</div>}
                    </div>
                  </div>
                  <div className="mt-3 h-1.5 rounded-full bg-surface-raised overflow-hidden" aria-hidden="true">
                    <div className="h-full bg-emerald-500 rounded-full" style={{ width: `${pct}%` }} />
                  </div>
                  {r.receipts.length > 0 && (
                    <ol className="mt-3 space-y-1.5 text-sm">
                      {r.receipts.map((p, i) => (
                        <li key={p.vch_no + p.date} className="flex items-center justify-between gap-3">
                          <span className="text-text-muted">{i + 1}. {dmy(p.date)} · {p.type || 'Receipt'} {p.vch_no}{p.is_note ? ' (return, not money)' : ''}{p.ref ? ` · ${p.ref}` : ''}</span>
                          <span className="flex items-center gap-2">
                            <span className={`font-mono ${p.is_note ? 'text-amber-300' : 'text-emerald-400'}`}>{formatINR(p.amount)}</span>
                            <ReceiptActions r={p} />
                          </span>
                        </li>
                      ))}
                    </ol>
                  )}
                  <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
                    {r.can_change && hasPermission('add_invoice') && (
                      <>
                        <button type="button" onClick={() => navigate(editInvoiceUrl(company, customer, r.invoice_ref))} aria-label={`Edit invoice ${r.invoice_ref}`}
                          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-border text-text text-sm font-semibold hover:bg-surface-raised"><Pencil className="w-3.5 h-3.5" /> Edit</button>
                        <button type="button" onClick={() => setDelInvoice(r)} aria-label={`Delete invoice ${r.invoice_ref}`}
                          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-rose-500/40 text-rose-400 text-sm font-semibold hover:bg-rose-500/10"><Trash2 className="w-3.5 h-3.5" /> Delete</button>
                      </>
                    )}
                    {r.balance > 0.01 && hasPermission('receive_payment') && (
                      <button type="button" onClick={() => receive(r.invoice_ref)}
                        className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-bold">
                        Receive payment
                      </button>
                    )}
                  </div>
                  {!r.can_change && r.receipts.length > 0 && !r.is_opening && hasPermission('add_invoice') && (
                    <p className="mt-2 text-xs text-text-muted text-right">To change or delete this invoice, delete the receipts above first.</p>
                  )}
                </article>
              );
            })}
            {s.invoices.length === 0 && (
              <div className="bg-surface border border-border rounded-xl p-8 text-center text-sm text-text-muted">No invoices for this customer.</div>
            )}
          </div>

          {s.advances.length > 0 && (
            <section className="bg-surface border border-border rounded-xl p-5">
              <h3 className="text-sm font-bold text-text mb-3">Received without an invoice (advance)</h3>
              <ul className="space-y-1.5 text-sm">
                {s.advances.map((a) => (
                  <li key={a.vch_no + a.date} className="flex items-center justify-between gap-3">
                    <span className="text-text-muted">{a.date ? dmy(a.date) : 'Opening'} · {a.type || 'Receipt'} {a.vch_no}{a.ref ? ` · ${a.ref}` : ''}</span>
                    <span className="flex items-center gap-2"><span className="font-mono">{formatINR(a.amount)}</span><ReceiptActions r={a} /></span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
};
