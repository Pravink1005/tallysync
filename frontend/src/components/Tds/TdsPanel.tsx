import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, BadgePercent, CheckCircle2, Info } from 'lucide-react';
import api from '../../services/api';
import type { TdsSectionRow, TdsSectionsResponse } from '../../types';
import { formatINR } from '../../utils/formatters';

/** What the user chose; the server works out the amounts itself when the bill is posted. */
export interface TdsChoicePayload {
  mode: 'DEDUCT' | 'EXEMPT' | 'NOT_APPLICABLE';
  section_id: number | null;
  reference: string;
  typed_rate: number | null;
  rate_override: number | null;
  override_reason: string;
  gross_up: boolean;
}

export interface TdsDecisionView {
  outcome: 'DEDUCTED' | 'BELOW_THRESHOLD' | 'EXEMPT' | 'NOT_APPLICABLE';
  reason: string;
  rate: number;
  rate_source: string;
  base_amount: number;
  gross_amount: number;
  gst_amount: number;
  tds_amount: number;
  net_payable: number;
  total_expense: number;
  ytd_before: number;
  ytd_after: number;
  warnings: string[];
  tax_year?: string;
  incomplete_check?: boolean;
  ytd_detail?: { source: string; tally_read: boolean; external: { ref: string; amount: number }[]; missing: { ref: string }[] } | null;
  pan: string;
  pan_status: 'valid' | 'missing' | 'invalid';
  section: string;
  catch_up_amount: number;
}

export interface TdsPanelState {
  ready: boolean;
  choice: TdsChoicePayload | null;
  decision: TdsDecisionView | null;
  /** The TDS Payable ledger the tax will be credited to (from the chosen section). */
  ledger?: string;
}

interface Props {
  company: string;
  supplier: string;
  date: string;
  amount: number;
  gst: number;
  /** Register rows to leave out of the PAN's totals (the bill being edited). */
  excludeEntryIds?: string[];
  /** Change it to re-work the TDS (e.g. after the supplier's PAN was saved). */
  refreshKey?: number;
  /** Where "Deduct TDS?" starts: ask (must choose), yes or no. Not given: yes. */
  defaultChoice?: 'ask' | 'yes' | 'no';
  /** Bills of this supplier that already had TDS this tax year (for the warning on a No). */
  deductedThisYear?: number;
  onChange: (s: TdsPanelState) => void;
}

const input =
  'w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary';
const label = 'block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1';

const NO_TDS_NOTE = 'Not deducted (chosen on the bill)';

const OUTCOME_TEXT: Record<string, string> = {
  DEDUCTED: 'TDS will be deducted',
  BELOW_THRESHOLD: 'No TDS: below the limit',
  EXEMPT: 'No TDS: exempt',
  NOT_APPLICABLE: 'No TDS: not applicable',
};

