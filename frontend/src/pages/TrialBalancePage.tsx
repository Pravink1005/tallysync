import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ChevronDown, ChevronRight, Search, Sigma, X } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useCompanies } from '../components/Common/useCompanies';
import { ChecksStrip, DateMenu, DownloadMenu, ReportHeader, ViewMenu, remember, stored, useOpenSet, type ReportCheck } from '../components/Reports/ReportParts';
import { useToast } from '../context/ToastContext';
import { downloadError, downloadFile } from '../utils/download';
import { formatINR } from '../utils/formatters';
import { period, VOUCHERS_AT_A_TIME, type Preset } from './ProfitLossPage';

export interface TbLine { name: string; dr: number; cr: number; is_group?: boolean }
export interface TbGroup extends TbLine { children: TbLine[] }
export interface TrialBalanceReport {
  company: string; date_from: string; date_to: string;
  groups: TbGroup[];
  extra: { name: string; dr: number; cr: number; explained: boolean } | null;
  totals: { debit: number; credit: number };
  cards: { debit: number; credit: number; difference: number; profit: number };
  checks: {
    balanced: { ok: boolean; debit: number; credit: number; difference: number; note: string };
    groups: { ok: boolean; bad: string[] };
    profit: { checked: boolean; implied: number; pl_net: number | null; match: boolean | null; reason: string };
  };
  full?: TbFull; warnings: string[]; pending_count: number;
}
export interface TbFullLine {
  name: string; is_group?: boolean; opening: { dr: number; cr: number }; mov_dr: number; mov_cr: number; closing: { dr: number; cr: number };
  children?: TbFullLine[]; explained?: boolean;
}
export interface TbFull {
  groups: TbFullLine[]; extra: TbFullLine | null;
  totals: { opening: { dr: number; cr: number }; mov: { dr: number; cr: number }; closing: { dr: number; cr: number } };
  checks: { movement: { ok: boolean; debit: number; credit: number; unplaced: string[] };
            opening: { ok: boolean; nominal_not_nil: string[]; differs_from_tally: string[]; against_tally: boolean } };
}
export interface TbVoucher { date: string; type: string; number: string; party: string; narration: string; amount: number }
export interface TbCheck { key: 'balanced' | 'groups' | 'profit' | 'movement' | 'opening'; label: string; ok: boolean | null; detail: string }

/** Find by name: a group that matches keeps all its lines; otherwise a group stays with only the lines that match. */
export function findLines<T extends { name: string; children?: { name: string }[] }>(groups: T[], query: string): T[] {
  const q = query.trim().toLowerCase();
  if (!q) return groups;
  const hit = (n: string) => n.toLowerCase().includes(q);
  return groups.flatMap((g) => {
    if (hit(g.name)) return [g];
    const kids = (g.children ?? []).filter((c) => hit(c.name));
    return kids.length ? [{ ...g, children: kids }] : [];
  });
}

const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s);
const amt = (v: number) => (v ? formatINR(v) : '');

/** The four self-checks, in plain words. ok = null means "not compared". */
export function tbChecks(d: TrialBalanceReport): TbCheck[] {
  const b = d.checks.balanced, p = d.checks.profit;
  const extra: TbCheck[] = [];
  if (d.full) {
    const { movement: mv, opening: op } = d.full.checks;
    extra.push({ key: 'movement', label: 'Transactions: every voucher line is in a group', ok: mv.ok,
      detail: mv.ok ? `Debit ${formatINR(mv.debit)} = Credit ${formatINR(mv.credit)} across the period's vouchers` : mv.unplaced.length ? `In no group: ${mv.unplaced.join(', ')}` : `The vouchers do not balance: Debit ${formatINR(mv.debit)}, Credit ${formatINR(mv.credit)}` });
    const why = [...op.nominal_not_nil.map((n) => `${n} should start nil`), ...op.differs_from_tally.map((n) => `${n} differs from Tally's balance the day before`)];
    extra.push({ key: 'opening', label: 'Closing = Opening + Debit − Credit', ok: op.ok,
      detail: op.ok ? `Every line adds up${op.against_tally ? ", and Opening agrees with Tally's balance the day before" : '; income and expense lines start nil'}` : why.join('; ') });
  }
  return [
    { key: 'balanced', label: 'Debit = Credit', ok: b.ok,
      detail: b.ok ? `Debit ${formatINR(b.debit)} = Credit ${formatINR(b.credit)}${d.extra ? `, with the ${d.extra.name.toLowerCase()} shown on its own` : ''}`
        : `Debit and Credit differ by ${formatINR(Math.abs(b.difference))}. Compare with Tally's Trial Balance.` },
    { key: 'groups', label: 'Every group = its lines', ok: d.checks.groups.ok,
      detail: d.checks.groups.ok ? 'Each group total equals the lines listed under it' : `Does not add up: ${d.checks.groups.bad.join(', ')}` },
    { key: 'profit', label: 'Profit agrees with Profit & Loss', ok: p.checked ? !!p.match : null,
      detail: p.checked ? `Income less expenses ${formatINR(p.implied)} ${p.match ? '=' : '≠'} Profit & Loss ${formatINR(p.pl_net ?? 0)}` : `Not compared. ${p.reason}` },
    ...extra,
  ];
}

