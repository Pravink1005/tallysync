import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Download, FileText, History, Landmark, Link2, Lock, RefreshCw, Send, ShieldCheck, Trash2, Undo2, Upload, X } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { useToast } from '../context/ToastContext';
import { useCompanies } from '../components/Common/useCompanies';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { PageHeader } from '../components/Common/PageHeader';
import { StatCard } from '../components/Common/StatCard';
import { downloadError, downloadFile } from '../utils/download';
import { apiError } from '../utils/customerChanges';
import { formatINR } from '../utils/formatters';

interface Entry { master_id: string; date: string; type: string; number: string; party: string; direction: 'in' | 'out'; amount: number; refs: string[]; missing?: boolean; days?: number; same_amount?: boolean; age_days?: number; stale?: boolean }
interface Line {
  id: number; date: string; narration: string; ref: string; out: number; in: number; balance: number | null; status: 'matched' | 'suggested' | 'bank_only' | 'explained';
  explained: string | null; kind: string | null;
  reverses?: { line_id: number; date: string; master_id: string; type: string; number: string; party: string };
  match: null | { id: number; how: string; state: string; others: number; line_ids: number[]; entries: Entry[] };
}
export interface Review {
  id: string; company: string; bank_ledger: string; period_from: string; period_to: string; status: string; lines: Line[]; books_only: Entry[];
  missing_in_tally: string[]; counts: Record<string, number>; finished_by?: string | null; finished_at?: string | null; note?: string; started?: string;
  statements: { id: string; file_name: string; lines: number; duplicates: number; outside: number; first_date: string; last_date: string; closing: number | null; balance_ok: boolean | null }[];
  bridge: { books: number | null; issued_not_presented: number; deposits_not_credited: number; bank_only_in: number; bank_only_out: number; bank_closing: number | null; expected_bank?: number; unexplained?: number };
}
interface Preview {
  columns: Record<string, string>; mapping: Record<string, number>; headers: string[]; header_row: number; count: number; skipped: number; repeats: number;
  opening: number | null; closing: number | null; balance_ok: boolean | null; first_date: string; last_date: string; problems: string[];
  lines: { date: string; narration: string; ref: string; out: number; in: number; balance: number | null }[];
}
interface BrsLine { date: string; narration: string; ref: string; amount: number; why: string }
interface Brs {
  company: string; bank_ledger: string; period_from: string; period_to: string; status: string; finished_by?: string | null; finished_at?: string | null; note: string;
  books: number | null; bank_closing: number | null; expected_bank?: number | null; unexplained?: number | null;
  issued_not_presented: Entry[]; deposits_not_credited: Entry[]; bank_only_in: BrsLine[]; bank_only_out: BrsLine[];
  totals: { issued_not_presented: number; deposits_not_credited: number; bank_only_in: number; bank_only_out: number };
}
interface HistoryRow { id: string; period_from: string; period_to: string; status: string; lines: number; finished_by: string | null; finished_at: string | null; note: string; books: number | null; bank_closing: number | null; unexplained: number | null }
interface CheckResult { checked: number; problems: { id: string; bank_ledger: string; period_from: string; period_to: string; problems: { what: string; text: string }[] }[] }
type Tab = 'look' | 'all' | 'matched' | 'suggested' | 'bank_only' | 'books_only';

const MEANING: [string, string][] = [['date', 'Date'], ['narration', 'Narration'], ['ref', 'Reference (UTR / cheque)'], ['out', 'Money out (debit)'],
  ['in', 'Money in (credit)'], ['amount', 'One amount column'], ['drcr', 'Dr / Cr column'], ['balance', 'Balance'], ['value_date', 'Value date']];
const BADGE: Record<string, string> = {
  matched: 'bg-success/10 text-success border-success/40', suggested: 'bg-warn/10 text-warn border-warn/40',
  bank_only: 'bg-error/10 text-error border-error/40', explained: 'border-border text-text-muted', books_only: 'bg-info/10 text-info border-info/40',
};
const LABEL: Record<string, string> = { matched: 'Matched', suggested: 'Suggested', bank_only: 'Bank only', explained: 'Explained', books_only: 'Books only' };
const KIND: Record<string, string> = { charges: 'bank charges?', interest: 'interest?', tax: 'GST / TDS challan?', reversal: 'reversal?', receipt: 'a receipt not entered?', payment: 'a payment not entered?' };
const dmy = (s?: string | null) => (s && s.length >= 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s || '');
const lastMonth = (): [string, string] => { const d = new Date(); const f = new Date(d.getFullYear(), d.getMonth() - 1, 1); const t = new Date(d.getFullYear(), d.getMonth(), 0);
  const iso = (x: Date) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; return [iso(f), iso(t)]; };
const input = 'bg-background border border-border text-text text-sm rounded-lg px-3 py-2 focus:outline-none focus:border-primary';
const money = (n: number) => (n ? formatINR(n) : '');

