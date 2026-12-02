import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Download } from 'lucide-react';
import { api } from '../services/api';
import { useToast } from '../context/ToastContext';
import { useCompanies } from '../components/Common/useCompanies';
import { StatCard } from '../components/Common/StatCard';
import { Pager, pageOf } from '../components/Common/Pager';
import { downloadError, downloadFile } from '../utils/download';
import { formatINR } from '../utils/formatters';

interface Row {
  supplier: string; pan: string; pan_ok: boolean; section: string; nature: string; bill_no: string; date: string; amount: number; tds_on: number;
  rate: number; tds: number; tds_due: string; challan_no: string | null; challan_date: string | null; bank: string | null; paid: boolean; problems: string[];
}
export interface TdsReturn {
  company: string; fy: string; quarter: number; label: string; date_from: string; date_to: string; due_date: string;
  rows: Row[]; challans: { challan_no: string; date: string | null; bank: string | null; tds: number; bills: number; sections: string[]; suppliers: string[] }[];
  suppliers: { supplier: string; pan: string; bills: number; amount: number; tds: number; paid: number; challans: string[]; sections: string[] }[];
  checks: { kind: string; text: string }[]; pending: number;
  totals: { bills: number; suppliers: number; amount: number; tds: number; paid: number; unpaid: number; challans: number }; ready: boolean;
}

const dmy = (s?: string | null) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s || '');

/** Tax year and quarter of a date: April to March, Q1 = Apr-Jun. */
export function quarterOf(d = new Date()): { fy: string; q: number } {
  const y = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1;
  return { fy: `${y}-${String(y + 1).slice(2)}`, q: [4, 4, 4, 1, 1, 1, 2, 2, 2, 3, 3, 3][d.getMonth()] };
}