const Toggle: React.FC<{ name: string; open: boolean; onClick: () => void }> = ({ name, open, onClick }) => (
  <button type="button" aria-expanded={open} aria-label={`${open ? 'Hide' : 'Show'} ${name}`} onClick={onClick} className="mr-1 shrink-0 rounded p-0.5 align-middle text-text-muted hover:bg-surface-raised hover:text-text">
    {open ? <ChevronDown className="w-4 h-4" aria-hidden="true" /> : <ChevronRight className="w-4 h-4" aria-hidden="true" />}
  </button>);

const Row: React.FC<{ label: string; dr: number; cr: number; level: 0 | 1; tone?: string; tag?: string; kids?: boolean; isOpen?: boolean; onToggle?: () => void }> = ({ label, dr, cr, level, tone, tag, kids, isOpen, onToggle }) => (
  <tr className={`${level === 0 ? 'font-semibold text-text' : 'text-text-muted'} ${tone ?? ''}`}>
    <td className={`py-1.5 pr-3 ${level === 0 ? 'pl-3' : 'pl-11'}`}>
      {level === 0 && (kids ? <Toggle name={label} open={!!isOpen} onClick={onToggle!} /> : <span className="inline-block w-6" />)}
      {label}{tag && <span className="ml-2 rounded-md bg-primary/10 px-2 py-0.5 text-xs font-bold text-primary">{tag}</span>}
    </td>
    <td className="py-1.5 px-3 text-right font-mono tabular-nums w-40">{amt(dr)}</td>
    <td className="py-1.5 pl-3 pr-4 text-right font-mono tabular-nums w-40">{amt(cr)}</td>
  </tr>
);

const FullRow: React.FC<{ r: TbFullLine; level: 0 | 1; tone?: string; onOpen?: (r: TbFullLine) => void; active?: boolean; tag?: string; kids?: boolean; isOpen?: boolean; onToggle?: () => void }> = ({ r, level, tone, onOpen, active, tag, kids, isOpen, onToggle }) => {
  const cells = [r.opening.dr, r.opening.cr, r.mov_dr, r.mov_cr, r.closing.dr, r.closing.cr];
  return (
    <tr className={`${level === 0 ? 'font-semibold text-text' : 'text-text-muted'} ${tone ?? ''} ${active ? 'bg-primary/10' : ''}`}>
      <td className={`py-1.5 pr-3 ${level === 0 ? 'pl-3' : 'pl-11'}`}>
        {level === 0 && (kids ? <Toggle name={r.name} open={!!isOpen} onClick={onToggle!} /> : <span className="inline-block w-6" />)}
        {onOpen ? <button type="button" onClick={() => onOpen(r)} aria-label={`Vouchers of ${r.name}`} className="text-left hover:text-primary hover:underline">{r.name}</button> : r.name}
        {tag && <span className="ml-2 rounded-md bg-primary/10 px-2 py-0.5 text-xs font-bold text-primary">{tag}</span>}
      </td>
      {cells.map((v, i) => <td key={i} className={`py-1.5 px-2 text-right font-mono tabular-nums whitespace-nowrap ${i % 2 === 0 ? 'border-l border-border' : ''}`}>{amt(v)}</td>)}
    </tr>
  );
};

