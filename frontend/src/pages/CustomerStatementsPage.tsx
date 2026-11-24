import React, { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Users } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useCompanies } from '../components/Common/useCompanies';
import { formatINR } from '../utils/formatters';

interface Row {
  invoice_ref: string; date: string; vch_no: string; amount: number; received: number; balance: number;
  status: string; due_date: string; receipts: { vch_no: string; date: string; amount: number; ref: string }[];
}
interface Statement {
  customer: string; invoices: Row[]; advances: { vch_no: string; date: string; amount: number; ref: string }[];
  total_invoiced: number; total_received: number; balance: number;
}

const dmy = (s: string) => (s && s.length >= 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
const STATUS: Record<string, string> = {
  Received: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30',
  'Partly received': 'bg-amber-500/10 text-amber-400 border-amber-500/30',
  'Not received': 'bg-rose-500/10 text-rose-400 border-rose-500/30',
};

export const CustomerStatementsPage: React.FC = () => {
  const { companies, company, setCompany } = useCompanies();
  const { hasPermission } = useAuth();
  const navigate = useNavigate();
  const [sp] = useSearchParams();
  const [customer, setCustomer] = useState(sp.get('customer') || '');

  const { data: masters } = useQuery<{ customers?: string[] }>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get('/masters', { params: { company } })).data,
    enabled: !!company,
  });
  const customers = masters?.customers || [];
  useEffect(() => {
    if (customers.length && !customers.includes(customer)) setCustomer(customers[0]);
  }, [customers, customer]);

  const q = useQuery<Statement>({
    queryKey: ['customer-statement', company, customer],
    queryFn: async () => (await api.get(`/customers/${encodeURIComponent(customer)}/statement`, { params: { company } })).data,
    enabled: !!company && !!customer && customers.includes(customer),
    retry: false,
  });
  const s = q.data;

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-text flex items-center gap-2"><Users className="w-5 h-5 text-blue-400" /> Customer Statements</h2>
        <p className="text-xs text-text-muted mt-0.5">Every invoice of a customer and the money received against it, from Tally.</p>
      </div>

      <div className="bg-surface border border-border rounded-xl p-3.5 flex flex-wrap items-center gap-3 text-xs">
        <select value={company} onChange={(e) => { setCompany(e.target.value); setCustomer(''); }} aria-label="Company"
          className="bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-bold focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          {companies.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select value={customer} onChange={(e) => setCustomer(e.target.value)} aria-label="Customer"
          className="flex-1 min-w-[200px] bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-bold focus:outline-none focus:border-primary">
          {customers.length === 0 && <option value="">No customers (Sundry Debtors) in {company}</option>}
          {customers.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>

      {q.isFetching && !s && <div className="text-xs text-text-muted p-6 text-center">Reading Tally Prime...</div>}
      {q.isError && !s && (
        <div className="text-xs text-rose-400 p-4 border border-rose-500/30 rounded-xl bg-rose-500/5">
          {(q.error as any)?.response?.data?.detail || 'Could not read the statement from Tally Prime.'}
        </div>
      )}

      {s && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="bg-surface border border-border rounded-xl p-4">
              <div className="text-xs font-bold text-text-muted">Invoiced</div>
              <div className="text-2xl font-bold font-mono mt-1">{formatINR(s.total_invoiced)}</div>
            </div>
            <div className="bg-surface border border-border rounded-xl p-4">
              <div className="text-xs font-bold text-text-muted">Received</div>
              <div className="text-2xl font-bold font-mono mt-1 text-emerald-400">{formatINR(s.total_received)}</div>
            </div>
            <div className="bg-surface border border-border rounded-xl p-4">
              <div className="text-xs font-bold text-text-muted">{s.balance >= 0 ? 'Still to receive' : 'Paid in advance'}</div>
              <div className={`text-2xl font-bold font-mono mt-1 ${s.balance > 0.01 ? 'text-rose-400' : 'text-emerald-400'}`}>{formatINR(Math.abs(s.balance))}</div>
            </div>
          </div>

          <section className="bg-surface border border-border rounded-xl overflow-hidden">
            <h3 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Invoices ({s.invoices.length})</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-surface-raised text-text-muted">
                  <tr><th className="text-left p-2.5">Date</th><th className="text-left p-2.5">Invoice no</th><th className="text-right p-2.5">Amount</th>
                    <th className="text-right p-2.5">Received</th><th className="text-right p-2.5">Still to receive</th><th className="text-left p-2.5">Status</th>
                    <th className="text-left p-2.5">Received on</th><th className="p-2.5" /></tr>
                </thead>
                <tbody>
                  {s.invoices.map((r) => (
                    <tr key={r.invoice_ref + r.vch_no} className="border-t border-border align-top">
                      <td className="p-2.5 font-mono">{dmy(r.date)}</td>
                      <td className="p-2.5"><div className="font-bold">{r.invoice_ref}</div><div className="text-2xs text-text-muted">Tally Sales {r.vch_no}</div></td>
                      <td className="p-2.5 text-right font-mono">{formatINR(r.amount)}</td>
                      <td className="p-2.5 text-right font-mono text-emerald-400">{formatINR(r.received)}</td>
                      <td className="p-2.5 text-right font-mono font-bold">{formatINR(r.balance)}</td>
                      <td className="p-2.5 whitespace-nowrap">
                        <span className={`px-2 py-0.5 rounded-full border text-2xs font-bold ${STATUS[r.status] || ''}`}>{r.status}</span>
                        {r.due_date && <div className="text-2xs text-text-muted mt-1">Due {dmy(r.due_date)}</div>}
                      </td>
                      <td className="p-2.5 text-2xs">
                        {r.receipts.length === 0 ? '-' : r.receipts.map((p) => (
                          <div key={p.vch_no + p.date} className="whitespace-nowrap">{dmy(p.date)} · Receipt {p.vch_no} · {formatINR(p.amount)}{p.ref ? ` · ${p.ref}` : ''}</div>
                        ))}
                      </td>
                      <td className="p-2.5 text-right">
                        {r.balance > 0.01 && hasPermission('receive_payment') && (
                          <button type="button" onClick={() => navigate(`/receive-payment?customer=${encodeURIComponent(s.customer)}&invoice=${encodeURIComponent(r.invoice_ref)}`)}
                            className="px-3 py-1 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold">Receive</button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {s.invoices.length === 0 && <tr><td colSpan={8} className="p-6 text-center text-text-muted">No invoices.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>

          {s.advances.length > 0 && (
            <section className="bg-surface border border-border rounded-xl overflow-hidden">
              <h3 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Received without an invoice (advance)</h3>
              <table className="w-full text-xs"><tbody>
                {s.advances.map((a) => (
                  <tr key={a.vch_no + a.date} className="border-t border-border">
                    <td className="p-2.5 font-mono">{dmy(a.date)}</td><td className="p-2.5">Receipt {a.vch_no}</td>
                    <td className="p-2.5">{a.ref}</td><td className="p-2.5 text-right font-mono">{formatINR(a.amount)}</td>
                  </tr>
                ))}
              </tbody></table>
            </section>
          )}
        </>
      )}
    </div>
  );
};
