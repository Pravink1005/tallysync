import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, ChevronRight, Download, FileText, TrendingUp, X } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { downloadError, downloadFile } from '../utils/download';
import { useCompanies } from '../components/Common/useCompanies';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { PageHeader } from '../components/Common/PageHeader';
import { StatCard } from '../components/Common/StatCard';
import { formatINR } from '../utils/formatters';

interface Line { name: string; amount: number; is_group: boolean }
type Kind = 'sales' | 'direct_income' | 'purchase' | 'direct_expense' | 'indirect_income' | 'indirect_expense' | 'opening_stock' | 'closing_stock';
interface Section { kind: Kind; name: string; amount: number; lines: Line[] }
export interface ProfitLossReport {
  company: string; date_from: string; date_to: string;
  sections: Record<Kind, Section>;
  trading: { debit_total: number; credit_total: number; gross: number; gross_label: string };
  profit_loss: { debit_total: number; credit_total: number; net: number; net_label: string };
  cards: { revenue: number; gross: number; gross_pct: number | null; expenses: number; net: number };
  check: { checked: boolean; tally_net_profit: number | null; match: boolean | null };
  warnings: string[]; pending_count: number;
  layout: { t: { trading_dr: Row[]; trading_cr: Row[]; pl_dr: Row[]; pl_cr: Row[] }; vertical: Row[] };
}
interface Vch { date: string; type: string; number: string; party: string; ref: string; narration: string; amount: number }

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
export type Preset = 'fy' | 'this' | 'last' | 'quarter';
/** April to March, as Indian books run. */
export function period(kind: Preset, today = new Date()): [string, string] {
  const y = today.getFullYear(), m = today.getMonth();
  if (kind === 'this') return [iso(new Date(y, m, 1)), iso(new Date(y, m + 1, 0))];
  if (kind === 'last') return [iso(new Date(y, m - 1, 1)), iso(new Date(y, m, 0))];
  if (kind === 'quarter') { const q = Math.floor(((m + 9) % 12) / 3); const start = (3 + q * 3) % 12; const sy = start > m ? y - 1 : y; return [iso(new Date(sy, start, 1)), iso(new Date(sy, start + 3, 0))]; }
  const fy = m >= 3 ? y : y - 1;
  return [iso(new Date(fy, 3, 1)), iso(new Date(fy + 1, 2, 31))];
}

/** One printed line. level 0 is a heading (a group or a total), level 1 a ledger line; `zero` marks a nil line. */
export type Row = { key: string; label: string; amount: number; level: 0 | 1; drill?: string | null; tone?: 'good' | 'bad' | 'warn' | 'total'; zero: boolean };

/** The rows to show: nil lines only when asked for, ledger lines only in the detailed view. The rows themselves come from the server,
 *  so the screen, the Excel file and the PDF always agree. */
export function pick(rows: Row[], showZero: boolean, detailed: boolean): Row[] {
  return rows.filter((r) => (detailed || r.level === 0) && (showZero || !r.zero));
}

export function tFormat(d: ProfitLossReport, showZero = false, detailed = true) {
  const t = d.layout.t;
  return { tradingDr: pick(t.trading_dr, showZero, detailed), tradingCr: pick(t.trading_cr, showZero, detailed),
    plDr: pick(t.pl_dr, showZero, detailed), plCr: pick(t.pl_cr, showZero, detailed), vertical: pick(d.layout.vertical, showZero, detailed) };
}

const Column: React.FC<{ title: string; rows: Row[]; total?: number; onDrill: (name: string) => void }> = ({ title, rows, total, onDrill }) => (
  <div className="min-w-0">
    <div className="flex justify-between px-4 py-2 text-xs font-bold uppercase tracking-wide text-text-muted bg-surface-raised border-b border-border"><span>{title}</span><span>Amount (₹)</span></div>
    <ul>
      {rows.map((r) => (
        <li key={r.key} className={`flex items-center justify-between gap-3 px-4 py-1.5 text-sm ${r.level === 0 ? 'font-semibold text-text' : 'text-text-muted pl-9'} ${r.tone === 'good' ? 'text-success' : r.tone === 'bad' ? 'text-error' : ''} ${r.tone === 'total' ? 'border-t border-border bg-surface-raised' : ''}`}>
          {r.drill ? (
            <button type="button" onClick={() => onDrill(r.drill!)} aria-label={`Vouchers of ${r.drill}`} className="flex items-center gap-1 text-left hover:text-primary hover:underline min-w-0">
              <span className="truncate">{r.label}</span><ChevronRight className="w-3 h-3 shrink-0 opacity-50" /></button>
          ) : <span className="truncate">{r.label}</span>}
          <span className="font-mono tabular-nums shrink-0">{formatINR(r.amount)}</span>
        </li>
      ))}
      {rows.length === 0 && <li className="px-4 py-3 text-sm text-text-muted">Nothing in this period.</li>}
    </ul>
    {total != null && <div className="flex justify-between px-4 py-2 text-sm font-bold border-t border-border bg-surface-raised"><span>Total</span><span className="font-mono tabular-nums" data-testid={`total-${title}`}>{formatINR(total)}</span></div>}
  </div>
);