/** The vouchers behind one line, with a proof that Opening + Debit - Credit = Closing. */
const Drill: React.FC<{ line: TbFullLine; company: string; from: string; to: string; onClose: () => void }> = ({ line, company, from, to, onClose }) => {
  const q = useQuery<{ vouchers: TbVoucher[] }>({
    queryKey: ['tb-vouchers', company, from, to, line.name],
    queryFn: async () => (await api.get('/reports/profit-loss/vouchers', { params: { company, date_from: from, date_to: to, name: line.name } })).data,
    retry: false,
  });
  const [shown, setShown] = useState(VOUCHERS_AT_A_TIME);                  // a big group has tens of thousands: draw them in pages
  const side = (p: { dr: number; cr: number }) => (p.dr ? `${formatINR(p.dr)} Dr` : p.cr ? `${formatINR(p.cr)} Cr` : '0.00');
  return (
    <section aria-label={`Vouchers of ${line.name}`} className="bg-surface border border-border rounded-xl overflow-x-auto">
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-border">
        <h2 className="text-sm font-bold text-text">{line.name} <span className="ml-2 text-xs font-semibold text-text-muted">vouchers in the period</span></h2>
        <button type="button" onClick={onClose} aria-label="Close vouchers" className="p-1 rounded hover:bg-surface-raised"><X className="w-4 h-4" /></button>
      </div>
      {q.isFetching && <div className="px-4 py-3 text-sm text-text-muted">Reading the vouchers from Tally Prime...</div>}
      {q.isError && <div role="alert" className="px-4 py-3 text-sm text-error">Could not read the vouchers.</div>}
      {q.data && (
        <table className="w-full text-sm min-w-[560px]">
          <thead><tr className="bg-surface-raised text-xs font-bold uppercase tracking-wide text-text-muted">
            <th className="text-left py-2 pl-4">Date</th><th className="text-left py-2">Type</th><th className="text-left py-2">No.</th><th className="text-left py-2">Party / narration</th>
            <th className="text-right py-2 px-3">Debit (₹)</th><th className="text-right py-2 pl-3 pr-4">Credit (₹)</th></tr></thead>
          <tbody>
            {q.data.vouchers.slice(0, shown).map((v, i) => (
              <tr key={i} className="text-text-muted">
                <td className="py-1.5 pl-4 whitespace-nowrap">{dmy(v.date)}</td><td className="py-1.5">{v.type}</td><td className="py-1.5">{v.number}</td><td className="py-1.5">{v.party || v.narration}</td>
                <td className="py-1.5 px-3 text-right font-mono tabular-nums">{v.amount < 0 ? formatINR(-v.amount) : ''}</td>
                <td className="py-1.5 pl-3 pr-4 text-right font-mono tabular-nums">{v.amount > 0 ? formatINR(v.amount) : ''}</td></tr>))}
            {q.data.vouchers.length === 0 && <tr><td colSpan={6} className="px-4 py-3 text-text-muted">No vouchers in this period.</td></tr>}
          </tbody>
        </table>)}
      {q.data && q.data.vouchers.length > shown && (
        <button type="button" data-testid="more-vouchers" onClick={() => setShown((n) => n + VOUCHERS_AT_A_TIME)} className="m-3 rounded-lg border border-border px-4 py-2 text-sm text-text-muted hover:text-text">
          Showing {shown.toLocaleString('en-IN')} of {q.data.vouchers.length.toLocaleString('en-IN')} vouchers · show {Math.min(VOUCHERS_AT_A_TIME, q.data.vouchers.length - shown).toLocaleString('en-IN')} more
        </button>
      )}
      <p data-testid="proof" className="px-4 py-2.5 text-xs text-text-muted border-t border-border">
        Proof: Opening {side(line.opening)} + Debit {formatINR(line.mov_dr)} − Credit {formatINR(line.mov_cr)} = <b className="text-text">Closing {side(line.closing)}</b>
      </p>
    </section>
  );
};

const SHORT: Record<string, string> = { balanced: 'Debit = Credit', groups: 'groups add up', profit: 'profit agrees', movement: 'every voucher line is in a group', opening: 'opening adds up' };
const PRESETS: { key: Preset; label: string }[] = [{ key: 'fy', label: 'This FY' }, { key: 'this', label: 'This month' }, { key: 'last', label: 'Last month' }, { key: 'quarter', label: 'This quarter' }];

