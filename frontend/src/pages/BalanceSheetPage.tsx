import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Download, FileText, Layers, MinusCircle, XCircle } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useCompanies } from '../components/Common/useCompanies';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { PageHeader } from '../components/Common/PageHeader';
import { StatCard } from '../components/Common/StatCard';
import { formatINR } from '../utils/formatters';
import { downloadError, downloadFile } from '../utils/download';
import { useToast } from '../context/ToastContext';
import { pick, type Row } from './ProfitLossPage';

export interface BalanceSheetCheck { key: 'sides' | 'profit' | 'groups'; label: string; ok: boolean | null; detail: string }
export interface BalanceSheetReport {
  company: string; as_on: string; fy_from: string;
  totals: { liabilities: number; assets: number; difference: number };
  cards: { assets: number; liabilities: number; working_capital: number; net_profit: number; has_profit: boolean };
  opening_difference?: { amount: number; explained: boolean } | null;
  checks: BalanceSheetCheck[]; warnings: string[]; pending_count: number;
  layout: { liabilities: Row[]; assets: Row[] };
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
export type AsOnPreset = 'today' | 'fy' | 'month' | 'quarter';

/** The "as on" date for a quick button. Years run April to March, as Indian books do. */
export function asOn(kind: AsOnPreset, today = new Date()): string {
  const y = today.getFullYear(), m = today.getMonth();
  if (kind === 'today') return iso(today);
  if (kind === 'month') return iso(new Date(y, m, 0));                                   // last day of last month
  if (kind === 'quarter') {                                                              // the latest quarter end (30 Jun, 30 Sep, 31 Dec, 31 Mar) before today
    const ends = [y - 1, y].flatMap((yy) => [2, 5, 8, 11].map((mm) => new Date(yy, mm + 1, 0))).filter((e) => e < new Date(y, m, today.getDate()));
    return iso(ends[ends.length - 1]);
  }
  const fyEnd = m >= 3 ? y + 1 : y;
  return iso(new Date(fyEnd, 3, 0));                                                     // 31 March
}

export function sides(d: BalanceSheetReport, showZero = false, detailed = true) {
  return { liabilities: pick(d.layout.liabilities, showZero, detailed), assets: pick(d.layout.assets, showZero, detailed) };
}

const Column: React.FC<{ title: string; rows: Row[]; total: number; testId: string }> = ({ title, rows, total, testId }) => (
  <div className="min-w-0">
    <div className="flex justify-between px-4 py-2 text-xs font-bold uppercase tracking-wide text-text-muted bg-surface-raised border-b border-border"><span>{title}</span><span>Amount (₹)</span></div>
    <ul>
      {rows.map((r) => (
        <li key={r.key} className={`flex items-center justify-between gap-3 px-4 py-1.5 text-sm ${r.level === 0 ? 'font-semibold text-text' : 'text-text-muted pl-9'} ${r.tone === 'good' ? 'text-success' : r.tone === 'bad' ? 'text-error' : r.tone === 'warn' ? 'text-warn' : ''}`}>
          <span className="truncate">{r.label}</span>
          <span className="font-mono tabular-nums shrink-0">{formatINR(r.amount)}</span>
        </li>
      ))}
      {rows.length === 0 && <li className="px-4 py-3 text-sm text-text-muted">Nothing on this side.</li>}
    </ul>
    <div className="flex justify-between px-4 py-2 text-sm font-bold border-t border-border bg-surface-raised"><span>Total</span><span className="font-mono tabular-nums" data-testid={testId}>{formatINR(total)}</span></div>
  </div>
);

const CheckChip: React.FC<{ c: BalanceSheetCheck }> = ({ c }) => {
  const [Icon, cls] = c.ok === true ? [CheckCircle2, 'border-success/40 bg-success/10 text-success'] : c.ok === false ? [XCircle, 'border-error/40 bg-error/10 text-error'] : [MinusCircle, 'border-border bg-surface-raised text-text-muted'];
  return (
    <li data-testid={`check-${c.key}`} data-ok={String(c.ok)} className={`rounded-xl border px-4 py-3 text-sm ${cls}`}>
      <div className="flex items-center gap-2 font-semibold"><Icon className="w-4 h-4 shrink-0" aria-hidden="true" /> {c.label}</div>
      <div className="mt-1 text-xs opacity-90 break-words">{c.detail}</div>
    </li>
  );
};

/** The Balance Sheet as Tally prints it (Liabilities | Assets), read from Tally's own report, with three self-checks. */
export const BalanceSheetPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { companies, company, setCompany } = useCompanies();
  const [preset, setPreset] = useState<AsOnPreset | 'custom'>('today');
  const [date, setDate] = useState<string>(() => asOn('today'));
  const [showZero, setShowZero] = useState(false);
  const [detail, setDetail] = useState<'detailed' | 'condensed'>('detailed');
  const allowed = hasPermission('reports');
  const { error } = useToast();
  const [busy, setBusy] = useState<'' | 'xlsx' | 'pdf'>('');

