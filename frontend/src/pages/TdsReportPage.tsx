import React, { useMemo, useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { AlertCircle, AlertTriangle, BadgePercent, Download, Search, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import api from '../services/api';
import type { TdsReport, TdsSectionsResponse } from '../types';
import { formatINR } from '../utils/formatters';
import { downloadError, downloadFile } from '../utils/download';

const input = 'bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary';
const th = 'text-left px-3 py-2 font-bold';
const dmy = (d: string) => (/^\d{4}-\d{2}-\d{2}$/.test(d) ? `${d.slice(8, 10)}-${d.slice(5, 7)}-${d.slice(0, 4)}` : d);

type Tab = 'register' | 'pans' | 'sections' | 'exceptions' | 'rules';
const TABS: [Tab, string][] = [['register', 'Register'], ['pans', 'By PAN'], ['sections', 'Section x month'], ['exceptions', 'Exceptions'], ['rules', 'Rules used']];
const OUTCOMES: [string, string][] = [['', 'All outcomes'], ['DEDUCTED', 'Deducted'], ['BELOW_THRESHOLD', 'Below threshold'], ['EXEMPT', 'Exempt'], ['NOT_APPLICABLE', 'Not applicable']];
const OUTCOME_COLOR: Record<string, string> = { DEDUCTED: 'text-primary', BELOW_THRESHOLD: 'text-text-muted', EXEMPT: 'text-green-600', NOT_APPLICABLE: 'text-text-muted' };

const Card: React.FC<{ label: string; value: React.ReactNode; hint?: string; tone?: string }> = ({ label, value, hint, tone }) => (
  <div className="rounded-xl border border-border bg-surface p-3.5">
    <div className="text-2xs uppercase tracking-wider text-text-muted font-bold">{label}</div>
    <div className={`text-lg font-bold font-mono mt-0.5 ${tone || 'text-text'}`}>{value}</div>
    {hint && <div className="text-2xs text-text-muted mt-0.5">{hint}</div>}
  </div>
);

/** TDS register for the accountant / CA: every bill's decision and reason, per PAN, per section and month, exceptions, rules used; Excel download. */
export const TdsReportPage: React.FC = () => {
  const { hasPermission, selectedCompany } = useAuth();
  const { error } = useToast();
  const allowed = hasPermission('reports');
  const [taxYear, setTaxYear] = useState('');
  const [q, setQ] = useState('');
  const [outcome, setOutcome] = useState('');
  const [sectionId, setSectionId] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [pan, setPan] = useState('');
  const [tab, setTab] = useState<Tab>('register');
  const [open, setOpen] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  const params = useMemo(() => ({
    company: selectedCompany, ...(taxYear ? { tax_year: taxYear } : {}), ...(pan ? { pan } : {}), ...(q.trim() ? { supplier: q.trim() } : {}),
    ...(sectionId ? { section_id: Number(sectionId) } : {}), ...(outcome ? { outcome } : {}), ...(from ? { date_from: from } : {}), ...(to ? { date_to: to } : {}),
  }), [selectedCompany, taxYear, pan, q, sectionId, outcome, from, to]);

  const { data, isLoading, isError } = useQuery<TdsReport>({
    queryKey: ['tds-report', params],
    queryFn: async () => (await api.get<TdsReport>('/tds/report', { params })).data,
    enabled: allowed && !!selectedCompany,
    staleTime: 0,
    placeholderData: keepPreviousData, // keep the table on screen while a changed filter loads
  });
  const sections = useQuery<TdsSectionsResponse>({
    queryKey: ['tds-sections'],
    queryFn: async () => (await api.get<TdsSectionsResponse>('/tds/sections')).data,
    enabled: allowed,
    staleTime: 60000,
  });

  const download = async () => {
    setDownloading(true);
    try {
      await downloadFile('/tds/report.xlsx', params, `TDS_Register_${selectedCompany}_${data?.tax_year ?? ''}.xlsx`);
    } catch (e) {
      error('Download failed', await downloadError(e, 'The TDS workbook could not be created.'));
    } finally {
      setDownloading(false);
    }
  };

  if (!allowed) {
    return (
      <div className="p-8 text-center bg-surface border border-border rounded-xl shadow-xs">
        <AlertCircle className="w-10 h-10 text-error mx-auto mb-3" />
        <h2 className="text-base font-semibold text-text">Access Restricted</h2>
        <p className="text-text-muted mt-1 text-sm">Your account needs the <code className="font-mono text-primary font-medium">reports</code> permission to see the TDS register.</p>
      </div>
    );
  }

  const drill = (key: string) => { setPan(key); setTab('register'); };
  const filtered = !!(pan || q || sectionId || outcome || from || to);
  const s = data?.summary;
  const deducted = (sections.data?.sections ?? []).filter((x) => x.schedule !== 'EXEMPT');

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-bold text-text flex items-center gap-2">
          <BadgePercent className="w-5 h-5 text-primary" /> TDS register
          <span className="text-xs font-normal text-text-muted">{selectedCompany}</span>
        </h2>
        <button type="button" onClick={download} disabled={downloading || !data}
          className="px-3 py-2 text-xs font-bold text-white bg-primary hover:bg-primary-hover rounded-md disabled:opacity-50 flex items-center gap-1.5">
          <Download className="w-3.5 h-3.5" />{downloading ? 'Preparing...' : 'Download Excel'}
        </button>
      </div>

      <div className="flex flex-wrap items-end gap-2 text-xs">
        <label><span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">Tax year</span>
          <select aria-label="Tax year" className={input} value={taxYear || data?.tax_year || ''} onChange={(e) => setTaxYear(e.target.value)}>
            {(data?.years ?? [data?.tax_year ?? '']).filter(Boolean).map((y) => <option key={y} value={y}>{y}</option>)}
          </select></label>
        <div>
          <span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">Search</span>
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2 top-1/2 -translate-y-1/2 text-text-muted pointer-events-none" />
            <input aria-label="Search supplier, PAN or invoice" className={`${input} pl-7 w-60`} placeholder="Supplier, PAN or invoice no." value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        <label><span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">Section</span>
          <select aria-label="Section" className={`${input} max-w-[16rem]`} value={sectionId} onChange={(e) => setSectionId(e.target.value)}>
            <option value="">All sections</option>
            {deducted.map((x) => <option key={x.id} value={x.id}>{x.category} - {x.serial}</option>)}
          </select></label>
        <label><span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">Outcome</span>
          <select aria-label="Outcome" className={input} value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            {OUTCOMES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
          </select></label>
        <label><span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">From</span>
          <input aria-label="From date" type="date" className={input} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label><span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">To</span>
          <input aria-label="To date" type="date" className={input} value={to} onChange={(e) => setTo(e.target.value)} /></label>
        {filtered && (
          <button type="button" onClick={() => { setPan(''); setQ(''); setSectionId(''); setOutcome(''); setFrom(''); setTo(''); }}
            className="px-3 py-1.5 rounded-md border border-border font-bold text-text-muted hover:text-text">Clear filters</button>
        )}
      </div>
      {pan && (
        <div className="flex items-center gap-2 text-xs">
          <span className="px-2.5 py-1 rounded-full bg-primary/10 text-primary font-bold flex items-center gap-1.5" data-testid="pan-chip">
            PAN {pan.startsWith('name:') ? `(no PAN) ${pan.slice(5)}` : pan}
            <button type="button" aria-label="Remove PAN filter" onClick={() => setPan('')}><X className="w-3 h-3" /></button>
          </span>
        </div>
      )}

      {data && data.unverified_sections > 0 && (
        <div className="flex items-start gap-2 p-3 rounded-md border border-amber-500/40 bg-amber-500/10 text-xs text-text">
          <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" />
          <span><b>{data.unverified_sections} rule{data.unverified_sections === 1 ? '' : 's'} used in this report {data.unverified_sections === 1 ? 'has' : 'have'} not been confirmed by a CA.</b> See the Rules used tab.</span>
        </div>
      )}
      {data?.truncated && <div className="text-xs text-amber-600">Only the first rows are shown. Narrow the filters.</div>}

      {s && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Card label="TDS deducted" value={formatINR(s.tds_total)} hint={`on a base of ${formatINR(s.base_deducted)}`} tone="text-primary" />
          <Card label="Bills" value={s.bills} hint={`${s.with_tds} with TDS, ${s.without_tds} without`} />
          <Card label="Below limit / exempt" value={s.by_outcome.BELOW_THRESHOLD + s.by_outcome.EXEMPT + s.by_outcome.NOT_APPLICABLE} hint="recorded with the reason" />
          <Card label="Exceptions" value={s.exceptions} hint="see the Exceptions tab" tone={s.exceptions ? 'text-amber-600' : 'text-text'} />
        </div>
      )}

      <div className="flex gap-1.5 text-xs border-b border-border" role="tablist">
        {TABS.map(([k, t]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`px-3 py-2 font-bold -mb-px border-b-2 ${tab === k ? 'border-primary text-primary' : 'border-transparent text-text-muted hover:text-text'}`}>
            {t}{k === 'exceptions' && s ? ` (${s.exceptions})` : ''}
          </button>
        ))}
      </div>

      {isError && <div className="text-xs text-rose-600">The TDS report could not be loaded.</div>}
      {isLoading && <div className="text-xs text-text-muted">Loading...</div>}

      {data && tab === 'register' && (
        <div className="overflow-auto border border-border rounded-lg bg-surface">
          <table className="w-full text-xs">
            <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider"><tr>
              <th className={th}>Date</th><th className={th}>Voucher</th><th className={th}>Supplier</th><th className={th}>PAN</th><th className={th}>Invoice</th>
              <th className={`${th} text-right`}>Base</th><th className={`${th} text-right`}>Rate</th><th className={th}>Outcome</th>
              <th className={`${th} text-right`}>TDS</th><th className={`${th} text-right`}>Payable</th></tr></thead>
            <tbody>
              {data.rows.map((r) => (
                <React.Fragment key={r.id}>
                  <tr className="border-t border-border cursor-pointer hover:bg-surface-raised align-top" onClick={() => setOpen(open === r.id ? null : r.id)}>
                    <td className="px-3 py-2 whitespace-nowrap">{dmy(r.date)}</td>
                    <td className="px-3 py-2 whitespace-nowrap font-mono">{r.vch_no ? `${r.vch_type} ${r.vch_no}`.trim() : '-'}</td>
                    <td className="px-3 py-2 font-semibold text-text">{r.supplier}{r.is_override && <span className="ml-1.5 text-2xs text-amber-600 font-bold">override</span>}</td>
                    <td className="px-3 py-2 font-mono">{r.pan || <span className="text-amber-600">none</span>}</td>
                    <td className="px-3 py-2 font-mono">{r.invoice_no}</td>
                    <td className="px-3 py-2 text-right font-mono">{formatINR(r.base)}</td>
                    <td className="px-3 py-2 text-right font-mono">{r.rate ? `${r.rate}%` : '-'}</td>
                    <td className={`px-3 py-2 font-bold ${OUTCOME_COLOR[r.outcome]}`}>{r.outcome_label}</td>
                    <td className="px-3 py-2 text-right font-mono font-bold">{formatINR(r.tds)}</td>
                    <td className="px-3 py-2 text-right font-mono">{formatINR(r.net)}</td>
                  </tr>
                  {open === r.id && (
                    <tr className="bg-surface-raised" data-testid="reason-row"><td colSpan={10} className="px-3 py-2.5 text-text-muted">
                      <div><b className="text-text">Why: </b>{r.reason}</div>
                      <div className="mt-1">{r.section || 'No section'}{r.nature ? `: ${r.nature}` : ''}</div>
                      <div className="mt-1">GST {formatINR(r.gst)} · bill total {formatINR(r.gross)} · this PAN's total {formatINR(r.ytd_before)} before, {formatINR(r.ytd_after)} after · entered by {r.created_by}{r.posted_at ? ` on ${r.posted_at}` : ''}{r.pending ? ' · waiting for Tally' : ''}</div>
                      {r.override_reason && <div className="mt-1 text-amber-700">Rate changed: {r.override_reason}</div>}
                    </td></tr>
                  )}
                </React.Fragment>
              ))}
              {data.rows.length === 0 && <tr><td colSpan={10} className="px-3 py-8 text-center text-text-muted">No TDS records for these filters.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {data && tab === 'pans' && (
        <div className="overflow-auto border border-border rounded-lg bg-surface">
          <table className="w-full text-xs">
            <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider"><tr>
              <th className={th}>PAN</th><th className={th}>Supplier(s)</th><th className={th}>Is</th><th className={`${th} text-right`}>Bills</th>
              <th className={`${th} text-right`}>Base paid</th><th className={`${th} text-right`}>TDS</th><th className={th}>Status</th><th className={th}>Certificate</th></tr></thead>
            <tbody>
              {data.pans.map((p) => (
                <tr key={p.key} className="border-t border-border cursor-pointer hover:bg-surface-raised align-top" onClick={() => drill(p.key)} title="Show this PAN's bills">
                  <td className="px-3 py-2 font-mono">{p.pan || <span className="text-amber-600">none</span>}</td>
                  <td className="px-3 py-2 font-semibold text-text">{p.suppliers.join(', ')}</td>
                  <td className="px-3 py-2 text-text-muted">{p.deductee || '-'}</td>
                  <td className="px-3 py-2 text-right">{p.bills} <span className="text-text-muted">({p.with_tds} with TDS)</span></td>
                  <td className="px-3 py-2 text-right font-mono">{formatINR(p.base_paid)}</td>
                  <td className="px-3 py-2 text-right font-mono font-bold">{formatINR(p.tds)}</td>
                  <td className="px-3 py-2">{p.status}</td>
                  <td className={`px-3 py-2 ${p.cert === 'expired' ? 'text-amber-600 font-bold' : 'text-text-muted'}`}>{p.cert === 'none' ? '-' : `${p.cert === 'valid' ? 'Valid' : 'Expired'} to ${dmy(p.cert_to)}`}</td>
                </tr>
              ))}
              {data.pans.length === 0 && <tr><td colSpan={8} className="px-3 py-8 text-center text-text-muted">No suppliers.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {data && tab === 'sections' && (
        <div className="overflow-auto border border-border rounded-lg bg-surface">
          <table className="w-full text-xs">
            <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider"><tr>
              <th className={th}>Section</th><th className={th}>Month</th><th className={`${th} text-right`}>Bills</th><th className={`${th} text-right`}>Base</th><th className={`${th} text-right`}>TDS to deposit</th></tr></thead>
            <tbody>
              {data.sections.map((r) => (
                <tr key={`${r.section}${r.month}`} className="border-t border-border">
                  <td className="px-3 py-2">{r.section}</td><td className="px-3 py-2 font-mono">{r.month}</td><td className="px-3 py-2 text-right">{r.bills}</td>
                  <td className="px-3 py-2 text-right font-mono">{formatINR(r.base)}</td><td className="px-3 py-2 text-right font-mono font-bold">{formatINR(r.tds)}</td>
                </tr>
              ))}
              {data.sections.length === 0 && <tr><td colSpan={5} className="px-3 py-8 text-center text-text-muted">No tax deducted in this period.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {data && tab === 'exceptions' && (
        <div className="overflow-auto border border-border rounded-lg bg-surface">
          <table className="w-full text-xs">
            <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider"><tr>
              <th className={th}>Issue</th><th className={th}>Date</th><th className={th}>Supplier</th><th className={th}>Invoice</th><th className={th}>Detail</th></tr></thead>
            <tbody>
              {data.exceptions.map((e, i) => (
                <tr key={i} className="border-t border-border align-top">
                  <td className="px-3 py-2 font-bold text-amber-700 whitespace-nowrap">{e.issue}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{dmy(e.date)}</td>
                  <td className="px-3 py-2">{e.supplier}{e.pan ? <span className="text-text-muted font-mono"> {e.pan}</span> : ''}</td>
                  <td className="px-3 py-2 font-mono">{e.invoice_no}</td>
                  <td className="px-3 py-2 text-text-muted">{e.detail}</td>
                </tr>
              ))}
              {data.exceptions.length === 0 && <tr><td colSpan={5} className="px-3 py-8 text-center text-text-muted">Nothing to review.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {data && tab === 'rules' && (
        <div className="overflow-auto border border-border rounded-lg bg-surface">
          <table className="w-full text-xs">
            <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider"><tr>
              <th className={th}>Section</th><th className={th}>Category</th><th className={th}>Rate</th><th className={th}>Limit</th><th className={th}>CA verified</th><th className={`${th} text-right`}>Bills</th><th className={th}>Note</th></tr></thead>
            <tbody>
              {data.rules.map((r, i) => (
                <tr key={i} className="border-t border-border align-top">
                  <td className="px-3 py-2 font-mono whitespace-nowrap">{r.section}</td><td className="px-3 py-2">{r.category}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{r.rate != null ? `${r.rate}%` : 'typed'}{r.no_pan_rate != null ? ` (${r.no_pan_rate}% no PAN)` : ''}</td>
                  <td className="px-3 py-2 text-text-muted">{[r.threshold_single ? `single/monthly ${formatINR(r.threshold_single)}` : '', r.threshold_annual ? `yearly ${formatINR(r.threshold_annual)}` : ''].filter(Boolean).join(', ') || 'none'}</td>
                  <td className={`px-3 py-2 font-bold ${r.ca_verified ? 'text-green-600' : 'text-amber-600'}`}>{r.ca_verified ? 'Yes' : 'No'}</td>
                  <td className="px-3 py-2 text-right">{r.bills}</td>
                  <td className="px-3 py-2 text-amber-700">{r.changed_since ? 'The master has changed since these bills' : ''}</td>
                </tr>
              ))}
              {data.rules.length === 0 && <tr><td colSpan={7} className="px-3 py-8 text-center text-text-muted">No rules used.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
