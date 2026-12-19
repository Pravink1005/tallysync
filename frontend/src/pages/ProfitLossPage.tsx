import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, TrendingUp, X } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { downloadError, downloadFile } from '../utils/download';
import { useCompanies } from '../components/Common/useCompanies';
import { ChecksStrip, DateMenu, DownloadMenu, ReportHeader, StatementColumn, ViewMenu, remember, stored, useOpenSet, type ReportCheck } from '../components/Reports/ReportParts';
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

const dc = (x: number) => (x >= 0 ? `${formatINR(x)} Dr` : `${formatINR(-x)} Cr`);
/** Opening + Debit - Credit = Closing for one balance sheet line. Opening is brought forward: the closing balance less these vouchers. */
const Proof: React.FC<{ vouchers: Vch[]; total: number; closingDr: number }> = ({ vouchers, total, closingDr }) => {
  const debit = vouchers.reduce((a, v) => a + (v.amount < 0 ? -v.amount : 0), 0);
  const credit = vouchers.reduce((a, v) => a + (v.amount > 0 ? v.amount : 0), 0);
  return (
    <p data-testid="proof" className="mt-3 rounded-lg border border-border bg-surface-raised px-3 py-2 text-xs text-text-muted">
      Proof: Opening {dc(closingDr + total)} + Debit {formatINR(debit)} − Credit {formatINR(credit)} = <b className="text-text">Closing {dc(closingDr)}</b>
      <span className="block mt-0.5">Opening is brought forward from earlier years: the closing balance less the vouchers above.</span>
    </p>
  );
};

export const VOUCHERS_AT_A_TIME = 300;

/** The vouchers behind one line. With `closingDr` (the line's closing balance, Debit positive) it also proves Opening + Debit - Credit = Closing. */
export const VouchersDrawer: React.FC<{ company: string; from: string; to: string; name: string; onClose: () => void; closingDr?: number; note?: string }> = ({ company, from, to, name, onClose, closingDr, note }) => {
  const q = useQuery<{ vouchers: Vch[]; total: number; ledgers: number }>({
    queryKey: ['pl-vouchers', company, from, to, name],
    queryFn: async () => (await api.get('/reports/profit-loss/vouchers', { params: { company, date_from: from, date_to: to, name } })).data,
    retry: false,
  });
  const [shown, setShown] = useState(VOUCHERS_AT_A_TIME);                  // a big group has tens of thousands: draw them in pages, the net and the proof still use all
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/40" onClick={onClose}>
      <aside role="dialog" aria-label={`Vouchers of ${name}`} className="w-full max-w-2xl h-full bg-surface border-l border-border overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3 p-4 border-b border-border">
          <div><h2 className="font-bold text-text">{name}</h2><p className="text-xs text-text-muted">{dmy(from)} to {dmy(to)} · vouchers in Tally{note ? ` · ${note}` : ''}</p></div>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1 text-text-muted hover:text-text"><X className="w-4 h-4" /></button>
        </div>
        {q.isFetching && <div className="p-6 text-sm text-text-muted">Reading the vouchers from Tally Prime...</div>}
        {q.isError && <div className="m-4 text-sm text-error">{(q.error as any)?.response?.data?.detail || 'Could not read the vouchers.'}</div>}
        {q.data && (
          <div className="p-4">
            {q.data.vouchers.length === 0 ? <p className="text-sm text-text-muted">No vouchers in this period.</p> : (
              <table className="w-full text-sm"><thead><tr className="text-left text-xs text-text-muted"><th className="py-1.5">Date</th><th>Type</th><th>No.</th><th>Party / note</th><th className="text-right">Amount (₹)</th></tr></thead>
                <tbody>{q.data.vouchers.slice(0, shown).map((v, i) => (
                  <tr key={i} className="border-t border-border"><td className="py-1.5 whitespace-nowrap">{dmy(v.date)}</td><td>{v.type}</td><td>{v.number}</td>
                    <td className="max-w-[14rem] truncate" title={v.narration}>{v.party || v.narration || v.ref}</td><td className="text-right font-mono tabular-nums">{formatINR(Math.abs(v.amount))} <span className="text-3xs text-text-muted">{v.amount < 0 ? 'Dr' : 'Cr'}</span></td></tr>))}</tbody>
                <tfoot><tr className="border-t border-border font-bold"><td colSpan={4} className="py-2">Net of these vouchers ({q.data.vouchers.length})</td><td className="text-right font-mono">{formatINR(Math.abs(q.data.total))} <span className="text-3xs text-text-muted">{q.data.total < 0 ? 'Dr' : 'Cr'}</span></td></tr></tfoot></table>
            )}
            {q.data.vouchers.length > shown && (
              <button type="button" data-testid="more-vouchers" onClick={() => setShown((n) => n + VOUCHERS_AT_A_TIME)} className="mt-2 w-full rounded-lg border border-border py-2 text-sm text-text-muted hover:text-text">
                Showing {shown.toLocaleString('en-IN')} of {q.data.vouchers.length.toLocaleString('en-IN')} vouchers · show {Math.min(VOUCHERS_AT_A_TIME, q.data.vouchers.length - shown).toLocaleString('en-IN')} more
              </button>
            )}
            {closingDr != null && <Proof vouchers={q.data.vouchers} total={q.data.total} closingDr={closingDr} />}
          </div>
        )}
      </aside>
    </div>
  );
};

