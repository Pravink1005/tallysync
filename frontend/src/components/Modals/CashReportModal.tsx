import React, { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { FileSpreadsheet, IndianRupee, X } from 'lucide-react';
import api from '../../services/api';
import { CompanyOptions } from '../Common/CompanyOptions';

interface Row {
  supplier: string;
  date: string;
  date_display: string;
  payments: number;
  total: number;
  vouchers: string[];
  confirmed_by: string[];
}
interface Report {
  company: string;
  date_from: string;
  date_to: string;
  day_limit: number;
  rows: Row[];
  total: number;
}

const pad = (n: number) => String(n).padStart(2, '0');
const isoToday = () => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
const monthStart = () => isoToday().slice(0, 8) + '01';
const inr = (n: number) => `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;

/** For the CA: suppliers paid more than the day limit in cash on one day (s.40A(3)), read from Tally. */
export const CashReportModal: React.FC<{ companies: string[]; defaultCompany?: string; onClose: () => void }> = ({
  companies,
  defaultCompany,
  onClose,
}) => {
  const [company, setCompany] = useState(defaultCompany && defaultCompany !== 'ALL' ? defaultCompany : companies[0] || '');
  const [from, setFrom] = useState(monthStart());
  const [to, setTo] = useState(isoToday());
  const params = { company, date_from: from, date_to: to };

  const load = useMutation({
    mutationFn: async () => (await api.get<Report>('/reports/cash-day', { params })).data,
  });
  const download = useMutation({
    mutationFn: async () => {
      const res = await api.get('/reports/cash-day', { params: { ...params, format: 'xlsx' }, responseType: 'blob' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(res.data);
      a.download = `Cash_above_limit_${company}_${from}_${to}.xlsx`.replace(/\s+/g, '_');
      a.click();
      URL.revokeObjectURL(a.href);
    },
  });
  const report = load.data;

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Cash report">
      <div className="w-full max-w-3xl max-h-[90vh] flex flex-col bg-surface border border-border rounded-lg shadow-xl">
        <div className="flex items-center justify-between px-4 py-3 border-b border-border">
          <h3 className="font-bold text-sm text-text flex items-center gap-2">
            <IndianRupee className="w-4 h-4 text-primary" /> Cash above the day limit (Income Tax s.40A(3))
          </h3>
          <button type="button" data-dialog-close onClick={onClose} className="p-1 text-text-muted hover:text-text" aria-label="Close">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-4 space-y-3 overflow-y-auto">
          <p className="text-2xs text-text-muted">
            Suppliers paid more than the day limit in cash on one day, read from Tally (all cash ledgers, also entries made
            in Tally by hand), with who confirmed the notice in TallyFlow. Give this to your CA before filing.
          </p>
          <div className="flex flex-wrap items-end gap-2 text-xs">
            <label>
              <span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">Company</span>
              <select value={company} onChange={(e) => setCompany(e.target.value)}
                className="bg-background border border-border text-text rounded px-2 py-1.5">
                <CompanyOptions companies={companies} />
              </select>
            </label>
            <label>
              <span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">From</span>
              <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className="bg-background border border-border text-text rounded px-2 py-1.5" />
            </label>
            <label>
              <span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">To</span>
              <input type="date" value={to} onChange={(e) => setTo(e.target.value)} className="bg-background border border-border text-text rounded px-2 py-1.5" />
            </label>
            <button type="button" disabled={!company || load.isPending} onClick={() => load.mutate()}
              className="px-3 py-1.5 rounded bg-primary text-white font-bold hover:bg-primary-hover disabled:opacity-50">
              {load.isPending ? 'Reading Tally...' : 'Show'}
            </button>
            <button type="button" disabled={!company || download.isPending} onClick={() => download.mutate()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-border text-text hover:bg-surface-raised disabled:opacity-50">
              <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-400" /> {download.isPending ? 'Exporting...' : 'Export Excel'}
            </button>
          </div>

          {report && (
            <div className="border border-border rounded-lg overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider">
                  <tr>
                    <th className="text-left px-3 py-2">Date</th>
                    <th className="text-left px-3 py-2">Supplier</th>
                    <th className="text-right px-3 py-2">Cash payments</th>
                    <th className="text-right px-3 py-2">Total cash</th>
                    <th className="text-left px-3 py-2">Notice confirmed by</th>
                  </tr>
                </thead>
                <tbody>
                  {report.rows.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-3 py-6 text-center text-text-muted">
                        No supplier was paid more than {inr(report.day_limit)} in cash on one day in this period.
                      </td>
                    </tr>
                  )}
                  {report.rows.map((r) => (
                    <tr key={r.supplier + r.date} className="border-t border-border">
                      <td className="px-3 py-2 whitespace-nowrap">{r.date_display}</td>
                      <td className="px-3 py-2 font-semibold">{r.supplier}</td>
                      <td className="px-3 py-2 text-right">{r.payments}</td>
                      <td className="px-3 py-2 text-right font-bold text-amber-300">{inr(r.total)}</td>
                      <td className="px-3 py-2">{r.confirmed_by.join(', ') || <span className="text-text-muted">entered in Tally</span>}</td>
                    </tr>
                  ))}
                </tbody>
                {report.rows.length > 0 && (
                  <tfoot>
                    <tr className="border-t border-border font-bold">
                      <td className="px-3 py-2" colSpan={3}>Total</td>
                      <td className="px-3 py-2 text-right">{inr(report.total)}</td>
                      <td />
                    </tr>
                  </tfoot>
                )}
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