/** Match the bank statement with the bank's entries in Tally, line by line (phase 1: read, match, decide; nothing is posted). */
export const BankReconcilePage: React.FC = () => {
  const { success, error } = useToast();
  const qc = useQueryClient();
  const { companies, company, setCompany } = useCompanies();
  const [bankLedger, setBankLedger] = useState('');
  const [[from, to], setPeriod] = useState<[string, string]>(lastMonth);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mapping, setMapping] = useState<Record<string, number>>({});
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState('');
  const [problem, setProblem] = useState('');
  const [tab, setTab] = useState<Tab>('look');
  const [find, setFind] = useState('');
  const [linking, setLinking] = useState<Line | null>(null);
  const [posting, setPosting] = useState<Line | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [showBrs, setShowBrs] = useState(false);
  const [historyOf, setHistoryOf] = useState('');
  const [checked, setChecked] = useState<CheckResult | null>(null);
  const { user } = useAuth();
  const navigate = useNavigate();

  const accts = useQuery<{ accounts: { bank_ledger: string; balance: number | null; reconciled_to: string | null; open: { id: string; period_from: string; period_to: string }[] }[] }>({
    queryKey: ['bank-accounts', company], queryFn: async () => (await api.get('/banking/accounts', { params: { company } })).data, enabled: !!company, retry: false,
  });
  useEffect(() => { setReview(null); setPreview(null); setFile(null); setBankLedger(''); }, [company]);
  // the only bank is picked once; after that the user's choice (even "none") stays
  const autoPicked = useRef('');
  useEffect(() => { const a = accts.data?.accounts || []; if (a.length === 1 && autoPicked.current !== company) { autoPicked.current = company; setBankLedger(a[0].bank_ledger); } }, [accts.data, company]);
  const fileInput = useRef<HTMLInputElement>(null);
  const uploadFor = (name: string) => { setBankLedger(name); setPreview(null); fileInput.current?.scrollIntoView?.({ block: 'center', behavior: 'smooth' }); fileInput.current?.click(); };

  const form = (withMapping: boolean) => {
    const f = new FormData();
    f.append('company', company); f.append('bank_ledger', bankLedger); f.append('period_from', from); f.append('period_to', to);
    if (withMapping && Object.keys(mapping).length) f.append('mapping', JSON.stringify(mapping));
    if (file) f.append('file', file);
    return f;
  };
  const run = async (what: string, fn: () => Promise<unknown>) => {
    setBusy(what); setProblem('');
    try { await fn(); } catch (e) { setProblem(apiError(e, 'That did not work.')); } finally { setBusy(''); }
  };
  const read = (withMapping = false) => run('read', async () => {
    const p = (await api.post<Preview>('/banking/preview', form(withMapping), { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 300000 })).data;
    setPreview(p); setMapping(p.mapping);
  });
  const match = () => run('match', async () => {
    const r = (await api.post<Review & { added: { lines: number; duplicates: number } }>('/banking/reconciliations', form(true),
      { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 300000 })).data;
    setReview(r); setPreview(null); setFile(null); setTab('look');
    success('Statement added', `${r.added.lines} line(s) added${r.added.duplicates ? `, ${r.added.duplicates} were already there` : ''}. Matched with Tally.`);
    qc.invalidateQueries({ queryKey: ['bank-accounts'] });
  });
  const open = (id: string) => run('open', async () => { setReview((await api.get<Review>(`/banking/reconciliations/${id}`)).data); setTab('look'); });
  const act = (fn: () => Promise<{ data: Review }>, msg?: string) => run('act', async () => { setReview((await fn()).data); if (msg) success(msg, ''); });

  const rows = useMemo(() => {
    if (!review) return [] as (Line | (Entry & { books: true }))[];
    const q = find.trim().toLowerCase();
    const hit = (s: string) => !q || s.toLowerCase().includes(q);
    const ls = review.lines.filter((x) => (tab === 'all' || (tab === 'look' ? x.status === 'suggested' || x.status === 'bank_only' : x.status === tab))
      && hit(`${x.narration} ${x.ref} ${x.out || x.in} ${(x.match?.entries || []).map((e) => `${e.party} ${e.number}`).join(' ')}`));
    const bs = ['all', 'look', 'books_only'].includes(tab) ? review.books_only.filter((e) => hit(`${e.party} ${e.number} ${e.refs.join(' ')} ${e.amount}`))
      .map((e) => ({ ...e, books: true as const })) : [];
    return [...ls, ...bs];
  }, [review, tab, find]);
  const suggestedIds = (review?.lines || []).filter((x) => x.status === 'suggested' && x.match).map((x) => x.match!.id);
  const b = review?.bridge;
  const done = review?.status === 'finished';
  const checkAll = () => run('check', async () => { setChecked((await api.get<CheckResult>('/banking/check', { params: { company } })).data); });
  const remove = () => { if (review && window.confirm(`Delete this reconciliation of ${review.bank_ledger} (${dmy(review.period_from)} to ${dmy(review.period_to)})? Its statements and matches go; Tally is not changed.`))
    run('act', async () => {
      await api.delete(`/banking/reconciliations/${review.id}`);
      await qc.refetchQueries({ queryKey: ['bank-accounts'] });   // the list without it first, so its Open button never shows again
      setReview(null); success('Reconciliation deleted', '');
    }); };
  const undo = () => { if (review && window.confirm('Open this finished month again? It can then be changed and must be finished again.'))
    act(() => api.delete(`/banking/reconciliations/${review.id}/finish`), 'The month is open again').then(() => qc.invalidateQueries({ queryKey: ['bank-accounts'] })); };
  // a customer receipt / supplier payment not in Tally: entered on its own screen (it settles bills), with the bank line's amount and UTR
  const elsewhere = (x: Line) => {
    const q = new URLSearchParams({ company, amount: String(x.out || x.in), utr: x.ref || '', bank: review?.bank_ledger || '' });
    navigate(x.out ? `/pay-bill?${q}` : `/receive-payment?${q}`);
  };

  return (
    <div className="space-y-4">
      {posting && review && <PostModal review={review} line={posting} company={company} onClose={() => setPosting(null)}
        onPosted={(r) => { setReview(r); setPosting(null); success('Posted in Tally', 'The bank line is matched with the new entry.'); }} />}
      {finishing && review && <FinishModal review={review} onClose={() => setFinishing(false)}
        onDone={(r) => { setReview(r); setFinishing(false); success('Month finished', 'The reconciliation is locked. The BRS is ready.'); qc.invalidateQueries({ queryKey: ['bank-accounts'] }); }} />}
      {showBrs && review && <BrsModal id={review.id} onClose={() => setShowBrs(false)} />}
      {historyOf && <HistoryModal company={company} bank={historyOf} onClose={() => setHistoryOf('')} onOpen={(id) => { setHistoryOf(''); open(id); }} />}
      {linking && review && <LinkModal review={review} line={linking} onClose={() => setLinking(null)}
        onLink={(mids) => act(() => api.post(`/banking/reconciliations/${review.id}/link`, { line_ids: [linking.id], master_ids: mids }), 'Linked').then(() => setLinking(null))} />}

      <PageHeader compact icon={Landmark} title="Bank reconciliation" subtitle="Match the bank statement with the bank's entries in Tally, post what is missing, and finish the month with the BRS."
        actions={<select value={company} aria-label="Company" onChange={(e) => setCompany(e.target.value)}
          className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          <CompanyOptions companies={companies} /></select>} />

      {!review && (
        <>
          <section className="rounded-xl border border-border bg-surface overflow-hidden" aria-label="Bank accounts">
            <table className="w-full text-sm">
              <thead className="bg-surface-raised text-text-muted"><tr><th className="px-4 py-2.5 text-left font-semibold">Bank (Tally ledger)</th>
                <th className="px-4 py-2.5 text-right font-semibold">Balance in Tally</th><th className="px-4 py-2.5 text-left font-semibold">Reconciled up to</th><th /></tr></thead>
              <tbody>
                {(accts.data?.accounts || []).map((a) => (
                  <tr key={a.bank_ledger} className={`border-t border-border ${bankLedger === a.bank_ledger ? 'bg-primary/5' : ''}`} data-testid="bank-account">
                    <td className="px-4 py-2.5 font-semibold text-text">{a.bank_ledger}</td>
                    <td className="px-4 py-2.5 text-right font-mono">{a.balance == null ? '-' : formatINR(a.balance)}</td>
                    <td className="px-4 py-2.5 text-text-muted">{a.reconciled_to ? dmy(a.reconciled_to) : 'not yet'}</td>
                    <td className="px-4 py-2.5 text-right space-x-2">
                      <button type="button" onClick={() => setHistoryOf(a.bank_ledger)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold hover:bg-surface-raised"><History className="w-3.5 h-3.5" /> History</button>
                      {a.open.map((o) => <button key={o.id} type="button" onClick={() => open(o.id)} className="px-3 py-1.5 rounded-lg border border-primary/40 text-primary text-xs font-bold hover:bg-primary/10">
                        Open {dmy(o.period_from)} - {dmy(o.period_to)}</button>)}
                      <button type="button" onClick={() => uploadFor(a.bank_ledger)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary hover:bg-primary-hover text-white text-xs font-bold">
                        <Upload className="w-3.5 h-3.5" /> Upload statement</button></td>
                  </tr>))}
                {accts.isError && <tr><td colSpan={4} className="p-4 text-error">{apiError(accts.error, 'Could not read the banks from Tally.')}</td></tr>}
                {accts.data && accts.data.accounts.length === 0 && <tr><td colSpan={4} className="p-4 text-text-muted">No bank ledger in Tally for {company}.</td></tr>}
              </tbody></table>
            {(accts.data?.accounts || []).some((a) => a.reconciled_to) && (
              <div className="border-t border-border px-4 py-2.5 text-xs space-y-1.5">
                <button type="button" onClick={checkAll} disabled={!!busy} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border font-bold disabled:opacity-50">
                  <ShieldCheck className="w-3.5 h-3.5" /> {busy === 'check' ? 'Checking with Tally...' : 'Check finished months'}</button>
                {checked && checked.problems.length === 0 && <span className="ml-2 text-success font-semibold" data-testid="check-ok">All {checked.checked} finished month(s) still agree with Tally.</span>}
                {checked && checked.problems.map((c) => (
                  <div key={c.id} className="rounded-lg border border-warn/40 bg-warn/10 p-2" role="alert" data-testid="check-problem">
                    <b>{c.bank_ledger} {dmy(c.period_from)} to {dmy(c.period_to)}</b> was changed in Tally after it was finished:
                    <ul className="mt-1 space-y-0.5">{c.problems.map((p, i) => <li key={i}>• {p.text}</li>)}</ul>
                    <button type="button" onClick={() => open(c.id)} className="mt-1 text-primary font-bold">Open it</button>
                  </div>))}
              </div>)}
          </section>

          <section className="rounded-xl border border-border bg-surface p-5 space-y-3 text-sm" aria-label="Upload the statement">
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Bank
                <select aria-label="Bank" value={bankLedger} onChange={(e) => setBankLedger(e.target.value)} className={input}>
                  <option value="">Choose the bank</option>{(accts.data?.accounts || []).map((a) => <option key={a.bank_ledger} value={a.bank_ledger}>{a.bank_ledger}</option>)}</select></label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">From<input aria-label="From" type="date" value={from} onChange={(e) => setPeriod([e.target.value, to])} className={input} /></label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">To<input aria-label="To" type="date" value={to} onChange={(e) => setPeriod([from, e.target.value])} className={input} /></label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Statement (.xlsx, .csv, .xls)
                <input ref={fileInput} aria-label="Statement file" type="file" accept=".xlsx,.xls,.csv,.txt,.htm,.html" onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); }} className="text-sm" /></label>
              <button type="button" onClick={() => read(false)} disabled={!file || !bankLedger || !!busy}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-primary hover:bg-primary-hover text-white font-bold disabled:opacity-50">
                <Upload className="w-4 h-4" /> {busy === 'read' ? 'Reading...' : 'Read the statement'}</button>
            </div>
            <p className="text-xs text-text-muted">Download the statement from net banking as Excel or CSV. Nothing goes to Tally.</p>
            {problem && <div className="rounded-lg border border-error/40 bg-error/5 p-3 text-error" role="alert">{problem}</div>}
            {preview && <PreviewBox p={preview} mapping={mapping} setMapping={setMapping} busy={busy} onReread={() => read(true)} onMatch={match} />}
          </section>
        </>
      )}

      {review && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <div><b className="text-text">{review.bank_ledger}</b> · {dmy(review.period_from)} to {dmy(review.period_to)} · {review.counts.lines} bank lines, {review.counts.entries} entries in Tally
              {review.statements.map((s) => <span key={s.id} className="ml-2 text-xs text-text-muted">[{s.file_name}{s.balance_ok === false ? ': running balance breaks!' : ''}
                {!done && <button type="button" title="Remove this statement" aria-label={`Remove ${s.file_name}`} className="ml-1 text-error" onClick={() => act(() => api.delete(`/banking/reconciliations/${review.id}/statements/${s.id}`))}>×</button>}]</span>)}</div>
            <div className="flex flex-wrap gap-2">
              {!done && <button type="button" onClick={() => setFinishing(true)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary text-white text-xs font-bold"><Lock className="w-3.5 h-3.5" /> Finish month</button>}
              <button type="button" onClick={() => setShowBrs(true)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold"><FileText className="w-3.5 h-3.5" /> BRS</button>
              {!done && <button type="button" onClick={() => act(() => api.post(`/banking/reconciliations/${review.id}/rematch`), 'Matched again')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold"><RefreshCw className="w-3.5 h-3.5" /> Match again</button>}
              <button type="button" onClick={() => downloadFile(`/banking/reconciliations/${review.id}/excel`, {}, 'Bank_reconciliation.xlsx').catch(async (e) => error('Download failed', await downloadError(e, '')))} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold"><Download className="w-3.5 h-3.5" /> Excel</button>
              {!done && <button type="button" onClick={() => { setBankLedger(review.bank_ledger); setPeriod([review.period_from, review.period_to]); setReview(null); }} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold"><Upload className="w-3.5 h-3.5" /> Add a statement</button>}
              {!done && <button type="button" onClick={remove} aria-label="Delete this reconciliation" className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-error/40 text-error text-xs font-bold"><Trash2 className="w-3.5 h-3.5" /></button>}
              {done && user?.role === 'admin' && <button type="button" onClick={undo} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold"><Undo2 className="w-3.5 h-3.5" /> Undo finish</button>}
              <button type="button" onClick={() => setReview(null)} className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-bold text-text-muted"><X className="w-3.5 h-3.5" /> Close</button>
            </div>
          </div>

          {done && <div className="rounded-lg border border-success/40 bg-success/10 p-3 text-sm flex items-center gap-2" data-testid="finished-banner">
            <Lock className="w-4 h-4 text-success" /> Finished by {review.finished_by} on {dmy((review.finished_at || '').slice(0, 10))}. Locked: nothing can be changed{user?.role === 'admin' ? ' unless you undo it' : ' (an admin can undo it)'}.{review.note ? ` Note: ${review.note}` : ''}</div>}
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
            <StatCard label="Matched" value={review.counts.matched} tone="success" sub="Same money in bank and Tally" />
            <StatCard label="Suggested" value={review.counts.suggested} tone="warn" sub="Probably right: accept or change" />
            <StatCard label="Bank only" value={review.counts.bank_only} tone={review.counts.bank_only ? 'error' : 'success'} sub={`Not in Tally${review.counts.explained ? ` · ${review.counts.explained} explained` : ''}`} />
            <StatCard label="Books only" value={review.counts.books_only} tone="info" sub={`In Tally, not in the bank yet${review.counts.stale ? ` · ${review.counts.stale} stale cheque(s)` : ''}`} />
          </div>

          {b && (
            <div className="rounded-xl border border-border bg-surface p-3 text-sm flex flex-wrap items-center gap-x-4 gap-y-1" data-testid="bridge">
              <span>Books {b.books == null ? '?' : formatINR(b.books)}</span><span>+ issued, not presented {formatINR(b.issued_not_presented)}</span>
              <span>− deposits not credited {formatINR(b.deposits_not_credited)}</span><span>+ bank only in {formatINR(b.bank_only_in)}</span>
              <span>− bank only out {formatINR(b.bank_only_out)}</span><span>= <b>{b.expected_bank == null ? '?' : formatINR(b.expected_bank)}</b></span>
              <span>Bank statement <b>{b.bank_closing == null ? '?' : formatINR(b.bank_closing)}</b></span>
              {b.unexplained != null && (Math.abs(b.unexplained) < 0.005
                ? <span className="inline-flex items-center gap-1 font-bold text-success"><CheckCircle2 className="w-4 h-4" /> nothing unexplained</span>
                : <span className="inline-flex items-center gap-1 font-bold text-error"><AlertTriangle className="w-4 h-4" /> {formatINR(b.unexplained)} not explained</span>)}
            </div>)}
          {review.missing_in_tally.length > 0 && <div className="rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm" role="alert">{review.missing_in_tally.length} matched Tally entr{review.missing_in_tally.length === 1 ? 'y is' : 'ies are'} no longer in Tally (deleted or changed). Unlink and match again.</div>}
          {problem && <div className="rounded-lg border border-error/40 bg-error/5 p-3 text-sm text-error" role="alert">{problem}</div>}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Show">
              {([['look', `To look at (${review.counts.suggested + review.counts.bank_only + review.counts.books_only})`], ['all', 'All'], ['matched', 'Matched'], ['suggested', 'Suggested'], ['bank_only', 'Bank only'], ['books_only', 'Books only']] as [Tab, string][]).map(([k, t]) => (
                <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold border ${tab === k ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:text-text'}`}>{t}</button>))}
            </div>
            <div className="flex gap-2">
              <input aria-label="Search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search UTR, name, amount" className={`${input} w-56 text-xs`} />
              {!done && suggestedIds.length > 0 && <button type="button" onClick={() => act(() => api.post(`/banking/reconciliations/${review.id}/accept`, { match_ids: suggestedIds }), 'Suggestions accepted')}
                className="px-3 py-1.5 rounded-lg bg-primary text-white text-xs font-bold">Accept all suggestions ({suggestedIds.length})</button>}
            </div>
          </div>

          <section className="rounded-xl border border-border bg-surface overflow-x-auto" aria-label="Lines">
            <table className="w-full text-sm">
              <thead className="bg-surface-raised text-text-muted"><tr>
                <th className="px-3 py-2.5 text-left font-semibold">Date</th><th className="px-3 py-2.5 text-left font-semibold">Bank line</th>
                <th className="px-3 py-2.5 text-right font-semibold">Out</th><th className="px-3 py-2.5 text-right font-semibold">In</th>
                <th className="px-3 py-2.5 text-left font-semibold">Tally entry</th><th className="px-3 py-2.5 text-left font-semibold">Status</th></tr></thead>
              <tbody>
                {rows.map((x) => 'books' in x ? (
                  <tr key={`b${x.master_id}`} className="border-t border-border align-top" data-testid="books-row">
                    <td className="px-3 py-2 text-text-muted">-</td><td className="px-3 py-2 text-text-muted">not in the bank</td><td /><td />
                    <td className="px-3 py-2">{x.type} {x.number} · {dmy(x.date)} · {x.party} · {formatINR(x.amount)} {x.direction === 'out' ? 'out' : 'in'}{x.refs.length ? <div className="text-2xs text-text-muted font-mono">{x.refs.join(', ')}</div> : null}</td>
                    <td className="px-3 py-2"><span className={`inline-block px-2 py-0.5 rounded-full border text-2xs font-bold ${BADGE.books_only}`}>Books only</span>
                      <div className="text-2xs text-text-muted">{x.direction === 'out' ? 'issued, not presented yet' : 'deposited, not credited yet'}{x.age_days != null && x.age_days > 0 ? ` · ${x.age_days} days` : ''}</div>
                      {x.stale && x.direction === 'out' && <div className="text-2xs font-bold text-error" data-testid="stale">Stale: over 90 days. Ask the party, or cancel it in Tally.</div>}
                      {x.stale && x.direction === 'in' && <div className="text-2xs font-bold text-warn">Over 90 days: check with the bank.</div>}</td>
                  </tr>) : (
                  <tr key={x.id} className="border-t border-border align-top" data-testid="bank-row">
                    <td className="px-3 py-2 font-mono whitespace-nowrap">{dmy(x.date)}</td>
                    <td className="px-3 py-2 min-w-[220px]">{x.narration}{x.ref && <div className="text-2xs text-text-muted font-mono">{x.ref}</div>}</td>
                    <td className="px-3 py-2 text-right font-mono">{money(x.out)}</td><td className="px-3 py-2 text-right font-mono">{money(x.in)}</td>
                    <td className="px-3 py-2 min-w-[200px]">
                      {(x.match?.entries || []).map((e) => <div key={e.master_id} className={e.missing ? 'text-error' : ''}>{e.missing ? `Tally entry ${e.master_id} is gone` : `${e.type} ${e.number} · ${dmy(e.date)} · ${e.party} · ${formatINR(e.amount)}`}</div>)}
                      {!x.match && x.kind && <span className="text-text-muted text-xs">nothing in Tally ({KIND[x.kind] || x.kind})</span>}
                      {x.reverses && <div className="text-xs text-warn font-semibold" data-testid="reverses">Bounced / returned: the bank took back {x.reverses.type} {x.reverses.number} of {dmy(x.reverses.date)}{x.reverses.party ? ` (${x.reverses.party})` : ''}. Post it back to the party.</div>}
                      {x.match && x.match.entries.length === 0 && <span className="text-xs text-text-muted">the two bank lines cancel out (bounced / reversed)</span>}
                      {x.explained && <div className="text-xs text-text-muted">Why: {x.explained}</div>}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <span className={`inline-block px-2 py-0.5 rounded-full border text-2xs font-bold ${BADGE[x.status]}`}>{LABEL[x.status]}{x.match && x.status === 'matched' ? `: ${x.match.how}` : ''}</span>
                      {x.match?.state === 'suggested' && x.match.others > 0 && <div className="text-2xs text-text-muted">{x.match.others} other entr{x.match.others === 1 ? 'y' : 'ies'} could be it</div>}
                      {!done && <div className="mt-1 flex flex-wrap gap-1">
                        {x.status === 'suggested' && <button type="button" onClick={() => act(() => api.post(`/banking/reconciliations/${review.id}/accept`, { match_ids: [x.match!.id] }))} className="px-2 py-0.5 rounded border border-success/40 text-success text-2xs font-bold">Accept</button>}
                        {(x.status === 'bank_only' || x.status === 'suggested') && <button type="button" onClick={() => setLinking(x)} className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded border border-border text-2xs font-bold"><Link2 className="w-3 h-3" /> {x.status === 'suggested' ? 'Other' : 'Link'}</button>}
                        {x.match && x.status === 'matched' && <button type="button" onClick={() => act(() => api.delete(`/banking/reconciliations/${review.id}/matches/${x.match!.id}`))} className="px-2 py-0.5 rounded border border-border text-2xs font-bold">Unlink</button>}
                        {x.status === 'bank_only' && <button type="button" onClick={() => setPosting(x)} className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded border border-primary/40 text-primary text-2xs font-bold"><Send className="w-3 h-3" /> Post in Tally</button>}
                        {x.status === 'bank_only' && !x.reverses && (x.kind === 'receipt' || x.kind === 'payment') && <button type="button" onClick={() => elsewhere(x)} className="px-2 py-0.5 rounded border border-border text-2xs font-bold">{x.out ? 'Pay Bill' : 'Receive Payment'}</button>}
                        {x.status === 'bank_only' && <button type="button" onClick={() => { const r = window.prompt('Why is this bank line not in Tally? (it is listed in the BRS)'); if (r) act(() => api.put(`/banking/reconciliations/${review.id}/lines/${x.id}/explain`, { reason: r })); }} className="px-2 py-0.5 rounded border border-border text-2xs font-bold">Explain</button>}
                        {x.status === 'explained' && <button type="button" onClick={() => act(() => api.put(`/banking/reconciliations/${review.id}/lines/${x.id}/explain`, { reason: '' }))} className="px-2 py-0.5 rounded border border-border text-2xs font-bold">Remove why</button>}
                      </div>}
                    </td>
                  </tr>))}
                {rows.length === 0 && <tr><td colSpan={6} className="p-6 text-center text-text-muted">{tab === 'look' ? 'Nothing to look at: every bank line is matched.' : 'Nothing here.'}</td></tr>}
              </tbody></table>
          </section>
          {!done && <p className="text-xs text-text-muted">Bank only: post it in Tally (charges, interest, a transfer, any ledger), enter a customer receipt or supplier payment on its own screen and click Match again, or explain why it stays out. When nothing is left to look at, finish the month.</p>}
        </>
      )}
    </div>
  );
};

const PreviewBox: React.FC<{ p: Preview; mapping: Record<string, number>; setMapping: (m: Record<string, number>) => void; busy: string; onReread: () => void; onMatch: () => void }> = ({ p, mapping, setMapping, busy, onReread, onMatch }) => (
  <div className="rounded-lg border border-border p-4 space-y-3" data-testid="statement-preview">
    <div className="font-bold text-text">Columns found (row {p.header_row} of the file). Change one if it is wrong:</div>
    <div className="grid gap-2 sm:grid-cols-3">
      {MEANING.map(([k, t]) => (
        <label key={k} className="flex items-center justify-between gap-2 text-xs"><span className="text-text-muted">{t}</span>
          <select aria-label={`Column for ${t}`} value={mapping[k] ?? ''} onChange={(e) => { const m = { ...mapping }; if (e.target.value === '') delete m[k]; else m[k] = Number(e.target.value); setMapping(m); }}
            className="bg-background border border-border rounded px-2 py-1 text-xs max-w-[180px]">
            <option value="">-</option>{p.headers.map((h, i) => <option key={i} value={i}>{h || `column ${i + 1}`}</option>)}</select></label>))}
    </div>
    <div className="flex flex-wrap gap-4 text-xs">
      <span><b>{p.count}</b> lines ({dmy(p.first_date)} to {dmy(p.last_date)})</span><span>{p.skipped} title / total rows skipped</span>
      {p.opening != null && <span>Opening {formatINR(p.opening)} · closing {formatINR(p.closing || 0)}</span>}
      {p.balance_ok === true && <span className="text-success font-semibold">running balance adds up</span>}
      {p.repeats > 0 && <span className="text-warn font-semibold">{p.repeats} line(s) were uploaded before: they are skipped</span>}
    </div>
    {p.problems.length > 0 && <ul className="text-xs text-warn space-y-0.5">{p.problems.map((t, i) => <li key={i}>• {t}</li>)}</ul>}
    <table className="w-full text-xs"><tbody>
      {p.lines.slice(0, 5).map((x, i) => <tr key={i} className="border-t border-border"><td className="py-1 font-mono">{dmy(x.date)}</td><td className="py-1">{x.narration}</td>
        <td className="py-1 font-mono">{x.ref}</td><td className="py-1 text-right font-mono">{money(x.out)}</td><td className="py-1 text-right font-mono">{money(x.in)}</td></tr>)}
    </tbody></table>
    <div className="flex gap-2">
      <button type="button" onClick={onReread} disabled={!!busy} className="px-3 py-1.5 rounded-lg border border-border text-xs font-bold">Read again with these columns</button>
      <button type="button" onClick={onMatch} disabled={!!busy || p.count === 0} className="px-4 py-1.5 rounded-lg bg-primary text-white text-xs font-bold disabled:opacity-50">{busy === 'match' ? 'Matching with Tally...' : 'Match with Tally'}</button>
    </div>
  </div>
);

/** Link a bank line by hand: tick the Tally entries that are this money; they must add up to the bank line. */
const LinkModal: React.FC<{ review: Review; line: Line; onClose: () => void; onLink: (mids: string[]) => void }> = ({ review, line, onClose, onLink }) => {
  const q = useQuery<{ entries: Entry[] }>({ queryKey: ['bank-candidates', review.id, line.id], queryFn: async () => (await api.get(`/banking/reconciliations/${review.id}/lines/${line.id}/candidates`)).data });
  const [ticked, setTicked] = useState<string[]>([]);
  const want = line.out || line.in;
  const sum = (q.data?.entries || []).filter((e) => ticked.includes(e.master_id)).reduce((s, e) => s + e.amount, 0);
  const ok = Math.abs(sum - want) < 0.005;
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label="Link bank line">
      <div className="w-full max-w-3xl max-h-[85vh] overflow-y-auto bg-surface border border-border rounded-xl shadow-xl">
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-border">
          <h3 className="font-bold text-sm text-text">Link bank line · {dmy(line.date)} · {line.out ? 'Out' : 'In'} {formatINR(want)} · {line.narration.slice(0, 50)}</h3>
          <button type="button" onClick={onClose} className="p-1 text-text-muted" aria-label="Close"><X className="w-4 h-4" /></button>
        </div>
        <div className="p-5 text-sm space-y-2">
          <div className="text-xs text-text-muted">Tally entries that could be this money ({line.out ? 'money out' : 'money in'}, from 90 days before). Tick one or more; they must add up to {formatINR(want)}.</div>
          <table className="w-full text-xs"><tbody>
            {(q.data?.entries || []).map((e) => (
              <tr key={e.master_id} className="border-t border-border">
                <td className="py-1.5"><input type="checkbox" aria-label={`${e.type} ${e.number}`} checked={ticked.includes(e.master_id)} onChange={(ev) => setTicked(ev.target.checked ? [...ticked, e.master_id] : ticked.filter((m) => m !== e.master_id))} /></td>
                <td className="py-1.5 font-mono">{dmy(e.date)}</td><td>{e.type} {e.number}</td><td>{e.party}</td><td className="font-mono">{e.refs.join(', ')}</td>
                <td className={`text-right font-mono ${e.same_amount ? 'font-bold text-success' : ''}`}>{formatINR(e.amount)}</td></tr>))}
            {q.data && q.data.entries.length === 0 && <tr><td className="py-4 text-text-muted">No Tally entry could be it. It is probably missing in Tally (bank only).</td></tr>}
          </tbody></table>
          <div className={`font-bold ${ok ? 'text-success' : 'text-text-muted'}`} data-testid="link-sum">Ticked {formatINR(sum)} of {formatINR(want)}{ok ? ' ✓' : ''}</div>
        </div>
        <div className="flex justify-end gap-2 px-5 py-3.5 border-t border-border">
          <button type="button" onClick={onClose} className="px-4 py-2 text-sm font-semibold border border-border rounded-lg">Cancel</button>
          <button type="button" disabled={!ok} onClick={() => onLink(ticked)} className="px-4 py-2 text-sm font-bold rounded-lg bg-primary text-white disabled:opacity-50">Link {ticked.length} entr{ticked.length === 1 ? 'y' : 'ies'}</button>
        </div>
      </div>
    </div>
  );
};

const Modal: React.FC<{ title: string; label: string; onClose: () => void; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean }> = ({ title, label, onClose, children, footer, wide }) => (
  <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" aria-label={label}>
    <div className={`w-full ${wide ? 'max-w-4xl' : 'max-w-lg'} max-h-[88vh] overflow-y-auto bg-surface border border-border rounded-xl shadow-xl`}>
      <div className="flex items-center justify-between px-5 py-3.5 border-b border-border">
        <h3 className="font-bold text-sm text-text">{title}</h3>
        <button type="button" onClick={onClose} className="p-1 text-text-muted" aria-label="Close"><X className="w-4 h-4" /></button>
      </div>
      <div className="p-5 text-sm space-y-3">{children}</div>
      {footer && <div className="flex justify-end gap-2 px-5 py-3.5 border-t border-border">{footer}</div>}
    </div>
  </div>
);

type PostKind = 'charges' | 'interest' | 'contra' | 'other';

/** Post a bank-only line in Tally: bank charges (GST split out), interest, a transfer to your own bank / cash, or any ledger. */
const PostModal: React.FC<{ review: Review; line: Line; company: string; onClose: () => void; onPosted: (r: Review) => void }> = ({ review, line, company, onClose, onPosted }) => {
  const out = line.out > 0;
  const amt = line.out || line.in;
  const first: PostKind = line.reverses ? 'other' : line.kind === 'charges' && out ? 'charges' : line.kind === 'interest' && !out ? 'interest' : 'other';
  const [kind, setKind] = useState<PostKind>(first);
  const [ledger, setLedger] = useState(line.reverses?.party || '');
  const [rate, setRate] = useState(first === 'charges' ? 18 : 0);
  const [gstKind, setGstKind] = useState<'intra' | 'inter'>('intra');
  const [date, setDate] = useState(line.date);
  const [narration, setNarration] = useState(line.reverses ? `Cheque / transfer returned by the bank: ${line.narration}`.slice(0, 200) : line.narration.slice(0, 200));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const masters = useQuery<{ all_ledgers?: string[]; bank_ledgers?: string[]; cash?: string[] }>({
    queryKey: ['bank-ledgers', company], queryFn: async () => (await api.get('/banking/ledgers', { params: { company } })).data, staleTime: 60000, retry: false,
  });
  const own = [...(masters.data?.bank_ledgers || []), ...(masters.data?.cash || [])].filter((n) => n !== review.bank_ledger);
  const gst = kind === 'charges' && rate ? Math.round((amt - Math.round((amt * 100 / (100 + rate)) * 100) / 100) * 100) / 100 : 0;
  const kinds: [PostKind, string, boolean][] = [['charges', 'Bank charges', out], ['interest', 'Interest received', !out], ['contra', out ? 'Moved to my other bank / cash' : 'Came from my other bank / cash', true], ['other', 'Another ledger', true]];
  const post = async () => {
    setBusy(true); setProblem('');
    try {
      const r = await api.post<Review>(`/banking/reconciliations/${review.id}/lines/${line.id}/post`, { kind, ledger: kind === 'charges' || kind === 'interest' ? ledger || '' : ledger, gst_rate: kind === 'charges' ? rate : 0, gst_kind: gstKind, date, narration });
      onPosted(r.data);
    } catch (e) { setProblem(apiError(e, 'Tally did not accept the entry.')); } finally { setBusy(false); }
  };
  return (
    <Modal label="Post in Tally" title={`Post in Tally · ${dmy(line.date)} · ${out ? 'Out' : 'In'} ${formatINR(amt)}`} onClose={onClose}
      footer={<><button type="button" onClick={onClose} className="px-4 py-2 text-sm font-semibold border border-border rounded-lg">Cancel</button>
        <button type="button" onClick={post} disabled={busy || ((kind === 'contra' || kind === 'other') && !ledger)} className="px-4 py-2 text-sm font-bold rounded-lg bg-primary text-white disabled:opacity-50">{busy ? 'Posting...' : `Post ${kind === 'contra' ? 'contra' : out ? 'payment' : 'receipt'}`}</button></>}>
      <div className="text-xs text-text-muted">{line.narration}{line.ref ? ` · ${line.ref}` : ''}</div>
      {line.reverses && <div className="rounded-lg border border-warn/40 bg-warn/10 p-2 text-xs">The bank took back {line.reverses.type} {line.reverses.number}{line.reverses.party ? ` of ${line.reverses.party}` : ''}. Posting it to {line.reverses.party || 'the party'} puts the amount back on their account.</div>}
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="What is it">
        {kinds.filter(([, , ok]) => ok).map(([k, t]) => <button key={k} type="button" aria-pressed={kind === k} onClick={() => { setKind(k); setLedger(k === 'other' && line.reverses ? line.reverses.party : ''); setRate(k === 'charges' ? 18 : 0); }}
          className={`px-3 py-1.5 rounded-lg text-xs font-bold border ${kind === k ? 'bg-primary text-white border-primary' : 'border-border text-text-muted'}`}>{t}</button>)}
      </div>
      {(kind === 'charges' || kind === 'interest') && (
        <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Ledger (made in Tally if it is not there)
          <input aria-label="Ledger" list="bank-post-ledgers" value={ledger} placeholder={kind === 'charges' ? 'Bank Charges' : 'Bank Interest'} onChange={(e) => setLedger(e.target.value)} className={input} /></label>)}
      {kind === 'contra' && (
        <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">{out ? 'Moved to' : 'Came from'}
          <select aria-label="Other account" value={ledger} onChange={(e) => setLedger(e.target.value)} className={input}>
            <option value="">Choose the bank or cash account</option>{own.map((n) => <option key={n} value={n}>{n}</option>)}</select></label>)}
      {kind === 'other' && (
        <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Ledger in Tally
          <input aria-label="Ledger" list="bank-post-ledgers" value={ledger} onChange={(e) => setLedger(e.target.value)} placeholder="Type to find the ledger" className={input} /></label>)}
      <datalist id="bank-post-ledgers">{(masters.data?.all_ledgers || []).map((n) => <option key={n} value={n} />)}</datalist>
      {kind === 'charges' && (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-1.5 text-xs" role="group" aria-label="GST on the charges"><span className="text-text-muted font-semibold">GST included:</span>
            {[0, 18].map((r) => <button key={r} type="button" aria-pressed={rate === r} onClick={() => setRate(r)} className={`px-2.5 py-1 rounded border font-bold ${rate === r ? 'bg-primary text-white border-primary' : 'border-border'}`}>{r ? `${r}%` : 'No GST'}</button>)}
            {rate > 0 && <select aria-label="GST type" value={gstKind} onChange={(e) => setGstKind(e.target.value as 'intra' | 'inter')} className="bg-background border border-border rounded px-2 py-1 text-xs">
              <option value="intra">CGST + SGST</option><option value="inter">IGST</option></select>}
          </div>
          {rate > 0 && <div className="text-xs text-text-muted" data-testid="gst-split">Charges {formatINR(Math.round((amt - gst) * 100) / 100)} + GST {formatINR(gst)} (input credit) = {formatINR(amt)}</div>}
        </div>)}
      <div className="grid grid-cols-2 gap-3">
        <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Date<input aria-label="Date" type="date" value={date} min={review.period_from} max={review.period_to} onChange={(e) => setDate(e.target.value)} className={input} /></label>
        <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Narration<input aria-label="Narration" value={narration} maxLength={200} onChange={(e) => setNarration(e.target.value)} className={input} /></label>
      </div>
      <div className="text-xs text-text-muted">Tally gets a {kind === 'contra' ? 'Contra' : out ? 'Payment' : 'Receipt'}: {out ? `Dr ${ledger || (kind === 'charges' ? 'Bank Charges' : '...')}${gst ? ' + Input GST' : ''}, Cr ${review.bank_ledger}` : `Dr ${review.bank_ledger}, Cr ${ledger || (kind === 'interest' ? 'Bank Interest' : '...')}`}{line.ref ? `, with the bank reference ${line.ref}` : ''}.</div>
      {problem && <div className="rounded-lg border border-error/40 bg-error/5 p-2 text-error text-xs" role="alert">{problem}</div>}
    </Modal>
  );
};

/** Finish and lock the month: the checks are done on the server; a difference left over needs a note. */
const FinishModal: React.FC<{ review: Review; onClose: () => void; onDone: (r: Review) => void }> = ({ review, onClose, onDone }) => {
  const [note, setNote] = useState('');
  const [closing, setClosing] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const b = review.bridge;
  const c = review.counts;
  const left = c.suggested + c.bank_only;
  const finish = async () => {
    setBusy(true); setProblem('');
    try { onDone((await api.post<Review>(`/banking/reconciliations/${review.id}/finish`, { note, bank_closing: closing ? Number(closing) : null })).data); }
    catch (e) { setProblem(apiError(e, 'The month could not be finished.')); } finally { setBusy(false); }
  };
  return (
    <Modal label="Finish month" title={`Finish ${review.bank_ledger} · ${dmy(review.period_from)} to ${dmy(review.period_to)}`} onClose={onClose}
      footer={<><button type="button" onClick={onClose} className="px-4 py-2 text-sm font-semibold border border-border rounded-lg">Cancel</button>
        <button type="button" onClick={finish} disabled={busy} className="inline-flex items-center gap-1 px-4 py-2 text-sm font-bold rounded-lg bg-primary text-white disabled:opacity-50"><Lock className="w-4 h-4" /> {busy ? 'Finishing...' : 'Finish and lock'}</button></>}>
      <ul className="text-xs space-y-1">
        <li className={c.suggested ? 'text-error' : 'text-success'}>{c.suggested ? `✗ ${c.suggested} suggestion(s) to accept or unlink` : '✓ every suggestion decided'}</li>
        <li className={c.bank_only ? 'text-error' : 'text-success'}>{c.bank_only ? `✗ ${c.bank_only} bank line(s) to post, link or explain` : '✓ every bank line matched, posted or explained'}</li>
        <li className={b.unexplained != null && Math.abs(b.unexplained) >= 0.005 ? 'text-warn' : 'text-success'}>{b.unexplained == null ? 'The statement has no closing balance: type it below.' : Math.abs(b.unexplained) < 0.005 ? '✓ nothing unexplained' : `! ${formatINR(b.unexplained)} not explained: write a note`}</li>
      </ul>
      {left > 0 && <div className="text-xs text-text-muted">Finish when the red points are done.</div>}
      {b.bank_closing == null && <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Closing balance on the statement
        <input aria-label="Closing balance" inputMode="decimal" value={closing} onChange={(e) => setClosing(e.target.value.replace(/[^0-9.-]/g, ''))} className={input} /></label>}
      <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Note (kept with the BRS)
        <textarea aria-label="Note" value={note} maxLength={500} rows={2} onChange={(e) => setNote(e.target.value)} className={input} /></label>
      <div className="text-xs text-text-muted">Finishing locks the month and keeps its BRS as it is now. Only an admin can undo it.</div>
      {problem && <div className="rounded-lg border border-error/40 bg-error/5 p-2 text-error text-xs" role="alert">{problem}</div>}
    </Modal>
  );
};

/** The bank reconciliation statement, with its PDF. */
const BrsModal: React.FC<{ id: string; onClose: () => void }> = ({ id, onClose }) => {
  const { error } = useToast();
  // read afresh each time it opens: entries posted, linked or a month finished since the last look change it
  const q = useQuery<Brs>({ queryKey: ['brs', id], queryFn: async () => (await api.get(`/banking/reconciliations/${id}/brs`)).data, retry: false, gcTime: 0, refetchOnMount: 'always' });
  const r = q.data;
  const row = (t: string, v: number | null | undefined, bold = false) => <tr className={bold ? 'font-bold border-t border-border' : ''}><td className="py-1">{t}</td><td className="py-1 text-right font-mono">{v == null ? '?' : formatINR(v)}</td></tr>;
  const ents = (t: string, l: Entry[]) => l.length > 0 && (<div><div className="font-bold text-xs mt-2">{t}</div><table className="w-full text-xs"><tbody>
    {l.map((e) => <tr key={e.master_id} className="border-t border-border"><td className="py-1 font-mono">{dmy(e.date)}</td><td>{e.type} {e.number}{e.stale ? <b className="text-error"> stale</b> : null}</td><td>{e.party}</td><td className="font-mono">{(e.refs || []).join(', ')}</td><td className="text-right font-mono">{formatINR(e.amount)}</td></tr>)}</tbody></table></div>);
  const lns = (t: string, l: BrsLine[]) => l.length > 0 && (<div><div className="font-bold text-xs mt-2">{t}</div><table className="w-full text-xs"><tbody>
    {l.map((x, i) => <tr key={i} className="border-t border-border"><td className="py-1 font-mono">{dmy(x.date)}</td><td>{x.narration}</td><td className="text-text-muted">{x.why}</td><td className="text-right font-mono">{formatINR(x.amount)}</td></tr>)}</tbody></table></div>);
  return (
    <Modal wide label="Bank reconciliation statement" title="Bank reconciliation statement" onClose={onClose}
      footer={<button type="button" onClick={() => downloadFile(`/banking/reconciliations/${id}/brs`, { format: 'pdf' }, 'BRS.pdf').catch(async (e) => error('Download failed', await downloadError(e, '')))}
        className="inline-flex items-center gap-1 px-4 py-2 text-sm font-bold rounded-lg bg-primary text-white"><Download className="w-4 h-4" /> PDF</button>}>
      {q.isLoading && <div className="text-text-muted">Reading...</div>}
      {q.isError && <div className="text-error" role="alert">{apiError(q.error, 'The BRS could not be made.')}</div>}
      {r && (<div data-testid="brs">
        <div className="text-xs text-text-muted">{r.company} · {r.bank_ledger} · {dmy(r.period_from)} to {dmy(r.period_to)} · {r.status === 'finished' ? `finished by ${r.finished_by} on ${dmy((r.finished_at || '').slice(0, 10))}` : 'draft, not finished'}</div>
        <table className="w-full text-sm mt-2 max-w-xl"><tbody>
          {row(`Balance as per books (Tally) on ${dmy(r.period_to)}`, r.books)}
          {row('Add: cheques / payments issued, not presented', r.totals.issued_not_presented)}
          {row('Less: deposits not yet credited', r.totals.deposits_not_credited)}
          {row('Add: credited by the bank, not in books', r.totals.bank_only_in)}
          {row('Less: debited by the bank, not in books', r.totals.bank_only_out)}
          {row('Balance as per bank (worked out)', r.expected_bank, true)}
          {row('Balance as per bank statement', r.bank_closing)}
          {row('Difference not explained', r.unexplained, true)}
        </tbody></table>
        {r.note && <div className="text-xs mt-1">Note: {r.note}</div>}
        {ents('Cheques / payments issued, not presented', r.issued_not_presented)}
        {ents('Deposits not yet credited', r.deposits_not_credited)}
        {lns('Credited by the bank, not in books', r.bank_only_in)}
        {lns('Debited by the bank, not in books', r.bank_only_out)}
      </div>)}
    </Modal>
  );
};

/** The reconciliations of one bank, newest first. */
const HistoryModal: React.FC<{ company: string; bank: string; onClose: () => void; onOpen: (id: string) => void }> = ({ company, bank, onClose, onOpen }) => {
  const q = useQuery<{ reconciliations: HistoryRow[] }>({ queryKey: ['bank-history', company, bank], queryFn: async () => (await api.get('/banking/history', { params: { company, bank_ledger: bank } })).data, retry: false });
  return (
    <Modal wide label="History" title={`${bank}: reconciliations`} onClose={onClose}>
      <table className="w-full text-xs"><thead className="text-text-muted"><tr><th className="text-left py-1">Period</th><th className="text-left">Status</th><th className="text-right">Books</th><th className="text-right">Bank</th><th className="text-right">Not explained</th><th /></tr></thead>
        <tbody>{(q.data?.reconciliations || []).map((h) => (
          <tr key={h.id} className="border-t border-border" data-testid="history-row">
            <td className="py-1.5 font-mono">{dmy(h.period_from)} to {dmy(h.period_to)}</td>
            <td>{h.status === 'finished' ? `Finished by ${h.finished_by} on ${dmy((h.finished_at || '').slice(0, 10))}` : `Open (${h.lines} lines)`}{h.note ? <div className="text-text-muted">{h.note}</div> : null}</td>
            <td className="text-right font-mono">{h.books == null ? '' : formatINR(h.books)}</td><td className="text-right font-mono">{h.bank_closing == null ? '' : formatINR(h.bank_closing)}</td>
            <td className={`text-right font-mono ${h.unexplained ? 'text-error' : ''}`}>{h.unexplained == null ? '' : formatINR(h.unexplained)}</td>
            <td className="text-right"><button type="button" onClick={() => onOpen(h.id)} className="px-2 py-0.5 rounded border border-border font-bold">Open</button></td>
          </tr>))}
          {q.data && q.data.reconciliations.length === 0 && <tr><td colSpan={6} className="py-4 text-text-muted">Not reconciled yet.</td></tr>}
        </tbody></table>
    </Modal>
  );
};