/** Trading and Profit & Loss A/c as Tally prints it, read from Tally's own report. */
const PRESETS: { key: Preset; label: string }[] = [{ key: 'fy', label: 'This FY' }, { key: 'this', label: 'This month' }, { key: 'last', label: 'Last month' }, { key: 'quarter', label: 'This quarter' }];

export const ProfitLossPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { companies, company, setCompany } = useCompanies();
  const [preset, setPreset] = useState<Preset | 'custom'>('fy');
  const [[from, to], setRange] = useState<[string, string]>(() => period('fy'));
  const [showZero, setShowZero] = useState(false);
  const [view, setViewState] = useState<'t' | 'vertical'>(() => stored('tf_pl_view', ['t', 'vertical'] as const, 't'));
  const [lines, setLinesState] = useState<'closed' | 'open'>(() => stored('tf_pl_lines', ['closed', 'open'] as const, 'closed'));
  const setView = (v: 't' | 'vertical') => { setViewState(v); remember('tf_pl_view', v); };
  const setLines = (v: 'closed' | 'open') => { setLinesState(v); remember('tf_pl_lines', v); closeAll(); };
  const [open, toggle, closeAll] = useOpenSet();
  const [ledgers, setLedgers] = useState(true);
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
  const t = useMemo(() => (d ? tFormat(d, showZero, true) : null), [d, showZero]);
  const choose = (k: string) => { setPreset(k as Preset); setRange(period(k as Preset)); };
  const exportAs = async (format: 'xlsx' | 'pdf') => {
    setBusy(format);
    try { await downloadFile('/reports/profit-loss', { company, date_from: from, date_to: to, format, view, detail: ledgers ? 'detailed' : 'condensed', show_zero: showZero }, `Profit_Loss.${format}`); }
    catch (e) { error('Download failed', await downloadError(e, `Could not make the ${format === 'xlsx' ? 'Excel file' : 'PDF'}.`)); }
    finally { setBusy(''); }
  };
  if (!allowed) return <div className="p-8 text-center text-text-muted">The Profit & Loss account needs the Reports permission.</div>;
  const net = d?.cards.net ?? 0;
  const checks: ReportCheck[] = d ? [d.check.checked
    ? { key: 'tally', label: "Agrees with Tally's Balance Sheet", short: "agrees with Tally's Balance Sheet", ok: !!d.check.match,
        detail: `Nett ${net >= 0 ? 'profit' : 'loss'} ${formatINR(Math.abs(net))} ${d.check.match ? '=' : '≠'} the Profit & Loss A/c line of Tally's Balance Sheet (${formatINR(Math.abs(d.check.tally_net_profit ?? 0))}).` }
    : { key: 'tally', label: "Nett profit not compared with Tally's Balance Sheet", short: "nett profit vs Tally's Balance Sheet", ok: null, detail: 'There is no Balance Sheet line to compare with for this period.' }] : [];
  const openAll = lines === 'open';
  const drillProps = { open, openAll, onToggle: toggle, onDrill: setDrill };
  return (
    <div className="space-y-4">
      <ReportHeader icon={TrendingUp} title="Profit & Loss A/c" companies={companies} company={company} onCompany={setCompany}
        subtitle={`As in Tally Prime${d ? ` · ${dmy(d.date_from)} to ${dmy(d.date_to)}` : ''}`}>
        <DateMenu title="Period" valueLabel={preset === 'custom' ? `${dmy(from)} – ${dmy(to)}` : PRESETS.find((p) => p.key === preset)!.label}
          options={PRESETS} selected={preset} onPick={choose}
          dates={[{ label: 'From', value: from, onChange: (v) => { setPreset('custom'); setRange([v, to]); } }, { label: 'To', value: to, onChange: (v) => { setPreset('custom'); setRange([from, v]); } }]} />
        <ViewMenu showZero={showZero} onShowZero={setShowZero} choices={[
          { title: 'Layout', value: view, onPick: (k) => setView(k as 't' | 'vertical'), options: [{ key: 't', label: "Tally's T-format" }, { key: 'vertical', label: 'One column (vertical)' }] },
          { title: 'Groups', value: lines, onPick: (k) => setLines(k as 'closed' | 'open'), options: [{ key: 'closed', label: 'Closed (click to open)' }, { key: 'open', label: 'All open (with ledgers)' }] }]} />
        <DownloadMenu busy={busy} disabled={!d} ledgers={ledgers} onLedgers={setLedgers} onExport={exportAs} />
      </ReportHeader>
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

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <StatCard label="Revenue" value={formatINR(d.cards.revenue)} sub="Sales and other income" />
            <StatCard label="Expenses" value={formatINR(d.cards.expenses)} sub="Purchases and expenses" />
            <StatCard label={net >= 0 ? 'Nett profit' : 'Nett loss'} value={formatINR(Math.abs(net))} tone={net >= 0 ? 'success' : 'error'} sub="For this period" />
          </div>
          <ChecksStrip checks={checks} alertTestId="pl-warning" advice="Compare with Tally's Profit & Loss before relying on these figures." />

          {view === 't' ? (
            <>
              <section aria-label="Trading account" className="bg-surface border border-border rounded-xl overflow-hidden">
                <h2 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Trading Account</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 md:divide-x divide-border">
                  <StatementColumn title="Particulars (Dr)" rows={t.tradingDr} total={d.trading.debit_total} totalTestId="total-Particulars (Dr)" empty="Nothing in this period." {...drillProps} />
                  <StatementColumn title="Particulars (Cr)" rows={t.tradingCr} total={d.trading.credit_total} totalTestId="total-Particulars (Cr)" empty="Nothing in this period." {...drillProps} />
                </div>
              </section>
              <section aria-label="Profit and Loss account" className="bg-surface border border-border rounded-xl overflow-hidden">
                <h2 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Profit &amp; Loss Account</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 md:divide-x divide-border">
                  <StatementColumn title="Particulars (Dr) " rows={t.plDr} total={d.profit_loss.debit_total} totalTestId="total-Particulars (Dr) " empty="Nothing in this period." {...drillProps} />
                  <StatementColumn title="Particulars (Cr) " rows={t.plCr} total={d.profit_loss.credit_total} totalTestId="total-Particulars (Cr) " empty="Nothing in this period." {...drillProps} />
                </div>
              </section>
            </>
          ) : (
            <section aria-label="Profit and Loss, vertical" className="bg-surface border border-border rounded-xl overflow-hidden max-w-3xl">
              <StatementColumn title="Particulars" rows={t.vertical} empty="Nothing in this period." {...drillProps} />
            </section>
          )}
        </>
      )}
      {drill && <VouchersDrawer company={company} from={d?.date_from || from} to={d?.date_to || to} name={drill} onClose={() => setDrill(null)} />}
    </div>
  );
};
