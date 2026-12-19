import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, Layers } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { useCompanies } from '../components/Common/useCompanies';
import { StatCard } from '../components/Common/StatCard';
import { ChecksStrip, DateMenu, DownloadMenu, ReportHeader, StatementColumn, ViewMenu, remember, stored, useOpenSet, type ReportCheck } from '../components/Reports/ReportParts';
import { formatINR } from '../utils/formatters';
import { downloadError, downloadFile } from '../utils/download';
import { pick, VouchersDrawer, type Row } from './ProfitLossPage';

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

const ASON: { key: AsOnPreset; label: string }[] = [{ key: 'today', label: 'Today' }, { key: 'fy', label: 'FY end' }, { key: 'month', label: 'Last month end' }, { key: 'quarter', label: 'Last quarter end' }];
const OPENING_DIFF_TAGS = { 'L-opening-diff': 'explained', 'A-opening-diff': 'explained' };

/** The Balance Sheet as Tally prints it (Liabilities | Assets), read from Tally's own report, with three self-checks. */
export const BalanceSheetPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { companies, company, setCompany } = useCompanies();
  const [preset, setPreset] = useState<AsOnPreset | 'custom'>('today');
  const [date, setDate] = useState<string>(() => asOn('today'));
  const [showZero, setShowZero] = useState(false);
  const [lines, setLinesState] = useState<'closed' | 'open'>(() => stored('tf_bs_lines', ['closed', 'open'] as const, 'closed'));
  const setLines = (v: 'closed' | 'open') => { setLinesState(v); remember('tf_bs_lines', v); closeAll(); };
  const [open, toggle, closeAll] = useOpenSet();
  const [ledgers, setLedgers] = useState(true);
  const [drill, setDrill] = useState<{ name: string; closingDr: number } | null>(null);
  const allowed = hasPermission('reports');
  const { error } = useToast();
  const [busy, setBusy] = useState<'' | 'xlsx' | 'pdf'>('');

  const q = useQuery<BalanceSheetReport>({
    queryKey: ['balance-sheet', company, date],
    queryFn: async () => (await api.get('/reports/balance-sheet', { params: { company, as_on: date } })).data,
    enabled: allowed && !!company && !!date, retry: false,
  });
  const d = q.data;
  const s = useMemo(() => (d ? sides(d, showZero, true) : null), [d, showZero]);
  const choose = (k: string) => { setPreset(k as AsOnPreset); setDate(asOn(k as AsOnPreset)); };
  const exportAs = async (format: 'xlsx' | 'pdf') => {
    setBusy(format);
    try { await downloadFile('/reports/balance-sheet', { company, as_on: date, format, detail: ledgers ? 'detailed' : 'condensed', show_zero: showZero }, `Balance_Sheet.${format}`); }
    catch (e) { error('Download failed', await downloadError(e, `Could not make the ${format === 'xlsx' ? 'Excel file' : 'PDF'}.`)); }
    finally { setBusy(''); }
  };
  if (!allowed) return <div className="p-8 text-center text-text-muted">The Balance Sheet needs the Reports permission.</div>;
  const profit = d?.cards.net_profit ?? 0;
  const checks: ReportCheck[] = (d?.checks ?? []).map((c) => ({
    ...c, short: c.key === 'sides' ? `both sides equal ${formatINR(d!.totals.liabilities)}` : c.key === 'profit' ? 'profit agrees with Profit & Loss' : 'groups add up' }));
  const warnings = (d?.warnings ?? []).filter((w) => !w.startsWith('Tally keeps a difference in opening balances'));   // shown once, as the amber row
  const openAll = lines === 'open';
  const sideDrill = (side: 'L' | 'A') => (name: string, row: Row) => setDrill({ name, closingDr: side === 'A' ? row.amount : -row.amount });   // assets are Debit balances, liabilities Credit
  return (
    <div className="space-y-4">
      <ReportHeader icon={Layers} title="Balance Sheet" companies={companies} company={company} onCompany={setCompany}
        subtitle={`Liabilities and Assets as in Tally Prime${d ? ` · as on ${dmy(d.as_on)}` : ''}`}>
        <DateMenu title="As on" valueLabel={`As on: ${preset === 'custom' ? dmy(date) : ASON.find((p) => p.key === preset)!.label}`}
          options={ASON} selected={preset} onPick={choose} dates={[{ label: 'As on date', value: date, onChange: (v) => { setPreset('custom'); setDate(v); } }]} />
        <ViewMenu showZero={showZero} onShowZero={setShowZero} choices={[
          { title: 'Groups', value: lines, onPick: (k) => setLines(k as 'closed' | 'open'), options: [{ key: 'closed', label: 'Closed (click to open)' }, { key: 'open', label: 'All open (with ledgers)' }] }]} />
        <DownloadMenu busy={busy} disabled={!d} ledgers={ledgers} onLedgers={setLedgers} onExport={exportAs} />
      </ReportHeader>

      {q.isFetching && !d && <div className="text-sm text-text-muted p-8 text-center">Reading the Balance Sheet from Tally Prime...</div>}
      {q.isError && <div role="alert" className="text-sm text-error p-4 border border-error/30 rounded-xl bg-error/5">{(q.error as any)?.response?.data?.detail || 'Could not read the Balance Sheet from Tally Prime.'}</div>}

      {d && s && (
        <>
          {d.pending_count > 0 && (
            <div role="status" data-testid="bs-pending" className="flex items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-text">
              <AlertTriangle className="w-4 h-4 text-warn shrink-0" /> {d.pending_count} {d.pending_count === 1 ? 'entry is' : 'entries are'} in Pending and not in Tally yet, so {d.pending_count === 1 ? 'it is' : 'they are'} left out of this Balance Sheet.</div>)}
          {warnings.map((w, i) => (
            <div key={i} role="status" className="flex items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-text"><AlertTriangle className="w-4 h-4 text-warn shrink-0" /> {w}</div>))}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <StatCard label="Working capital" value={formatINR(d.cards.working_capital)} tone={d.cards.working_capital < 0 ? 'error' : 'default'} sub="Current assets minus current liabilities" />
            <StatCard label={profit >= 0 ? 'Nett profit' : 'Nett loss'} value={d.cards.has_profit ? formatINR(Math.abs(profit)) : '-'} tone={d.cards.has_profit ? (profit >= 0 ? 'success' : 'error') : 'default'} sub="Profit & Loss A/c line of this Balance Sheet" />
          </div>
          <ChecksStrip checks={checks} alertTestId="bs-warning" advice="Compare with Tally's Balance Sheet before relying on these figures." />

          <section aria-label="Balance Sheet" className="bg-surface border border-border rounded-xl overflow-hidden">
            <h2 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Balance Sheet <span className="ml-2 text-xs font-semibold text-text-muted">as on {dmy(d.as_on)}</span></h2>
            <div className="grid grid-cols-1 md:grid-cols-2 md:divide-x divide-border">
              <StatementColumn title="Liabilities" rows={s.liabilities} total={d.totals.liabilities} totalTestId="total-liabilities" empty="Nothing on this side." open={open} openAll={openAll} onToggle={toggle} onDrill={sideDrill('L')} tags={OPENING_DIFF_TAGS} />
              <StatementColumn title="Assets" rows={s.assets} total={d.totals.assets} totalTestId="total-assets" empty="Nothing on this side." open={open} openAll={openAll} onToggle={toggle} onDrill={sideDrill('A')} tags={OPENING_DIFF_TAGS} />
            </div>
          </section>
        </>
      )}
      {drill && d && <VouchersDrawer company={company} from={d.fy_from} to={d.as_on} name={drill.name} closingDr={drill.closingDr} note="this financial year, to the date chosen" onClose={() => setDrill(null)} />}
    </div>
  );
};