/** The quarterly TDS return data: one row per bill, the challans, the certificate details per supplier, and what to fix first. */
export const TdsReturnPage: React.FC = () => {
  const { error } = useToast();
  const { company } = useCompanies();
  const now = quarterOf();
  const [fy, setFy] = useState(now.fy);
  const [q, setQ] = useState(now.q);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);
  const [busy, setBusy] = useState(false);
  const start = Number(now.fy.slice(0, 4));
  const years = [0, 1, 2].map((k) => `${start - k}-${String(start - k + 1).slice(2)}`);

  const r = useQuery<TdsReturn>({
    queryKey: ['tds-return', company, fy, q],
    queryFn: async () => (await api.get('/reports/tds-return', { params: { company, fy, quarter: q } })).data,
    enabled: !!company, retry: false,
  });
  const d = r.data;
  const view = pageOf(d?.rows || [], page, size);
  const exportExcel = async () => {
    setBusy(true);
    try { await downloadFile('/reports/tds-return', { company, fy, quarter: q, format: 'xlsx' }, 'TDS_return.xlsx'); }
    catch (e) { error('Download failed', await downloadError(e, 'Could not make the Excel file.')); }
    finally { setBusy(false); }
  };
  const th = 'px-3 py-2.5 font-semibold', td = 'px-3 py-2';

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-bold text-text">Quarterly TDS return</h2>
        <p className="text-sm text-text-muted">Everything the return needs for TDS on payments other than salary (Form 26Q under the old Act): each bill with TDS, the challan that paid it, and the details for each supplier's TDS certificate. Give the Excel to your CA or the return software.</p>
      </div>
      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="flex flex-col gap-1 text-xs font-bold text-text-muted">Tax year
          <select aria-label="Tax year" value={fy} onChange={(e) => { setFy(e.target.value); setPage(1); }} className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text">
            {years.map((y) => <option key={y} value={y}>{y}</option>)}
          </select></label>
        <div className="flex rounded-lg border border-border overflow-hidden" role="group" aria-label="Quarter">
          {[[1, 'Q1 Apr-Jun'], [2, 'Q2 Jul-Sep'], [3, 'Q3 Oct-Dec'], [4, 'Q4 Jan-Mar']].map(([k, t]) => (
            <button key={k} type="button" aria-pressed={q === k} onClick={() => { setQ(k as number); setPage(1); }}
              className={`px-4 py-2.5 font-semibold ${q === k ? 'bg-primary text-white' : 'bg-surface text-text-muted hover:text-text'}`}>{t}</button>))}
        </div>
        <button type="button" onClick={exportExcel} disabled={busy || !d || d.rows.length === 0}
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg border border-border bg-surface font-semibold text-text hover:bg-surface-raised disabled:opacity-50">
          <Download className="w-4 h-4" /> {busy ? 'Making...' : 'Excel for the return'}</button>
      </div>

      {r.isError && <div className="text-sm text-error p-4 border border-error/30 rounded-xl bg-error/5">{(r.error as any)?.response?.data?.detail || 'Could not make the return data.'}</div>}
      {d && (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
            <StatCard label="Bills with TDS" value={d.totals.bills} sub={`${d.totals.suppliers} supplier${d.totals.suppliers === 1 ? '' : 's'} · ${dmy(d.date_from)} to ${dmy(d.date_to)}`} />
            <StatCard label="TDS deducted" value={formatINR(d.totals.tds)} sub={`on ${formatINR(d.totals.amount)}`} />
            <StatCard label="TDS paid" value={formatINR(d.totals.paid)} tone="success" sub={`${d.totals.challans} challan${d.totals.challans === 1 ? '' : 's'}`} />
            <StatCard label="Not paid yet" value={formatINR(d.totals.unpaid)} tone={d.totals.unpaid > 0.004 ? 'error' : 'success'} sub={`Return due ${dmy(d.due_date)} (usual date)`} />
          </div>

          {d.rows.length > 0 && d.ready && (
            <div className="flex items-center gap-2 rounded-xl border border-success/40 bg-success/10 p-3 text-sm font-semibold text-text" role="status">
              <CheckCircle2 className="w-4 h-4 text-success" /> Ready to file: every bill has a PAN and its TDS is paid with a challan number.</div>)}
          {d.checks.length > 0 && (
            <section className="rounded-xl border border-warn/40 bg-warn/10 p-4 text-sm" aria-label="Fix before filing">
              <div className="flex items-center gap-2 font-bold text-text mb-1.5"><AlertTriangle className="w-4 h-4 text-warn" /> Fix before filing ({d.checks.length})</div>
              <ul className="space-y-1 text-text">{d.checks.map((c, i) => <li key={i}>• {c.text}</li>)}</ul>
            </section>)}

          <section className="rounded-xl border border-border bg-surface overflow-hidden" aria-label="TDS certificates">
            <h3 className="px-4 py-3 border-b border-border font-bold text-text">Per supplier (for the TDS certificate, Form 16A)</h3>
            <div className="overflow-x-auto"><table className="w-full text-sm">
              <thead className="bg-surface-raised text-text-muted"><tr>
                <th className={`${th} text-left`}>Supplier</th><th className={`${th} text-left`}>PAN</th><th className={`${th} text-right`}>Bills</th>
                <th className={`${th} text-right`}>Amount</th><th className={`${th} text-right`}>TDS</th><th className={`${th} text-right`}>Paid</th><th className={`${th} text-left`}>Challans</th></tr></thead>
              <tbody>
                {d.suppliers.map((s) => (
                  <tr key={s.supplier} className="border-t border-border">
                    <td className={`${td} font-semibold text-text`}>{s.supplier}</td>
                    <td className={`${td} font-mono`}>{s.pan || <span className="text-warn font-semibold">none</span>}</td>
                    <td className={`${td} text-right`}>{s.bills}</td><td className={`${td} text-right font-mono`}>{formatINR(s.amount)}</td>
                    <td className={`${td} text-right font-mono font-semibold`}>{formatINR(s.tds)}</td>
                    <td className={`${td} text-right font-mono ${s.paid + 0.004 < s.tds ? 'text-error' : 'text-success'}`}>{formatINR(s.paid)}</td>
                    <td className={`${td} text-xs font-mono`}>{s.challans.join(', ') || '-'}</td>
                  </tr>))}
                {d.suppliers.length === 0 && <tr><td colSpan={7} className="p-6 text-center text-text-muted">No TDS deducted in {d.label}.</td></tr>}
              </tbody></table></div>
          </section>

          {d.rows.length > 0 && (
            <section className="rounded-xl border border-border bg-surface overflow-hidden" aria-label="Deductees">
              <h3 className="px-4 py-3 border-b border-border font-bold text-text">Each bill (deductee rows)</h3>
              <div className="overflow-x-auto"><table className="w-full text-sm">
                <thead className="bg-surface-raised text-text-muted"><tr>
                  <th className={`${th} text-left`}>Date</th><th className={`${th} text-left`}>Supplier</th><th className={`${th} text-left`}>Section</th>
                  <th className={`${th} text-left`}>Bill</th><th className={`${th} text-right`}>Amount</th><th className={`${th} text-right`}>Rate</th>
                  <th className={`${th} text-right`}>TDS</th><th className={`${th} text-left`}>Challan</th></tr></thead>
                <tbody>
                  {view.rows.map((x, i) => (
                    <tr key={`${x.bill_no}|${x.supplier}|${i}`} className="border-t border-border align-top" data-testid="tds-return-row">
                      <td className={`${td} font-mono whitespace-nowrap`}>{dmy(x.date)}</td>
                      <td className={td}><div className="font-semibold text-text">{x.supplier}</div><div className="text-2xs text-text-muted font-mono">{x.pan || 'no PAN'}</div></td>
                      <td className={`${td} text-xs`} title={x.nature}>{x.section}</td>
                      <td className={`${td} font-mono text-xs`}>{x.bill_no}</td>
                      <td className={`${td} text-right font-mono`}>{formatINR(x.amount)}</td>
                      <td className={`${td} text-right`}>{x.rate}%</td>
                      <td className={`${td} text-right font-mono font-semibold`}>{formatINR(x.tds)}</td>
                      <td className={td}>
                        {x.challan_no ? <div className="text-xs font-mono">{x.challan_no}<span className="block text-text-muted">{dmy(x.challan_date)}</span></div> : null}
                        {x.problems.map((p) => <span key={p} className="inline-block mr-1 mt-0.5 px-1.5 py-0.5 rounded border border-warn/40 bg-warn/10 text-2xs font-bold text-warn">{p}</span>)}
                      </td>
                    </tr>))}
                </tbody></table></div>
              <Pager total={d.rows.length} page={view.page} size={size} onPage={setPage} onSize={setSize} noun="bills" />
            </section>)}
          <p className="text-xs text-text-muted">Only bills with TDS recorded in TallyFlow are here. Due dates are the usual ones: 31 Jul, 31 Oct, 31 Jan and 31 May. Confirm the form and dates with your CA.</p>
        </>
      )}
    </div>
  );
};
