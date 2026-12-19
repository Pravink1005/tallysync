import React, { createContext, useContext, useEffect, useRef, useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronRight, Download, FileText, MinusCircle, XCircle, Check } from 'lucide-react';
import { PageHeader } from '../Common/PageHeader';
import { CompanyOptions } from '../Common/CompanyOptions';
import { formatINR } from '../../utils/formatters';
import type { Row } from '../../pages/ProfitLossPage';

/** The parts the three report screens (Profit & Loss, Trial Balance, Balance Sheet) share: one header, three small menus,
 *  one line of checks, and statement rows whose groups open and close. */

// ---------------------------------------------------------------------------------------------------- remembered choices
export function stored<T extends string>(key: string, ok: readonly T[], dflt: T): T {
  try { const v = localStorage.getItem(key); return v && (ok as readonly string[]).includes(v) ? (v as T) : dflt; } catch { return dflt; }
}
export function remember(key: string, value: string) { try { localStorage.setItem(key, value); } catch { /* private mode: the choice just is not kept */ } }

// ---------------------------------------------------------------------------------------------------- menus
const MenuCtx = createContext<{ close: () => void }>({ close: () => {} });

export const Menu: React.FC<{ label: React.ReactNode; primary?: boolean; disabled?: boolean; icon?: React.ReactNode; testId?: string; children: React.ReactNode }> = ({ label, primary, disabled, icon, testId, children }) => {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', away); document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc); };
  }, [open]);
  return (
    <div className="relative" ref={ref}>
      <button type="button" aria-expanded={open} aria-haspopup="true" disabled={disabled} data-testid={testId} onClick={() => setOpen((o) => !o)}
        className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border text-sm font-semibold whitespace-nowrap disabled:opacity-50 ${primary ? 'bg-primary border-primary text-white hover:bg-primary-hover' : 'bg-surface border-border text-text hover:bg-surface-raised'}`}>
        {icon}{label}<ChevronDown className="w-3.5 h-3.5 opacity-70" aria-hidden="true" />
      </button>
      {open && (
        <div className="absolute right-0 z-30 mt-1.5 min-w-[15rem] max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-surface p-1.5 shadow-xl">
          <MenuCtx.Provider value={{ close: () => setOpen(false) }}>{children}</MenuCtx.Provider>
        </div>)}
    </div>
  );
};

export const MenuHeading: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <div className="px-3 pt-2 pb-1 text-3xs font-bold uppercase tracking-wide text-text-muted">{children}</div>);
export const MenuRule: React.FC = () => <hr className="my-1.5 border-border" />;

export const MenuItem: React.FC<{ label: string; active?: boolean; keepOpen?: boolean; onClick: () => void; icon?: React.ReactNode }> = ({ label, active, keepOpen, onClick, icon }) => {
  const { close } = useContext(MenuCtx);
  return (
    <button type="button" aria-pressed={active} onClick={() => { onClick(); if (!keepOpen) close(); }}
      className={`flex w-full items-center justify-between gap-6 rounded-lg px-3 py-2 text-left text-sm ${active ? 'bg-primary/10 font-bold text-primary' : 'text-text hover:bg-surface-raised'}`}>
      <span className="inline-flex items-center gap-2">{icon}{label}</span>{active && <Check className="w-4 h-4" aria-hidden="true" />}
    </button>
  );
};

export const MenuToggle: React.FC<{ label: string; checked: boolean; onChange: (v: boolean) => void }> = ({ label, checked, onChange }) => (
  <label className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm text-text hover:bg-surface-raised">
    <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} /> {label}
  </label>);

// ---------------------------------------------------------------------------------------------------- header
export const ReportHeader: React.FC<{
  icon: React.ComponentProps<typeof PageHeader>['icon']; title: string; subtitle: React.ReactNode;
  companies: string[]; company: string; onCompany: (c: string) => void; children: React.ReactNode;
}> = ({ icon, title, subtitle, companies, company, onCompany, children }) => (
  <PageHeader icon={icon} tone="info" title={title} subtitle={subtitle}
    actions={<>
      <select value={company} onChange={(e) => onCompany(e.target.value)} aria-label="Company"
        className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
        {companies.length === 0 && <option value="">No company open in Tally</option>}
        <CompanyOptions companies={companies} />
      </select>
      {children}
    </>} />
);

// ---------------------------------------------------------------------------------------------------- Period / As on
export const DateMenu: React.FC<{
  title: string; valueLabel: string; options: { key: string; label: string }[]; selected: string; onPick: (key: string) => void;
  dates: { label: string; value: string; onChange: (v: string) => void }[];
}> = ({ title, valueLabel, options, selected, onPick, dates }) => (
  <Menu label={valueLabel} testId={`menu-${title.toLowerCase().replace(/\s+/g, '-')}`}>
    {options.map((o) => <MenuItem key={o.key} label={o.label} active={selected === o.key} onClick={() => onPick(o.key)} />)}
    <MenuRule /><MenuHeading>Custom dates</MenuHeading>
    <div className="flex flex-wrap items-end gap-2 px-3 pb-2">
      {dates.map((d) => (
        <label key={d.label} className="flex flex-col gap-1 text-xs font-bold text-text-muted">{d.label}
          <input type="date" aria-label={d.label} value={d.value} onChange={(e) => d.onChange(e.target.value)} className="bg-surface border border-border rounded-lg px-2 py-1.5 text-sm font-normal text-text" /></label>))}
    </div>
  </Menu>
);

// ---------------------------------------------------------------------------------------------------- View
export interface ViewChoice { title: string; value: string; options: { key: string; label: string }[]; onPick: (key: string) => void }
export const ViewMenu: React.FC<{ choices: ViewChoice[]; showZero: boolean; onShowZero: (v: boolean) => void }> = ({ choices, showZero, onShowZero }) => (
  <Menu label="View" testId="menu-view">
    {choices.map((c, i) => (
      <React.Fragment key={c.title}>
        {i > 0 && <MenuRule />}
        <MenuHeading>{c.title}</MenuHeading>
        {c.options.map((o) => <MenuItem key={o.key} label={o.label} active={c.value === o.key} onClick={() => c.onPick(o.key)} />)}
      </React.Fragment>))}
    <MenuRule />
    <MenuToggle label="Show ₹0 ledgers" checked={showZero} onChange={onShowZero} />
  </Menu>
);

// ---------------------------------------------------------------------------------------------------- Download
export const DownloadMenu: React.FC<{
  busy: '' | 'xlsx' | 'pdf'; disabled: boolean; ledgers: boolean; onLedgers: (v: boolean) => void; onExport: (f: 'xlsx' | 'pdf') => void;
}> = ({ busy, disabled, ledgers, onLedgers, onExport }) => (
  <Menu label={busy ? 'Making...' : 'Download'} primary disabled={disabled || !!busy} icon={<Download className="w-4 h-4" aria-hidden="true" />} testId="menu-download">
    <MenuItem label="Excel (.xlsx)" onClick={() => onExport('xlsx')} icon={<FileText className="w-4 h-4 opacity-60" aria-hidden="true" />} />
    <MenuItem label="PDF" onClick={() => onExport('pdf')} icon={<FileText className="w-4 h-4 opacity-60" aria-hidden="true" />} />
    <MenuRule />
    <MenuToggle label="Include ledger lines" checked={ledgers} onChange={onLedgers} />
    <p className="px-3 pb-2 text-xs text-text-muted">The file uses the layout and the ₹0 choice you made in View.</p>
  </Menu>
);

// ---------------------------------------------------------------------------------------------------- one line of checks
export interface ReportCheck { key: string; label: string; short?: string; ok: boolean | null; detail: string }

/** Quiet and green when all is well; red, open and specific when a check fails; grey when nothing could be compared. */
export const ChecksStrip: React.FC<{ checks: ReportCheck[]; alertTestId?: string; advice: string }> = ({ checks, alertTestId, advice }) => {
  const [open, setOpen] = useState(false);
  const failed = checks.filter((c) => c.ok === false);
  const passed = checks.filter((c) => c.ok === true);
  const skipped = checks.filter((c) => c.ok === null);
  const bad = failed.length > 0;
  const shown = bad || open;
  const tone = bad ? 'border-error/40 bg-error/10 text-error' : passed.length === 0 ? 'border-border bg-surface-raised text-text-muted' : 'border-success/40 bg-success/10 text-success';
  const Icon = bad ? XCircle : passed.length === 0 ? MinusCircle : CheckCircle2;
  const text = bad ? `${failed.length} ${failed.length === 1 ? 'check needs' : 'checks need'} attention`
    : passed.length === 0 ? `Not compared: ${skipped.map((c) => c.short ?? c.label).join(', ')}`
    : `${skipped.length ? 'Checks passed' : 'All checks passed'} · ${passed.map((c) => c.short ?? c.label).join(', ')}${skipped.length ? ` · not compared: ${skipped.map((c) => c.short ?? c.label).join(', ')}` : ''}`;
  return (
    <div data-testid="checks-strip" data-state={bad ? 'bad' : passed.length === 0 ? 'none' : 'ok'} role={bad ? 'alert' : 'status'} className={`rounded-xl border px-4 py-2.5 text-sm ${tone}`}>
      <div className="flex items-start justify-between gap-3">
        <span className="flex items-start gap-2 font-semibold" data-testid={bad ? alertTestId : undefined}><Icon className="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" /> {text}</span>
        {!bad && (
          <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="shrink-0 text-xs font-semibold text-text-muted hover:text-text">
            Details {open ? '▴' : '▾'}</button>)}
      </div>
      <ul aria-label="Checks" hidden={!shown} className="mt-2 space-y-1.5 text-sm text-text">
        {checks.map((c) => {
          const [I, cls] = c.ok === true ? [CheckCircle2, 'text-success'] : c.ok === false ? [XCircle, 'text-error'] : [MinusCircle, 'text-text-muted'];
          return (
            <li key={c.key} data-testid={`check-${c.key}`} data-ok={String(c.ok)} className="flex items-start gap-2">
              <I className={`w-4 h-4 mt-0.5 shrink-0 ${cls}`} aria-hidden="true" />
              <span><b>{c.label}.</b> <span className="text-text-muted break-words">{c.detail}</span></span>
            </li>);
        })}
      </ul>
      {bad && <p className="mt-2 text-xs text-text">{advice}</p>}
    </div>
  );
};

// ---------------------------------------------------------------------------------------------------- statement rows that open and close
export interface ShownRow { row: Row; hasKids: boolean; isOpen: boolean }

/** The server sends flat rows: a level-0 heading followed by its level-1 ledger lines. Show a group's lines only when it is open. */
export function collapseRows(rows: Row[], open: ReadonlySet<string>, openAll: boolean): ShownRow[] {
  const out: ShownRow[] = [];
  let head = '';
  rows.forEach((r, i) => {
    if (r.level === 0) {
      head = r.key;
      const hasKids = rows[i + 1]?.level === 1;
      out.push({ row: r, hasKids, isOpen: hasKids && (openAll || open.has(r.key)) });
    } else if (openAll || open.has(head)) out.push({ row: r, hasKids: false, isOpen: false });
  });
  return out;
}

export function useOpenSet(): [Set<string>, (key: string) => void, () => void] {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (k: string) => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  return [open, toggle, () => setOpen(new Set())];
}

export const Chevron: React.FC<{ open: boolean; label: string; onClick: () => void }> = ({ open, label, onClick }) => (
  <button type="button" aria-expanded={open} aria-label={`${open ? 'Hide' : 'Show'} ${label}`} onClick={onClick} className="shrink-0 rounded p-0.5 text-text-muted hover:bg-surface-raised hover:text-text">
    {open ? <ChevronDown className="w-4 h-4" aria-hidden="true" /> : <ChevronRight className="w-4 h-4" aria-hidden="true" />}
  </button>);

/** One side of a statement (Profit & Loss, Balance Sheet): its rows, groups that open on a click, and the total. */
export const StatementColumn: React.FC<{
  title: string; rows: Row[]; total?: number; totalTestId?: string; amountHeading?: string; empty?: string;
  open: ReadonlySet<string>; openAll: boolean; onToggle: (key: string) => void; onDrill?: (name: string, row: Row) => void; tags?: Record<string, string>;
}> = ({ title, rows, total, totalTestId, amountHeading = 'Amount (₹)', empty = 'Nothing here.', open, openAll, onToggle, onDrill, tags }) => {
  const shown = collapseRows(rows, open, openAll);
  return (
    <div className="min-w-0">
      <div className="flex justify-between px-4 py-2 text-xs font-bold uppercase tracking-wide text-text-muted bg-surface-raised border-b border-border"><span>{title}</span><span>{amountHeading}</span></div>
      <ul>
        {shown.map(({ row: r, hasKids, isOpen }) => (
          <li key={r.key} className={`flex items-center justify-between gap-3 px-4 py-1.5 text-sm ${r.level === 0 ? 'font-semibold text-text' : 'text-text-muted pl-11'} ${r.tone === 'good' ? 'text-success' : r.tone === 'bad' ? 'text-error' : r.tone === 'warn' ? 'text-warn' : ''} ${r.tone === 'total' ? 'border-t border-border bg-surface-raised' : ''}`}>
            <span className="flex min-w-0 items-center gap-1">
              {r.level === 0 && (hasKids ? <Chevron open={isOpen} label={r.label} onClick={() => onToggle(r.key)} /> : <span className="w-5 shrink-0" />)}
              {r.drill && onDrill ? (
                <button type="button" onClick={() => onDrill(r.drill!, r)} aria-label={`Vouchers of ${r.drill}`} className="flex items-center gap-1 text-left hover:text-primary hover:underline min-w-0">
                  <span className="truncate">{r.label}</span><ChevronRight className="w-3 h-3 shrink-0 opacity-50" aria-hidden="true" /></button>
              ) : <span className="truncate">{r.label}</span>}
              {tags?.[r.key] && <span className="ml-1 shrink-0 rounded-md bg-primary/10 px-2 py-0.5 text-xs font-bold text-primary">{tags[r.key]}</span>}
            </span>
            <span className="font-mono tabular-nums shrink-0">{formatINR(r.amount)}</span>
          </li>))}
        {shown.length === 0 && <li className="px-4 py-3 text-sm text-text-muted">{empty}</li>}
      </ul>
      {total != null && <div className="flex justify-between px-4 py-2 text-sm font-bold border-t border-border bg-surface-raised"><span>Total</span><span className="font-mono tabular-nums" data-testid={totalTestId}>{formatINR(total)}</span></div>}
    </div>
  );
};