const VouchersDrawer: React.FC<{ company: string; from: string; to: string; name: string; onClose: () => void }> = ({ company, from, to, name, onClose }) => {
  const q = useQuery<{ vouchers: Vch[]; total: number; ledgers: number }>({
    queryKey: ['pl-vouchers', company, from, to, name],
    queryFn: async () => (await api.get('/reports/profit-loss/vouchers', { params: { company, date_from: from, date_to: to, name } })).data,
    retry: false,
  });
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/40" onClick={onClose}>
      <aside role="dialog" aria-label={`Vouchers of ${name}`} className="w-full max-w-2xl h-full bg-surface border-l border-border overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3 p-4 border-b border-border">
          <div><h2 className="font-bold text-text">{name}</h2><p className="text-xs text-text-muted">{dmy(from)} to {dmy(to)} · vouchers in Tally</p></div>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1 text-text-muted hover:text-text"><X className="w-4 h-4" /></button>
        </div>
        {q.isFetching && <div className="p-6 text-sm text-text-muted">Reading the vouchers from Tally Prime...</div>}
        {q.isError && <div className="m-4 text-sm text-error">{(q.error as any)?.response?.data?.detail || 'Could not read the vouchers.'}</div>}
        {q.data && (
          <div className="p-4">
            {q.data.vouchers.length === 0 ? <p className="text-sm text-text-muted">No vouchers in this period.</p> : (
              <table className="w-full text-sm"><thead><tr className="text-left text-xs text-text-muted"><th className="py-1.5">Date</th><th>Type</th><th>No.</th><th>Party / note</th><th className="text-right">Amount (₹)</th></tr></thead>
                <tbody>{q.data.vouchers.map((v, i) => (
                  <tr key={i} className="border-t border-border"><td className="py-1.5 whitespace-nowrap">{dmy(v.date)}</td><td>{v.type}</td><td>{v.number}</td>
                    <td className="max-w-[14rem] truncate" title={v.narration}>{v.party || v.narration || v.ref}</td><td className="text-right font-mono tabular-nums">{formatINR(Math.abs(v.amount))} <span className="text-3xs text-text-muted">{v.amount < 0 ? 'Dr' : 'Cr'}</span></td></tr>))}</tbody>
                <tfoot><tr className="border-t border-border font-bold"><td colSpan={4} className="py-2">Net of these vouchers ({q.data.vouchers.length})</td><td className="text-right font-mono">{formatINR(Math.abs(q.data.total))} <span className="text-3xs text-text-muted">{q.data.total < 0 ? 'Dr' : 'Cr'}</span></td></tr></tfoot></table>
            )}
          </div>
        )}
      </aside>
    </div>
  );
};