  const q = useQuery<BalanceSheetReport>({
    queryKey: ['balance-sheet', company, date],
    queryFn: async () => (await api.get('/reports/balance-sheet', { params: { company, as_on: date } })).data,
    enabled: allowed && !!company && !!date, retry: false,
  });
  const d = q.data;
  const s = useMemo(() => (d ? sides(d, showZero, detail === 'detailed') : null), [d, showZero, detail]);
  const exportAs = async (format: 'xlsx' | 'pdf') => {
    setBusy(format);
    try { await downloadFile('/reports/balance-sheet', { company, as_on: date, format, detail, show_zero: showZero }, `Balance_Sheet.${format}`); }
    catch (e) { error('Download failed', await downloadError(e, `Could not make the ${format === 'xlsx' ? 'Excel file' : 'PDF'}.`)); }
    finally { setBusy(''); }
  };
  const choose = (k: AsOnPreset) => { setPreset(k); setDate(asOn(k)); };
  if (!allowed) return <div className="p-8 text-center text-text-muted">The Balance Sheet needs the Reports permission.</div>;
  const profit = d?.cards.net_profit ?? 0;
  const failed = d?.checks.filter((c) => c.ok === false) ?? [];
  return (
    <div className="space-y-5">
      <PageHeader icon={Layers} tone="info" title="Balance Sheet"
        subtitle={`Liabilities and Assets as in Tally Prime${d ? `, as on ${dmy(d.as_on)}` : ''}. Read from Tally, never worked out again here.`}
        actions={
          <select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
            className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
            {companies.length === 0 && <option value="">No company open in Tally</option>}
            <CompanyOptions companies={companies} />
          </select>} />

      <div className="flex flex-wrap items-end gap-3 text-sm">
        <div className="grid grid-cols-2 sm:flex rounded-lg border border-border overflow-hidden" role="group" aria-label="As on">
          {([['today', 'Today'], ['fy', 'FY end'], ['month', 'Last month end'], ['quarter', 'Last quarter end']] as const).map(([k, label]) => (
            <button key={k} type="button" aria-pressed={preset === k} onClick={() => choose(k)}
              className={`px-4 py-2.5 font-semibold ${preset === k ? 'bg-primary text-white' : 'bg-surface text-text-muted hover:text-text'}`}>{label}</button>))}
        </div>
        <label className="flex flex-col gap-1 text-xs font-bold text-text-muted">As on
          <input type="date" aria-label="As on date" value={date} onChange={(e) => { setPreset('custom'); setDate(e.target.value); }} className="bg-surface border border-border rounded-lg px-3 py-2 text-sm text-text" /></label>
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

      {q.isFetching && !d && <div className="text-sm text-text-muted p-8 text-center">Reading the Balance Sheet from Tally Prime...</div>}
      {q.isError && <div role="alert" className="text-sm text-error p-4 border border-error/30 rounded-xl bg-error/5">{(q.error as any)?.response?.data?.detail || 'Could not read the Balance Sheet from Tally Prime.'}</div>}

      {d && s && (
        <>
          {d.pending_count > 0 && (
            <div role="status" data-testid="bs-pending" className="flex items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-text">
              <AlertTriangle className="w-4 h-4 text-warn shrink-0" /> {d.pending_count} {d.pending_count === 1 ? 'entry is' : 'entries are'} in Pending and not in Tally yet, so {d.pending_count === 1 ? 'it is' : 'they are'} left out of this Balance Sheet.</div>)}
          {failed.length > 0 && (
            <div role="alert" data-testid="bs-warning" className="flex items-start gap-2 rounded-xl border border-error/40 bg-error/10 px-4 py-2.5 text-sm text-text">
              <AlertTriangle className="w-4 h-4 text-error shrink-0 mt-0.5" /> <span>Something does not add up. Compare with Tally's Balance Sheet before relying on these figures.</span></div>)}
          {d.warnings.map((w, i) => (
            <div key={i} role="status" className="flex items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-text"><AlertTriangle className="w-4 h-4 text-warn shrink-0" /> {w}</div>))}

          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
            <StatCard label="Total assets" value={formatINR(d.cards.assets)} sub="Fixed and current assets" />
            <StatCard label="Total liabilities" value={formatINR(d.cards.liabilities)} sub="Capital, loans and current liabilities" />
            <StatCard label="Working capital" value={formatINR(d.cards.working_capital)} tone={d.cards.working_capital < 0 ? 'error' : 'default'} sub="Current assets minus current liabilities" />
            <StatCard label={profit >= 0 ? 'Nett profit' : 'Nett loss'} value={d.cards.has_profit ? formatINR(Math.abs(profit)) : '-'} tone={d.cards.has_profit ? (profit >= 0 ? 'success' : 'error') : 'default'} sub="Profit & Loss A/c line of this Balance Sheet" />
          </div>

          <section aria-label="Balance Sheet" className="bg-surface border border-border rounded-xl overflow-hidden">
            <h2 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Balance Sheet <span className="ml-2 text-xs font-semibold text-text-muted">as on {dmy(d.as_on)}</span></h2>
            <div className="grid grid-cols-1 md:grid-cols-2 md:divide-x divide-border">
              <Column title="Liabilities" rows={s.liabilities} total={d.totals.liabilities} testId="total-liabilities" />
              <Column title="Assets" rows={s.assets} total={d.totals.assets} testId="total-assets" />
            </div>
          </section>

          <ul aria-label="Checks" className="grid grid-cols-1 lg:grid-cols-3 gap-3">
            {d.checks.map((c) => <CheckChip key={c.key} c={c} />)}
          </ul>
        </>
      )}
    </div>
  );
};