/** TDS on one supplier bill: Deduct / Exempt / Not applicable, then Schedule -> Category, then the rate, limit and the reason. */
export const TdsPanel: React.FC<Props> = ({ company, supplier, date, amount, gst, excludeEntryIds, refreshKey, defaultChoice = 'yes', deductedThisYear = 0, onChange }) => {
  const [want, setWant] = useState<'yes' | 'no' | null>(defaultChoice === 'ask' ? null : defaultChoice);
  const picked = useRef(false);   // the user chose on this bill: the default no longer changes it
  useEffect(() => { if (!picked.current) setWant(defaultChoice === 'ask' ? null : defaultChoice); }, [defaultChoice]);
  const [modeState, setMode] = useState<TdsChoicePayload['mode']>('DEDUCT');
  const [schedule, setSchedule] = useState<string>('393(1)');
  const [q, setQ] = useState('');
  const [sectionId, setSectionId] = useState<number | null>(null);
  const [exemptId, setExemptId] = useState<number | null>(null);
  const [referenceState, setReference] = useState('');
  const mode: TdsChoicePayload['mode'] = want === 'no' ? 'NOT_APPLICABLE' : modeState;
  const reference = want === 'no' ? NO_TDS_NOTE : referenceState;
  const [typedRate, setTypedRate] = useState('');
  const [override, setOverride] = useState(false);
  const [overrideRate, setOverrideRate] = useState('');
  const [overrideReason, setOverrideReason] = useState('');
  const [grossUp, setGrossUp] = useState(false);

  const [decision, setDecision] = useState<TdsDecisionView | null>(null);
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);

  const { data } = useQuery<TdsSectionsResponse>({
    queryKey: ['tds-sections'],
    queryFn: async () => (await api.get<TdsSectionsResponse>('/tds/sections')).data,
    staleTime: 60000,
  });
  const all = useMemo(() => data?.sections ?? [], [data]);
  const inSchedule = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return all.filter((s) => s.schedule === schedule && (!needle || `${s.category} ${s.serial} ${s.nature}`.toLowerCase().includes(needle)));
  }, [all, schedule, q]);
  const exemptions = useMemo(() => all.filter((s) => s.schedule === 'EXEMPT'), [all]);
  const section: TdsSectionRow | undefined = all.find((s) => s.id === (mode === 'EXEMPT' ? exemptId : sectionId));
  const deductSchedules = (data?.schedules ?? []).filter((s) => s.key !== 'EXEMPT');

  // Is there enough to ask the server? (Never ask with a half-filled form: it would only produce noise.)
  const rate = typedRate.trim() === '' ? null : Number(typedRate);
  const ovr = overrideRate.trim() === '' ? null : Number(overrideRate);
  const choice: TdsChoicePayload = {
    mode,
    section_id: mode === 'NOT_APPLICABLE' ? null : mode === 'EXEMPT' ? exemptId : sectionId,
    reference: mode === 'NOT_APPLICABLE' ? reference.trim() : '',
    typed_rate: mode === 'DEDUCT' && section?.rate_type === 'IN_FORCE' ? rate : null,
    rate_override: mode === 'DEDUCT' && override ? ovr : null,
    override_reason: mode === 'DEDUCT' && override ? overrideReason.trim() : '',
    gross_up: mode === 'DEDUCT' && grossUp,
  };
  const askable =
    want !== null && !!company && supplier.trim().length > 0 && amount > 0 && gst >= 0 && gst < amount && /^\d{4}-\d{2}-\d{2}$/.test(date) &&
    (mode === 'NOT_APPLICABLE' ? reference.trim().length >= 3 : choice.section_id != null) &&
    (mode !== 'DEDUCT' || !override || (ovr != null && overrideReason.trim().length >= 3));
  const key = JSON.stringify({ company, supplier: supplier.trim(), date, amount, gst, choice, ex: excludeEntryIds ?? [], r: refreshKey ?? 0 });

  const seq = useRef(0);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  useEffect(() => {
    if (!askable) {
      setDecision(null);
      setProblem('');
      setBusy(false);
      onChangeRef.current({ ready: false, choice: null, decision: null });
      return;
    }
    const mine = ++seq.current;
    setBusy(true);
    const t = setTimeout(async () => {
      try {
        const res = await api.post(
          '/tds/preview',
          {
            company, supplier: supplier.trim(), bill_date: date, gross_amount: amount, gst_amount: gst, mode: choice.mode,
            section_id: choice.section_id, reference: choice.reference, typed_rate: choice.typed_rate, rate_override: choice.rate_override,
            override_reason: choice.override_reason, gross_up: choice.gross_up, exclude_entry_ids: excludeEntryIds ?? [],
          },
          { validateStatus: () => true }, // a half-valid choice is shown below, not as a pop-up
        );
        if (mine !== seq.current) return;
        if (res.status === 200) {
          setDecision(res.data as TdsDecisionView);
          setProblem('');
          onChangeRef.current({ ready: true, choice, decision: res.data as TdsDecisionView, ledger: section?.tally_ledger || '' });
        } else {
          const d = res.data?.detail;
          setDecision(null);
          setProblem(typeof d === 'string' ? d : Array.isArray(d) ? d.map((x: { msg?: string }) => x.msg).join(' ') : 'TDS could not be worked out.');
          onChangeRef.current({ ready: false, choice: null, decision: null });
        }
      } catch {
        if (mine !== seq.current) return;
        setDecision(null);
        setProblem('TDS could not be worked out. Check the connection and try again.');
        onChangeRef.current({ ready: false, choice: null, decision: null });
      } finally {
        if (mine === seq.current) setBusy(false);
      }
    }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, askable]);

  const pickMode = (m: TdsChoicePayload['mode']) => setMode(m);

  return (
    <section className="rounded-xl border border-border bg-surface p-3 space-y-2" aria-label="TDS">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-text flex items-center gap-2"><BadgePercent className="w-4 h-4 text-primary" /> Deduct TDS?</h3>
        <div className="flex rounded-lg border border-border overflow-hidden text-xs font-bold" role="radiogroup" aria-label="Deduct TDS">
          {([['yes', 'Yes'], ['no', 'No']] as ['yes' | 'no', string][]).map(([k, text]) => (
            <button key={k} type="button" role="radio" aria-checked={want === k} onClick={() => { picked.current = true; setWant(k); }}
              className={`px-5 py-1.5 ${want === k ? 'bg-primary text-white' : 'text-text-muted hover:text-text hover:bg-surface-raised'}`}>
              {text}
            </button>
          ))}
        </div>
      </div>
      {want === null && <div className="text-xs text-text-muted">Choose Yes or No to continue.</div>}
      {want === 'no' && (
        <div className="text-xs text-text-muted">
          No TDS is deducted. The bill is recorded as "Not deducted".
          {deductedThisYear > 0 && (
            <span className="flex items-start gap-1.5 mt-1.5 text-amber-700" role="alert">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              TDS was deducted on {deductedThisYear} earlier bill{deductedThisYear === 1 ? '' : 's'} of this supplier this tax year. Check that No is right.
            </span>
          )}
        </div>
      )}
      {want === 'yes' && (
        <div className="flex rounded-lg border border-border overflow-hidden text-xs font-bold self-start w-fit" role="radiogroup" aria-label="TDS choice">
          {([['DEDUCT', 'Deduct TDS'], ['EXEMPT', 'No TDS: exempt'], ['NOT_APPLICABLE', 'Not applicable']] as [TdsChoicePayload['mode'], string][]).map(([m, text]) => (
            <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => pickMode(m)}
              className={`px-3 py-1.5 ${mode === m ? 'bg-primary text-white' : 'text-text-muted hover:text-text hover:bg-surface-raised'}`}>
              {text}
            </button>
          ))}
        </div>
      )}

      {want === 'yes' && mode === 'DEDUCT' && (
        <div className="grid grid-cols-1 md:grid-cols-[11rem_1fr] gap-2">
          <label>
            <span className={label}>Schedule</span>
            <select aria-label="TDS schedule" className={input} value={schedule} onChange={(e) => { setSchedule(e.target.value); setSectionId(null); }}>
              {deductSchedules.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
            </select>
          </label>
          <label>
            <span className={label}>Category</span>
            <div className="grid grid-cols-[9rem_1fr] gap-1.5">
            <input aria-label="Search TDS categories" className={input} placeholder="Search: contractor, rent, professional..." value={q} onChange={(e) => setQ(e.target.value)} />
            <select aria-label="TDS category" className={input} value={sectionId ?? ''} onChange={(e) => setSectionId(e.target.value ? Number(e.target.value) : null)}>
              <option value="">Choose the category of payment...</option>
              {inSchedule.some((s) => s.show_common) && (
                <optgroup label="Common">
                  {inSchedule.filter((s) => s.show_common).map((s) => <option key={s.id} value={s.id}>{s.category} - {s.serial}</option>)}
                </optgroup>
              )}
              <optgroup label={inSchedule.some((s) => s.show_common) ? 'All other' : 'All'}>
                {inSchedule.filter((s) => !s.show_common).map((s) => <option key={s.id} value={s.id}>{s.category} - {s.serial}</option>)}
              </optgroup>
            </select>
            </div>
          </label>
        </div>
      )}

      {want === 'yes' && mode === 'EXEMPT' && (
        <label className="block">
          <span className={label}>Which exemption applies? (393(4) to (11))</span>
          <select aria-label="TDS exemption" className={input} value={exemptId ?? ''} onChange={(e) => setExemptId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Choose the exemption...</option>
            {exemptions.map((s) => <option key={s.id} value={s.id}>{s.serial}: {s.category}</option>)}
          </select>
        </label>
      )}

      {want === 'yes' && mode === 'NOT_APPLICABLE' && (
        <label className="block">
          <span className={label}>Why does TDS not apply? (saved with the bill)</span>
          <input aria-label="Why TDS does not apply" className={input} value={reference} onChange={(e) => setReference(e.target.value)} placeholder="e.g. refund of a deposit, reimbursement of actual expenses" />
        </label>
      )}

      {want === 'yes' && section && mode !== 'NOT_APPLICABLE' && (
        <div className="rounded-md bg-surface-raised border border-border p-2 text-xs space-y-0.5" title={[section?.nature, section?.notes].filter(Boolean).join(" - ")}>
          <div className="font-bold text-text">{section.label}</div>
          {mode === 'DEDUCT' && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1">
              <div><span className="text-text-muted">Rate: </span><b className="text-text">{section.rate_type === 'IN_FORCE' ? `Rates in force${section.rate != null ? ` (${section.rate}% suggested)` : ''}` : `${section.rate}%`}</b>
                {section.no_pan_rate != null && <span className="text-text-muted"> ({section.no_pan_rate}% if the supplier has no PAN)</span>}</div>
              <div><span className="text-text-muted">Limit: </span><span className="text-text">{section.threshold_text}</span></div>
            </div>
          )}
          {mode === 'DEDUCT' && section.notes && <div className="text-2xs text-text-muted flex items-start gap-1.5 line-clamp-1"><Info className="w-3 h-3 shrink-0 mt-0.5" />{section.notes}</div>}
        </div>
      )}

      {want === 'yes' && mode === 'DEDUCT' && section?.rate_type === 'IN_FORCE' && (
        <label className="block max-w-xs">
          <span className={label}>Rate that applies (%)</span>
          <input aria-label="Rate in force" type="number" min="0" max="100" step="0.001" className={input} value={typedRate} onChange={(e) => setTypedRate(e.target.value)} placeholder={section.rate != null ? String(section.rate) : ''} />
        </label>
      )}

      {want === 'yes' && mode === 'DEDUCT' && (
        <div className="flex flex-wrap items-center gap-4 text-xs">
          <label className="flex items-center gap-1.5 text-text-muted"><input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} /> Use a different rate for this bill</label>
          <label className="flex items-center gap-1.5 text-text-muted" title="The company bears the tax; the supplier receives the full amount (393(10))"><input type="checkbox" checked={grossUp} onChange={(e) => setGrossUp(e.target.checked)} /> Company bears the tax (gross-up)</label>
        </div>
      )}
      {want === 'yes' && mode === 'DEDUCT' && override && (
        <div className="grid grid-cols-1 sm:grid-cols-[8rem_1fr] gap-3">
          <label><span className={label}>Rate %</span><input aria-label="Override rate" type="number" min="0" max="100" step="0.001" className={input} value={overrideRate} onChange={(e) => setOverrideRate(e.target.value)} /></label>
          <label><span className={label}>Reason (required, saved with the bill)</span><input aria-label="Override reason" className={input} value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} /></label>
        </div>
      )}

      {/* The answer */}
      {askable && busy && !decision && <div className="text-xs text-text-muted">Working out TDS...</div>}
      {problem && (
        <div className="flex items-start gap-2 p-2.5 rounded-md border border-rose-500/40 bg-rose-500/10 text-xs text-text" role="alert">
          <AlertTriangle className="w-4 h-4 text-rose-500 shrink-0 mt-0.5" /><span>{problem}</span>
        </div>
      )}
      {decision && (
        <div className="rounded-md border border-primary/30 bg-primary/5 p-2.5 text-2xs space-y-1.5" data-testid="tds-result">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-bold text-text flex items-center gap-1.5"><CheckCircle2 className="w-4 h-4 text-primary" />{OUTCOME_TEXT[decision.outcome]}</span>
            <span className="text-text-muted">PAN: <b className="font-mono text-text">{decision.pan || 'none'}</b>{decision.pan_status !== 'valid' && <span className="text-amber-600 font-bold"> ({decision.pan_status})</span>}</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div><div className={label}>Base (before GST)</div><div className="font-mono font-bold text-text">{formatINR(decision.base_amount)}</div></div>
            <div><div className={label}>Rate</div><div className="font-mono font-bold text-text">{decision.rate}%</div></div>
            <div><div className={label}>TDS</div><div className="font-mono font-bold text-primary" data-testid="tds-amount">{formatINR(decision.tds_amount)}</div></div>
            <div><div className={label}>Payable to supplier</div><div className="font-mono font-bold text-text" data-testid="tds-net">{formatINR(decision.net_payable)}</div></div>
          </div>
          <details className="group" data-testid="tds-more">
            <summary className="cursor-pointer select-none font-semibold text-text-muted hover:text-text">
              Why, this PAN's year total and notes
              {decision.warnings.length > 0 && <span className="ml-1.5 px-1.5 py-0.5 rounded-full bg-amber-500/15 text-amber-700 font-bold">{decision.warnings.length} note{decision.warnings.length === 1 ? '' : 's'}</span>}
              {decision.incomplete_check && <span className="ml-1.5 font-bold text-amber-600">Check incomplete</span>}
            </summary>
            <div className="mt-1.5 space-y-1.5">
          <div className="text-text-muted leading-snug"><b className="text-text">Why: </b>{decision.reason}</div>
          {(decision.outcome === 'DEDUCTED' || decision.outcome === 'BELOW_THRESHOLD') && (
            <div className="text-text-muted" data-testid="tds-year">
              <b className="text-text">This PAN in {decision.tax_year}: </b>
              {formatINR(decision.ytd_before)} before this bill, {formatINR(decision.ytd_after)} after it
              {decision.ytd_detail
                ? decision.ytd_detail.tally_read
                  ? ` (read from Tally and TallyFlow${decision.ytd_detail.external.length ? `; ${decision.ytd_detail.external.length} bill(s) entered directly in Tally counted in full` : ''})`
                  : " (Tally could not be read: TallyFlow's own records only)"
                : ''}
              {decision.incomplete_check && <span className="ml-1.5 font-bold text-amber-600">Check incomplete</span>}
            </div>
          )}
          {decision.warnings.length > 0 && (
            <ul className="space-y-0.5">
              {decision.warnings.map((w) => (
                <li key={w} className="flex items-start gap-1.5 text-amber-700"><AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />{w}</li>
              ))}
            </ul>
          )}
            </div>
          </details>
        </div>
      )}
    </section>
  );
};