/** Trading and Profit & Loss A/c as Tally prints it, read from Tally's own report. */
export const ProfitLossPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { companies, company, setCompany } = useCompanies();
  const [preset, setPreset] = useState<Preset | 'custom'>('fy');
  const [[from, to], setRange] = useState<[string, string]>(() => period('fy'));
  const [showZero, setShowZero] = useState(false);
  const stored = (k: string, ok: string[], dflt: string) => { try { const v = localStorage.getItem(k); return v && ok.includes(v) ? v : dflt; } catch { return dflt; } };
  const [view, setViewState] = useState<'t' | 'vertical'>(() => stored('tf_pl_view', ['t', 'vertical'], 't') as 't' | 'vertical');
  const [detail, setDetailState] = useState<'detailed' | 'condensed'>(() => stored('tf_pl_detail', ['detailed', 'condensed'], 'detailed') as 'detailed' | 'condensed');
  const setView = (v: 't' | 'vertical') => { setViewState(v); try { localStorage.setItem('tf_pl_view', v); } catch { /* ok */ } };
  const setDetail = (v: 'detailed' | 'condensed') => { setDetailState(v); try { localStorage.setItem('tf_pl_detail', v); } catch { /* ok */ } };
  const [busy, setBusy] = useState<'' | 'xlsx' | 'pdf'>('');
  const { error } = useToast();
  const [drill, setDrill] = useState<string | null>(null);
  const allowed = hasPermission('reports');

  const q = useQuery<ProfitLossReport>({
    queryKey: ['profit-loss', company, from, to],
    queryFn: async () => (await api.get('/reports/profit-loss', { params: { company, date_from: from, date_to: to } })).data,
    enabled: allowed && !!company && !!from && !!to && from <= to, retry: false,
  });
  const d = q.data;
  const t = useMemo(() => (d ? tFormat(d, showZero, detail === 'detailed') : null), [d, showZero, detail]);
  const choose = (k: Preset) => { setPreset(k); setRange(period(k)); };
  const exportAs = async (format: 'xlsx' | 'pdf') => {
    setBusy(format);
    try { await downloadFile('/reports/profit-loss', { company, date_from: from, date_to: to, format, view, detail, show_zero: showZero }, `Profit_Loss.${format}`); }
    catch (e) { error('Download failed', await downloadError(e, `Could not make the ${format === 'xlsx' ? 'Excel file' : 'PDF'}.`)); }
    finally { setBusy(''); }
  };
  if (!allowed) return <div className="p-8 text-center text-text-muted">The Profit & Loss account needs the Reports permission.</div>;
  const net = d?.cards.net ?? 0;
  return (
    <div className="space-y-5">
      <PageHeader icon={TrendingUp} tone="info" title="Profit & Loss A/c"
        subtitle={`Trading and Profit & Loss account as in Tally Prime${d ? ` (${dmy(d.date_from)} to ${dmy(d.date_to)})` : ''}. Read from Tally, never worked out again here.`}
        actions={
          <select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
            className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
            {companies.length === 0 && <option value="">No company open in Tally</option>}
            <CompanyOptions companies={companies} />
          </select>} />

      <div className="flex flex-wrap items-end gap-3 text-sm">
        <div className="grid grid-cols-2 sm:flex rounded-lg border border-border overflow-hidden" role="group" aria-label="Period">
          {([['fy', 'This FY'], ['this', 'This month'], ['last', 'Last month'], ['quarter', 'This quarter']] as const).map(([k, label]) => (
            <button key={k} type="button" aria-pressed={preset === k} onClick={() => choose(k)}
              className={`px-4 py-2.5 font-semibold ${preset === k ? 'bg-primary text-white' : 'bg-surface text-text-muted hover:text-text'}`}>{label}</button>))}
        </div>
        <label className="flex flex-col gap-1 text-xs font-bold text-text-muted">From
          <input type="date" aria-label="From" value={from} onChange={(e) => { setPreset('custom'); setRange([e.target.value, to]); }} className="bg-surface border border-border rounded-lg px-3 py-2 text-sm text-text" /></label>
        <label className="flex flex-col gap-1 text-xs font-bold text-text-muted">To
          <input type="date" aria-label="To" value={to} onChange={(e) => { setPreset('custom'); setRange([from, e.target.value]); }} className="bg-surface border border-border rounded-lg px-3 py-2 text-sm text-text" /></label>
        <div className="flex rounded-lg border border-border overflow-hidden" role="group" aria-label="Layout">
          {([['t', 'T-Format (Tally)'], ['vertical', 'Vertical']] as const).map(([k, label]) => (
            <button key={k} type="button" aria-pressed={view === k} onClick={() => setView(k)}
              className={`px-3 py-2.5 font-semibold ${view === k ? 'bg-primary text-white' : 'bg-surface text-text-muted hover:text-text'}`}>{label}</button>))}
        </div>
        <div className="flex rounded-lg border border-border overflow-hidden" role="group" aria-label="Detail">
          {([['detailed', 'Detailed'], ['condensed', 'Condensed']] as const).map(([k, label]) => (
            <button key={k} type="button" aria-pressed={detail === k} onClick={() => setDetail(k)}
              className={`px-3 py-2.5 font-semibold ${detail === k ? 'bg-primary text-white' : 'bg-surface text-text-muted hover:text-text'}`}>{label}</button>))}
        </div>
        <label className="flex items-center gap-2 pb-2.5 text-text-muted"><input type="checkbox" checked={showZero} onChange={(e) => setShowZero(e.target.checked)} /> Show ₹0 ledgers</label>
        <div className="flex gap-2 sm:ml-auto">
          <button type="button" onClick={() => exportAs('xlsx')} disabled={!!busy || !d} className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg border border-border bg-surface font-semibold text-text hover:bg-surface-raised disabled:opacity-50">
            <Download className="w-4 h-4" /> {busy === 'xlsx' ? 'Making...' : 'Excel'}</button>
          <button type="button" onClick={() => exportAs('pdf')} disabled={!!busy || !d} className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg bg-primary text-white font-semibold hover:bg-primary-hover disabled:opacity-50">
            <FileText className="w-4 h-4" /> {busy === 'pdf' ? 'Making...' : 'PDF'}</button>
        </div>
      </div>
      {from > to && <div className="text-sm text-error">The From date must be on or before the To date.</div>}

      {q.isFetching && !d && <div className="text-sm text-text-muted p-8 text-center">Reading the Profit & Loss from Tally Prime...</div>}
      {q.isError && <div role="alert" className="text-sm text-error p-4 border border-error/30 rounded-xl bg-error/5">{(q.error as any)?.response?.data?.detail || 'Could not read the Profit & Loss from Tally Prime.'}</div>}

      {d && t && (
        <>
          {d.pending_count > 0 && (
            <div role="status" data-testid="pl-pending" className="flex items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-text">
              <AlertTriangle className="w-4 h-4 text-warn shrink-0" /> {d.pending_count} {d.pending_count === 1 ? 'entry is' : 'entries are'} in Pending and not in Tally yet, so {d.pending_count === 1 ? 'it is' : 'they are'} left out of this account.</div>)}
          {d.warnings.map((w, i) => (
            <div key={i} role="status" className="flex items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-text"><AlertTriangle className="w-4 h-4 text-warn shrink-0" /> {w}</div>))}

          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
            <StatCard label="Total revenue" value={formatINR(d.cards.revenue)} sub="Sales and other income" />
            <StatCard label="Gross profit" value={formatINR(d.cards.gross)} tone={d.cards.gross < 0 ? 'error' : 'default'} sub={d.cards.gross_pct == null ? 'No sales in this period' : `${d.cards.gross_pct}% of ${Number(d.sections.direct_income.amount) ? 'sales & direct income' : 'sales'}`} />
            <StatCard label="Total expenses" value={formatINR(d.cards.expenses)} sub="Purchases and expenses" />
            <StatCard label={net >= 0 ? 'Nett profit' : 'Nett loss'} value={formatINR(Math.abs(net))} tone={net >= 0 ? 'success' : 'error'}
              sub={d.check.checked ? (d.check.match ? <span className="inline-flex items-center gap-1 text-success"><CheckCircle2 className="w-3.5 h-3.5" /> Matches Tally's Balance Sheet</span> : <span className="text-error">Does not match Tally's Balance Sheet</span>) : 'For this period'} />
          </div>

          {view === 't' ? (
            <>
              <section aria-label="Trading account" className="bg-surface border border-border rounded-xl overflow-hidden">
                <h2 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Trading Account</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 md:divide-x divide-border">
                  <Column title="Particulars (Dr)" rows={t.tradingDr} total={d.trading.debit_total} onDrill={setDrill} />
                  <Column title="Particulars (Cr)" rows={t.tradingCr} total={d.trading.credit_total} onDrill={setDrill} />
                </div>
              </section>
              <section aria-label="Profit and Loss account" className="bg-surface border border-border rounded-xl overflow-hidden">
                <h2 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Profit &amp; Loss Account</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 md:divide-x divide-border">
                  <Column title="Particulars (Dr) " rows={t.plDr} total={d.profit_loss.debit_total} onDrill={setDrill} />
                  <Column title="Particulars (Cr) " rows={t.plCr} total={d.profit_loss.credit_total} onDrill={setDrill} />
                </div>
              </section>
            </>
          ) : (
            <section aria-label="Profit and Loss, vertical" className="bg-surface border border-border rounded-xl overflow-hidden max-w-3xl">
              <Column title="Particulars" rows={t.vertical} onDrill={setDrill} />
            </section>
          )}
        </>
      )}
      {drill && <VouchersDrawer company={company} from={d?.date_from || from} to={d?.date_to || to} name={drill} onClose={() => setDrill(null)} />}
    </div>
  );
};