/** The Trial Balance (closing Debit / Credit) as in Tally Prime, read from Tally's own report, with self-checks. */
export const TrialBalancePage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { companies, company, setCompany } = useCompanies();
  const [preset, setPreset] = useState<Preset | 'custom'>('fy');
  const [[from, to], setRange] = useState<[string, string]>(() => period('fy'));
  const [showZero, setShowZero] = useState(false);
  const [lines, setLinesState] = useState<'closed' | 'open'>(() => stored('tf_tb_lines', ['closed', 'open'] as const, 'closed'));
  const [ledgers, setLedgers] = useState(true);
  const [openGroups, toggleGroup, closeAll] = useOpenSet();
  const setLines = (v: 'closed' | 'open') => { setLinesState(v); remember('tf_tb_lines', v); closeAll(); };
  const [search, setSearch] = useState('');
  const [view, setViewState] = useState<'closing' | 'full'>(() => stored('tf_tb_view', ['closing', 'full'] as const, 'closing'));
  const setView = (v: 'closing' | 'full') => { setViewState(v); remember('tf_tb_view', v); setOpen(null); };
  const [open, setOpen] = useState<TbFullLine | null>(null);
  const allowed = hasPermission('reports');
  const { error } = useToast();
  const [busy, setBusy] = useState<'' | 'xlsx' | 'pdf'>('');

  const q = useQuery<TrialBalanceReport>({
    queryKey: ['trial-balance', company, from, to, view],
    queryFn: async () => (await api.get('/reports/trial-balance', { params: { company, date_from: from, date_to: to, view } })).data,
    enabled: allowed && !!company && !!from && !!to, retry: false,
  });
  const d = q.data;
  const checks = useMemo(() => (d ? tbChecks(d) : []), [d]);
  const exportAs = async (format: 'xlsx' | 'pdf') => {
    setBusy(format);
    try { await downloadFile('/reports/trial-balance', { company, date_from: from, date_to: to, format, view, detail: ledgers ? 'detailed' : 'condensed', show_zero: showZero }, `Trial_Balance.${format}`); }
    catch (e) { error('Download failed', await downloadError(e, `Could not make the ${format === 'xlsx' ? 'Excel file' : 'PDF'}.`)); }
    finally { setBusy(''); }
  };
  const choose = (k: string) => { setPreset(k as Preset); setRange(period(k as Preset)); };
  if (!allowed) return <div className="p-8 text-center text-text-muted">The Trial Balance needs the Reports permission.</div>;
  const strip: ReportCheck[] = checks.map((c) => ({ ...c, short: SHORT[c.key] }));
  const searching = search.trim() !== '';
  const found = d ? findLines(d.groups, search) : [];
  const foundFull = d?.full ? findLines(d.full.groups, search) : [];
  const nameHit = (n: string) => n.toLowerCase().includes(search.trim().toLowerCase());
  const openAll = lines === 'open' || searching;                      // a search shows the matching ledgers inside their groups
  const isOpen = (name: string) => openAll || openGroups.has(name);
  const keep = (l: TbLine) => showZero || l.dr !== 0 || l.cr !== 0;
  return (
    <div className="space-y-4">
      <ReportHeader icon={Sigma} title="Trial Balance" companies={companies} company={company} onCompany={setCompany}
        subtitle={`Closing Debit and Credit as in Tally Prime${d ? ` · ${dmy(d.date_from)} to ${dmy(d.date_to)}` : ''}`}>
        <DateMenu title="Period" valueLabel={preset === 'custom' ? `${dmy(from)} – ${dmy(to)}` : PRESETS.find((x) => x.key === preset)!.label}
          options={PRESETS} selected={preset} onPick={choose}
          dates={[{ label: 'From', value: from, onChange: (v) => { setPreset('custom'); setRange([v, to]); } }, { label: 'To', value: to, onChange: (v) => { setPreset('custom'); setRange([from, v]); } }]} />
        <ViewMenu showZero={showZero} onShowZero={setShowZero} choices={[
          { title: 'Layout', value: view, onPick: (k) => setView(k as 'closing' | 'full'), options: [{ key: 'closing', label: 'Closing only' }, { key: 'full', label: 'Full CA view (Opening, Transactions, Closing)' }] },
          { title: 'Groups', value: lines, onPick: (k) => setLines(k as 'closed' | 'open'), options: [{ key: 'closed', label: 'Closed (click to open)' }, { key: 'open', label: 'All open (with ledgers)' }] }]} />
        <DownloadMenu busy={busy} disabled={!d} ledgers={ledgers} onLedgers={setLedgers} onExport={exportAs} />
      </ReportHeader>
      {from > to && <div className="text-sm text-error">The From date must be on or before the To date.</div>}

      {q.isFetching && !d && <div className="text-sm text-text-muted p-8 text-center">Reading the Trial Balance from Tally Prime...</div>}
      {q.isError && <div role="alert" className="text-sm text-error p-4 border border-error/30 rounded-xl bg-error/5">{(q.error as any)?.response?.data?.detail || 'Could not read the Trial Balance from Tally Prime.'}</div>}

      {d && (
        <>
          {d.pending_count > 0 && (
            <div role="status" data-testid="tb-pending" className="flex items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-text">
              <AlertTriangle className="w-4 h-4 text-warn shrink-0" /> {d.pending_count} {d.pending_count === 1 ? 'entry is' : 'entries are'} in Pending and not in Tally yet, so {d.pending_count === 1 ? 'it is' : 'they are'} left out of this Trial Balance.</div>)}
          {d.warnings.map((w, i) => (
            <div key={i} role="status" className="flex items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-text"><AlertTriangle className="w-4 h-4 text-warn shrink-0" /> {w}</div>))}

          <div className="flex flex-wrap items-stretch gap-3">
            <label className="relative flex min-w-[14rem] flex-1 items-center">
              <Search className="w-4 h-4 absolute left-3 text-text-muted pointer-events-none" aria-hidden="true" />
              <input type="search" aria-label="Find a ledger" placeholder="Find a ledger or group" value={search} onChange={(e) => setSearch(e.target.value)}
                className="w-full bg-surface border border-border rounded-xl pl-9 pr-3 py-3 text-sm text-text focus:outline-none focus:border-primary" /></label>
            {([['Debit total', d.cards.debit], ['Credit total', d.cards.credit]] as const).map(([label, v]) => (
              <div key={label} className={`rounded-xl border bg-surface px-5 py-2 ${d.cards.difference === 0 ? 'border-border' : 'border-error/50'}`}>
                <div className="text-xs text-text-muted">{label}</div><div className={`font-mono text-xl font-bold tabular-nums ${d.cards.difference === 0 ? 'text-text' : 'text-error'}`}>{formatINR(v)}</div></div>))}
          </div>
          <ChecksStrip checks={strip} alertTestId="tb-warning" advice="Compare with Tally's Trial Balance before relying on these figures." />

          {view === 'full' && d.full ? (
            <section aria-label="Trial Balance (Opening, Transactions, Closing)" className="bg-surface border border-border rounded-xl overflow-x-auto">
              <h2 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Trial Balance <span className="ml-2 text-xs font-semibold text-text-muted">{dmy(d.date_from)} to {dmy(d.date_to)} · one net balance per line, click a name for its vouchers</span></h2>
              <p data-testid="full-note" className="px-4 py-2 text-xs text-text-muted border-b border-border">Each line shows one net balance (Debit or Credit), so these Debit and Credit totals can be smaller than in Closing only. The difference between them stays the same.</p>
              <table className="w-full text-sm min-w-[860px]">
                <thead>
                  <tr className="bg-surface-raised text-xs font-bold uppercase tracking-wide text-text-muted">
                    <th rowSpan={2} className="text-left py-2 pl-4 align-bottom">Particulars</th>
                    <th colSpan={2} className="py-1.5 border-l border-border">Opening</th><th colSpan={2} className="py-1.5 border-l border-border">Transactions</th><th colSpan={2} className="py-1.5 border-l border-border">Closing</th></tr>
                  <tr className="bg-surface-raised text-xs font-bold text-text-muted">
                    {['Debit', 'Credit', 'Debit', 'Credit', 'Debit', 'Credit'].map((h, i) => <th key={i} className={`text-right py-1.5 px-2 ${i % 2 === 0 ? 'border-l border-border' : ''}`}>{h}</th>)}</tr>
                </thead>
                <tbody>
                  {foundFull.filter((g) => showZero || g.opening.dr || g.opening.cr || g.mov_dr || g.mov_cr || g.closing.dr || g.closing.cr).map((g) => (
                    <React.Fragment key={g.name}>
                      <FullRow r={g} level={0} onOpen={setOpen} active={open?.name === g.name} kids={(g.children ?? []).length > 0} isOpen={isOpen(g.name)} onToggle={() => toggleGroup(g.name)} />
                      {isOpen(g.name) && (g.children ?? []).filter((c) => showZero || c.opening.dr || c.opening.cr || c.mov_dr || c.mov_cr || c.closing.dr || c.closing.cr)
                        .map((c) => <FullRow key={`${g.name}/${c.name}`} r={c} level={1} onOpen={setOpen} active={open?.name === c.name} />)}
                    </React.Fragment>))}
                  {d.full.extra && (!searching || nameHit(d.full.extra.name)) && <FullRow r={d.full.extra} level={0} tone={d.full.extra.explained ? 'text-warn' : 'text-error'} tag={d.full.extra.explained ? 'explained' : undefined} />}
                </tbody>
                <tfoot><tr className="font-bold border-t border-border bg-surface-raised">
                  <td className="py-2 pl-4">Grand Total</td>
                  {[d.full.totals.opening.dr, d.full.totals.opening.cr, d.full.totals.mov.dr, d.full.totals.mov.cr, d.full.totals.closing.dr, d.full.totals.closing.cr].map((v, i) => (
                    <td key={i} data-testid={`full-total-${i}`} className={`py-2 px-2 text-right font-mono tabular-nums ${i % 2 === 0 ? 'border-l border-border' : ''}`}>{formatINR(v)}</td>))}
                </tr></tfoot>
              </table>
            </section>
          ) : (
          <section aria-label="Trial Balance" className="bg-surface border border-border rounded-xl overflow-x-auto">
            <h2 className="px-4 py-2.5 text-sm font-bold text-text border-b border-border">Trial Balance <span className="ml-2 text-xs font-semibold text-text-muted">{dmy(d.date_from)} to {dmy(d.date_to)}</span></h2>
            <table className="w-full text-sm min-w-[520px]">
              <thead><tr className="bg-surface-raised text-xs font-bold uppercase tracking-wide text-text-muted">
                <th className="text-left py-2 pl-4">Particulars</th><th className="text-right py-2 px-3">Debit (₹)</th><th className="text-right py-2 pl-3 pr-4">Credit (₹)</th></tr></thead>
              <tbody>
                {found.filter(keep).map((g) => (
                  <React.Fragment key={g.name}>
                    <Row label={g.name} dr={g.dr} cr={g.cr} level={0} kids={g.children.filter(keep).length > 0} isOpen={isOpen(g.name)} onToggle={() => toggleGroup(g.name)} />
                    {isOpen(g.name) && g.children.filter(keep).map((c) => <Row key={`${g.name}/${c.name}`} label={c.name} dr={c.dr} cr={c.cr} level={1} />)}
                  </React.Fragment>))}
                {d.extra && (!searching || nameHit(d.extra.name)) && <Row label={d.extra.name} dr={d.extra.dr} cr={d.extra.cr} level={0} tone={d.extra.explained ? 'text-warn' : 'text-error'} tag={d.extra.explained ? 'explained' : undefined} />}
              </tbody>
              <tfoot><tr className="font-bold border-t border-border bg-surface-raised">
                <td className="py-2 pl-4">Grand Total</td>
                <td className="py-2 px-3 text-right font-mono tabular-nums" data-testid="total-debit">{formatINR(d.totals.debit)}</td>
                <td className="py-2 pl-3 pr-4 text-right font-mono tabular-nums" data-testid="total-credit">{formatINR(d.totals.credit)}</td></tr></tfoot>
            </table>
          </section>
          )}
          {open && view === 'full' && <Drill line={open} company={company} from={d.date_from} to={d.date_to} onClose={() => setOpen(null)} />}

          {searching && (
            <p role="status" data-testid="tb-found" className="text-xs text-text-muted">
              {(view === 'full' && d.full ? foundFull : found).length === 0
                ? `Nothing named "${search.trim()}" in this Trial Balance.`
                : 'Showing only the matches. Totals and checks are for the whole Trial Balance.'}
              {' '}Tally lists a group's own lines; a ledger inside a sub-group appears under that sub-group.
            </p>)}

        </>
      )}
    </div>
  );
};
