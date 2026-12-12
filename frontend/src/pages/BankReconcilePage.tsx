import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, BookMarked, CheckCircle2, Download, FileText, History, Landmark, Link2, Lock, Plus, RefreshCw, Send, ShieldCheck, Trash2, Undo2, Upload, X } from 'lucide-react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { useToast } from '../context/ToastContext';
import { useCompanies } from '../components/Common/useCompanies';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { PageHeader } from '../components/Common/PageHeader';
import { pageOf } from '../components/Common/Pager';
import { AddBankModal } from '../components/Banking/AddBankModal';
import { downloadError, downloadFile } from '../utils/download';
import { apiError } from '../utils/customerChanges';
import { canAddBank } from '../utils/canAddBank';
import { formatINR } from '../utils/formatters';
import { MASTER_GROUPS, masterGroupOf, resolveEntryGroupState, sameMasterName } from '../utils/masterLedgers';
import { TypeOrPick } from '../components/Common/TypeOrPick';
import { groupFor } from '../components/Common/GroupTag';

interface Entry { master_id: string; date: string; type: string; number: string; party: string; direction: 'in' | 'out'; amount: number; refs: string[]; missing?: boolean; days?: number; same_amount?: boolean; age_days?: number; stale?: boolean }
interface Line {
  id: number; date: string; narration: string; ref: string; out: number; in: number; balance: number | null; status: 'matched' | 'suggested' | 'bank_only' | 'explained';
  explained: string | null; kind: string | null; pay_ref?: string; pay_mode?: string;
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
/** One line of the "More" menu. */
const MenuItem: React.FC<{ onClick: () => void; children: React.ReactNode; testId?: string; disabled?: boolean; danger?: boolean; label?: string }> = ({ onClick, children, testId, disabled, danger }) => (
  <button type="button" role="menuitem" onClick={onClick} disabled={disabled} data-testid={testId}
    className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded-md text-left font-semibold disabled:opacity-40 ${danger ? 'text-error hover:bg-error/10' : 'hover:bg-surface-raised'}`}>{children}</button>
);

const LINE_SIZES = [10, 25, 50];

/** "Showing 11-20 of 40 lines" with numbered pages (1 2 3 ... ) and the lines per page. Hidden when everything fits on one page. */
const LinePages: React.FC<{ total: number; page: number; pages: number; from: number; to: number; size: number; onPage: (p: number) => void; onSize: (s: number) => void }> = (
  { total, page, pages, from, to, size, onPage, onSize }) => {
  if (total <= LINE_SIZES[0]) return null;
  // the first, the last and the pages around this one; a gap is shown as ...
  const nums = Array.from({ length: pages }, (_, i) => i + 1).filter((n) => pages <= 7 || n === 1 || n === pages || Math.abs(n - page) <= 1);
  const btn = 'min-w-8 px-2 py-1 rounded-lg border text-xs font-bold disabled:opacity-40';
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-t border-border text-xs text-text-muted" role="navigation" aria-label="Line pages">
      <span>Showing {from}-{to} of {total} lines</span>
      <div className="flex flex-wrap items-center gap-1">
        <button type="button" className={`${btn} border-border text-text`} disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">‹ Prev</button>
        {nums.map((n, i) => (
          <React.Fragment key={n}>
            {i > 0 && n - nums[i - 1] > 1 && <span aria-hidden="true">...</span>}
            <button type="button" onClick={() => onPage(n)} aria-label={`Page ${n}`} aria-current={n === page ? 'page' : undefined}
              className={`${btn} ${n === page ? 'bg-primary text-white border-primary' : 'border-border text-text hover:bg-surface-raised'}`}>{n}</button>
          </React.Fragment>))}
        <button type="button" className={`${btn} border-border text-text`} disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page">Next ›</button>
      </div>
      <label className="flex items-center gap-1.5">Lines per page
        <select aria-label="Lines per page" value={size} onChange={(e) => onSize(Number(e.target.value))} className="bg-background border border-border rounded px-1.5 py-1 text-text">
          {LINE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
    </div>
  );
};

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
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(LINE_SIZES[0]);
  const [linking, setLinking] = useState<Line | null>(null);
  const [posting, setPosting] = useState<Line[] | null>(null);
  const [selected, setSelected] = useState<Set<number>>(() => new Set());
  const [bulkResult, setBulkResult] = useState<BulkResult | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [settling, setSettling] = useState<'' | 'in' | 'out'>('');
  const [memory, setMemory] = useState<'' | 'remembered' | 'batches'>('');
  const [more, setMore] = useState(false);
  const [flow, setFlow] = useState<'all' | 'in' | 'out'>('all');
  const [addingBank, setAddingBank] = useState(false);
  const [showBrs, setShowBrs] = useState(false);
  const [historyOf, setHistoryOf] = useState('');
  const [checked, setChecked] = useState<CheckResult | null>(null);
  const { user } = useAuth();
  const navigate = useNavigate();

  const accts = useQuery<{ accounts: { bank_ledger: string; balance: number | null; reconciled_to: string | null; open: { id: string; period_from: string; period_to: string }[] }[] }>({
    queryKey: ['bank-accounts', company], queryFn: async () => (await api.get('/banking/accounts', { params: { company } })).data, enabled: !!company, retry: false,
  });
  // the only bank is picked once; after that the user's choice (even "none") stays
  const autoPicked = useRef('');
  useEffect(() => { autoPicked.current = ''; setReview(null); setPreview(null); setFile(null); setBankLedger(''); setFlow('all'); setSelected(new Set()); setBulkResult(null); }, [company]);   // a new company: pick its only bank again
  useEffect(() => { const a = accts.data?.accounts || []; if (a.length === 1 && autoPicked.current !== company) { autoPicked.current = company; setBankLedger(a[0].bank_ledger); } }, [accts.data, company]);
  // back from Receive Payment / Pay Bill (opened from a bank line): the same reconciliation, matched again with Tally
  const [sp, setSp] = useSearchParams();
  const backTo = useRef(sp.get('open') || '');
  useEffect(() => {
    const id = backTo.current;
    if (!id || !company) return;
    backTo.current = ''; setSp({}, { replace: true });
    run('open', async () => {
      const r = (await api.get<Review>(`/banking/reconciliations/${id}`)).data;
      setReview(r); setTab('look');
      if (r.status !== 'finished') setReview((await api.post<Review>(`/banking/reconciliations/${id}/rematch`)).data);
    });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [company]);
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
    setReview(r); setPreview(null); setFile(null); setTab('look'); setSelected(new Set()); setBulkResult(null);
    success('Statement added', `${r.added.lines} line(s) added${r.added.duplicates ? `, ${r.added.duplicates} were already there` : ''}. Matched with Tally.`);
    qc.invalidateQueries({ queryKey: ['bank-accounts'] });
  });
  const open = (id: string) => run('open', async () => { setReview((await api.get<Review>(`/banking/reconciliations/${id}`)).data); setTab('look'); setSelected(new Set()); setBulkResult(null); });
  const act = (fn: () => Promise<{ data: Review }>, msg?: string) => run('act', async () => { setReview((await fn()).data); if (msg) success(msg, ''); });
  const undoBulk = (batchId: string) => {
    if (!review || !window.confirm('Undo this batch? Every voucher it posted is deleted in Tally, and the bank lines are "not in Tally" again.')) return;
    run('undo-bulk', async () => {
      const r = (await api.post<Review & { undone: { done: unknown[]; failed: { message: string }[] } }>(`/banking/reconciliations/${review.id}/batches/${batchId}/undo`)).data;
      setReview(r);
      if (r.undone.failed.length) {
        error('Part of it was not undone', r.undone.failed.map((f) => f.message).join(' '));
      } else {
        setBulkResult(null);
        success('Batch undone', `${r.undone.done.length} voucher(s) deleted in Tally.`);
      }
    });
  };

  const rows = useMemo(() => {
    if (!review) return [] as (Line | (Entry & { books: true }))[];
    const q = find.trim().toLowerCase();
    const hit = (s: string) => !q || s.toLowerCase().includes(q);
    const way = (x: { in?: number; out?: number }) => flow === 'all' || (flow === 'in' ? !!x.in : !!x.out);          // money in: invoices; money out: bills
    const ls = review.lines.filter((x) => (tab === 'all' || (tab === 'look' ? x.status === 'suggested' || x.status === 'bank_only' : x.status === tab)) && way(x)
      && hit(`${x.narration} ${x.ref} ${x.out || x.in} ${(x.match?.entries || []).map((e) => `${e.party} ${e.number}`).join(' ')}`));
    const bs = ['all', 'look', 'books_only'].includes(tab) ? review.books_only.filter((e) => (flow === 'all' || e.direction === flow) && hit(`${e.party} ${e.number} ${e.refs.join(' ')} ${e.amount}`))
      .map((e) => ({ ...e, books: true as const })) : [];
    return [...ls, ...bs];
  }, [review, tab, find, flow]);
  // a new filter or search starts at page 1 (search looks through every line, not only the page on screen)
  useEffect(() => setPage(1), [tab, find, flow, size, review?.id]);
  const view = pageOf(rows, page, size);
  const filteredBankOnly = useMemo(() => rows.filter((x): x is Line => !('books' in x) && x.status === 'bank_only'), [rows]);
  const selectedLines = useMemo(() => (review?.lines || []).filter((x) => x.status === 'bank_only' && selected.has(x.id)), [review, selected]);
  const allFilteredSelected = filteredBankOnly.length > 0 && filteredBankOnly.every((x) => selected.has(x.id));
  const someFilteredSelected = filteredBankOnly.some((x) => selected.has(x.id));
  const selOut = selectedLines.filter((x) => x.out > 0);
  const selIn = selectedLines.filter((x) => x.in > 0);
  const selMixed = selOut.length > 0 && selIn.length > 0;
  const selTotal = selectedLines.reduce((s, x) => s + (x.out || x.in), 0);
  const toggleLine = (id: number) => setSelected((prev) => { const n = new Set(prev); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const toggleAllFiltered = () => setSelected((prev) => {
    const n = new Set(prev);
    if (allFilteredSelected) filteredBankOnly.forEach((x) => n.delete(x.id));
    else filteredBankOnly.forEach((x) => n.add(x.id));
    return n;
  });
  // what each side of the statement holds: `missing` is every line not in Tally yet (matches the top card),
  // `open` is only the deposit / payment lines that Settle deposits / Settle payments can post.
  const side = (d: 'in' | 'out') => {
    const ls = (review?.lines || []).filter((x) => (d === 'in' ? !!x.in : !!x.out));
    return {
      n: ls.length,
      total: ls.reduce((a, x) => a + (d === 'in' ? x.in : x.out), 0),
      missing: ls.filter((x) => x.status === 'bank_only').length,
      open: ls.filter((x) => x.status === 'bank_only' && x.kind === (d === 'in' ? 'receipt' : 'payment')).length,
    };
  };
  const suggestedIds = (review?.lines || []).filter((x) => x.status === 'suggested' && x.match).map((x) => x.match!.id);
  const b = review?.bridge;
  const download = (kind: 'in' | 'out' | 'both') => downloadFile(`/banking/reconciliations/${review!.id}/unmatched-template`, { kind },
    kind === 'in' ? 'TallyFlow_Invoices_Money_In.xlsx' : kind === 'out' ? 'TallyFlow_Bills_Money_Out.xlsx' : 'TallyFlow_No_Match_lines.xlsx').catch(async (e) => error('Download failed', await downloadError(e, '')));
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
    const q = new URLSearchParams({ company, amount: String(x.out || x.in), utr: x.pay_ref || x.ref || '', bank: review?.bank_ledger || '', date: x.date });
    if (x.pay_mode) q.set('mode', x.pay_mode);
    if (review?.id) q.set('back', review.id);                    // after posting: back to this reconciliation, matched again
    navigate(x.out ? `/pay-bill?${q}` : `/receive-payment?${q}`);
  };

  return (
    <div className="space-y-4">
      {posting && review && <PostModal review={review} lines={posting} company={company} onClose={() => setPosting(null)}
        onPosted={(r, bulk) => {
          setReview(r); setPosting(null); setSelected(new Set());
          if (bulk) {
            setBulkResult(bulk);
            success('Posted in Tally', `${bulk.done.length} entry(ies) posted and matched.`);
          } else {
            setBulkResult(null);
            success('Posted in Tally', 'The bank line is matched with the new entry.');
          }
        }} />}
      {finishing && review && <FinishModal review={review} onClose={() => setFinishing(false)}
        onDone={(r) => { setReview(r); setFinishing(false); success('Month finished', 'The reconciliation is locked. The BRS is ready.'); qc.invalidateQueries({ queryKey: ['bank-accounts'] }); }} />}
      {showBrs && review && <BrsModal id={review.id} onClose={() => setShowBrs(false)} />}
      {addingBank && <AddBankModal company={company} onClose={() => setAddingBank(false)} onAdded={(name) => { setAddingBank(false); autoPicked.current = company; setBankLedger(name); qc.invalidateQueries({ queryKey: ['bank-accounts'] }); }} />}
      {settling && review && <SettleModal review={review} direction={settling} onClose={() => setSettling('')} onDone={(r) => setReview(r)}
        onOpenLine={(l) => { setSettling(''); setPosting([l]); }} />}
      {memory === 'remembered' && <RememberedModal company={company} onClose={() => setMemory('')} />}
      {memory === 'batches' && review && <BatchesModal review={review} onClose={() => setMemory('')} onDone={(r) => setReview(r)} />}
      {historyOf && <HistoryModal company={company} bank={historyOf} onClose={() => setHistoryOf('')} onOpen={(id) => { setHistoryOf(''); open(id); }} />}
      {linking && review && <LinkModal review={review} line={linking} onClose={() => setLinking(null)}
        onLink={(mids) => act(() => api.post(`/banking/reconciliations/${review.id}/link`, { line_ids: [linking.id], master_ids: mids }), 'Linked').then(() => setLinking(null))} />}

      <PageHeader compact icon={Landmark} title="Bank reconciliation" subtitle="Match the bank statement with the bank's entries in Tally, post what is missing, and finish the month with the BRS."
        actions={<><select value={company} aria-label="Company" onChange={(e) => setCompany(e.target.value)}
          className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          <CompanyOptions companies={companies} /></select></>} />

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
                {accts.data && accts.data.accounts.length === 0 && <tr><td colSpan={4} className="p-4 text-text-muted">No bank ledger in Tally for {company} yet. Add it below: TallyFlow creates it in Tally with the opening balance.</td></tr>}
              </tbody></table>
            {accts.data && canAddBank(user) && <div className="border-t border-border px-4 py-2.5">
              <button type="button" onClick={() => setAddingBank(true)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold hover:bg-surface-raised" data-testid="add-bank"><Plus className="w-3.5 h-3.5" /> Add a bank account</button></div>}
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
            {preview && <PreviewBox p={preview} mapping={mapping} setMapping={setMapping} busy={busy} onReread={() => read(true)} onMatch={match} from={from} to={to}
              onUseFileDates={() => { setPeriod([preview.first_date, preview.last_date]); setPreview(null); }} />}
          </section>
        </>
      )}

      {review && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <div><b className="text-text">{review.bank_ledger}</b> · {dmy(review.period_from)} to {dmy(review.period_to)} · {review.counts.lines} bank lines, {review.counts.entries} entries in Tally
              {review.statements.map((s) => <span key={s.id} className="ml-2 text-xs text-text-muted">[{s.file_name}{s.balance_ok === false ? ': running balance breaks!' : ''}
                {!done && <button type="button" title="Remove this statement" aria-label={`Remove ${s.file_name}`} className="ml-1 text-error" onClick={() => act(() => api.delete(`/banking/reconciliations/${review.id}/statements/${s.id}`))}>×</button>}]</span>)}</div>
            <div className="flex flex-wrap items-center gap-2" data-testid="toolbar">
              {!done && side('in').open > 0 && <button type="button" onClick={() => setSettling('in')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary text-white text-xs font-bold hover:bg-primary-hover" data-testid="settle-open"><Send className="w-3.5 h-3.5" /> Settle deposits ({side('in').open})</button>}
              {!done && side('out').open > 0 && <button type="button" onClick={() => setSettling('out')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-primary/40 text-primary text-xs font-bold hover:bg-primary/10" data-testid="settle-out-open"><Send className="w-3.5 h-3.5" /> Settle payments ({side('out').open})</button>}
              {!done && <button type="button" onClick={() => setFinishing(true)} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold"><Lock className="w-3.5 h-3.5" /> Finish month</button>}
              {done && user?.role === 'admin' && <button type="button" onClick={undo} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold"><Undo2 className="w-3.5 h-3.5" /> Undo finish</button>}
              <div className="relative z-50">
                <button type="button" onClick={() => setMore(!more)} aria-haspopup="menu" aria-expanded={more} data-testid="more-open"
                  className={`relative z-50 inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-bold ${more ? 'bg-surface-raised' : ''}`}>More {more ? '▴' : '▾'}</button>
                {more && <>
                  <div className="fixed inset-0 z-40" onClick={() => setMore(false)} aria-hidden="true" />
                  <div role="menu" aria-label="More" className="absolute right-0 z-50 mt-1 w-72 rounded-lg border border-border bg-surface shadow-lg p-1.5 text-xs">
                    {!done && (side('in').open > 0 || side('out').open > 0) && <>
                      <div className="px-2.5 pt-1.5 pb-1 text-3xs font-bold uppercase tracking-wide text-text-muted">Not in Tally (Excel lists)</div>
                      <MenuItem testId="template-download-in" disabled={side('in').open === 0} onClick={() => { setMore(false); download('in'); }}><Download className="w-3.5 h-3.5" /> Download invoices - money in (Excel)</MenuItem>
                      <MenuItem testId="template-download-out" disabled={side('out').open === 0} onClick={() => { setMore(false); download('out'); }}><Download className="w-3.5 h-3.5" /> Download bills - money out (Excel)</MenuItem>
                      <MenuItem testId="template-download" onClick={() => { setMore(false); download('both'); }}><Download className="w-3.5 h-3.5" /> Download both in one file</MenuItem>
                      <hr className="my-1 border-border" /></>}
                    {!done && <MenuItem onClick={() => { setMore(false); setBankLedger(review.bank_ledger); setPeriod([review.period_from, review.period_to]); setReview(null); }}><Upload className="w-3.5 h-3.5" /> Add a statement</MenuItem>}
                    <div className="px-2.5 pt-1.5 pb-1 text-3xs font-bold uppercase tracking-wide text-text-muted">Look back</div>
                    {!done && <MenuItem testId="batches-open" onClick={() => { setMore(false); setMemory('batches'); }}><Undo2 className="w-3.5 h-3.5" /> Posted batches (undo)</MenuItem>}
                    <MenuItem testId="remembered-open" onClick={() => { setMore(false); setMemory('remembered'); }}><BookMarked className="w-3.5 h-3.5" /> Remembered payers and ledgers</MenuItem>
                    <MenuItem onClick={() => { setMore(false); setShowBrs(true); }}><FileText className="w-3.5 h-3.5" /> BRS statement</MenuItem>
                    <MenuItem onClick={() => { setMore(false); downloadFile(`/banking/reconciliations/${review.id}/excel`, {}, 'Bank_reconciliation.xlsx').catch(async (e) => error('Download failed', await downloadError(e, ''))); }}><Download className="w-3.5 h-3.5" /> Excel</MenuItem>
                    <hr className="my-1 border-border" />
                    {!done && <MenuItem onClick={() => { setMore(false); act(() => api.post(`/banking/reconciliations/${review.id}/rematch`), 'Matched again'); }}><RefreshCw className="w-3.5 h-3.5" /> Match again</MenuItem>}
                    <MenuItem onClick={() => { setMore(false); setReview(null); }}><X className="w-3.5 h-3.5" /> Close</MenuItem>
                    {!done && <MenuItem danger label="Delete this reconciliation" onClick={() => { setMore(false); remove(); }}><Trash2 className="w-3.5 h-3.5" /> Delete this reconciliation</MenuItem>}
                  </div></>}
              </div>
            </div>
          </div>

          {done && <div className="rounded-lg border border-success/40 bg-success/10 p-3 text-sm flex items-center gap-2" data-testid="finished-banner">
            <Lock className="w-4 h-4 text-success" /> Finished by {review.finished_by} on {dmy((review.finished_at || '').slice(0, 10))}. Locked: nothing can be changed{user?.role === 'admin' ? ' unless you undo it' : ' (an admin can undo it)'}.{review.note ? ` Note: ${review.note}` : ''}</div>}
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-3" role="group" aria-label="Show">
            {([['bank_only', 'Not in Tally', review.counts.bank_only, review.counts.bank_only ? 'text-error' : 'text-success', `Bank entries to post or explain${review.counts.explained ? ` · ${review.counts.explained} explained` : ''}`],
               ['suggested', 'Suggested', review.counts.suggested, 'text-warn', 'Probably right: accept or change'],
               ['matched', 'Matched', review.counts.matched, 'text-success', 'Same money in bank and Tally'],
               ['books_only', 'Not in the bank', review.counts.books_only, 'text-info', `In Tally, not in the bank yet${review.counts.stale ? ` · ${review.counts.stale} stale cheque(s)` : ''}`]] as [Tab, string, number, string, string][]).map(([k, t, n, tone, sub]) => (
              <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(tab === k ? 'look' : k)} data-testid={`box-${k}`}
                className={`text-left rounded-xl border bg-surface p-4 min-w-0 ${tab === k ? 'border-primary ring-2 ring-primary/30' : 'border-border hover:border-primary/40'}`}>
                <div className="text-sm font-semibold text-text-muted">{t}</div>
                <div className={`text-2xl font-bold font-mono mt-1 ${tone}`}>{n}</div>
                <div className="text-xs mt-1 text-text-muted">{sub}</div></button>))}
          </div>

          {b && (
            <div data-testid="bridge" className="space-y-1.5">
              {(() => {
                const pendingWork = review.counts.bank_only > 0 || review.counts.suggested > 0;
                const unexp = b.unexplained != null && Math.abs(b.unexplained) >= 0.005;
                const boxTone = unexp ? 'border-error/40 bg-error/5' : pendingWork ? 'border-warn/40 bg-warn/10' : 'border-success/40 bg-success/10';
                return (
                  <div className={`rounded-xl border p-3 text-sm ${boxTone}`}>
                    <b>{review.counts.bank_only} {review.counts.bank_only === 1 ? 'entry is' : 'entries are'} not in Tally yet.</b>{' '}
                    {review.counts.suggested} suggestion{review.counts.suggested === 1 ? ' is' : 's are'} waiting for you.{' '}
                    {b.unexplained != null && (unexp
                      ? <span className="inline-flex items-center gap-1 font-bold text-error"><AlertTriangle className="w-4 h-4" /> {formatINR(b.unexplained)} not explained</span>
                      : pendingWork
                        ? <span className="inline-flex items-center gap-1 font-semibold text-text-muted">Statement bridge adds up (₹0.00 difference once posted or explained)</span>
                        : <span className="inline-flex items-center gap-1 font-bold text-success"><CheckCircle2 className="w-4 h-4" /> nothing unexplained</span>)}
                  </div>
                );
              })()}
              <details className="text-sm rounded-xl border border-border bg-surface px-3 py-2">
                <summary className="cursor-pointer text-primary text-xs font-bold">Show the full figures (books, bank, difference)</summary>
                <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1">
                  <span>Books {b.books == null ? '?' : formatINR(b.books)}</span><span>+ issued, not presented {formatINR(b.issued_not_presented)}</span>
                  <span>− deposits not credited {formatINR(b.deposits_not_credited)}</span><span>+ bank only in {formatINR(b.bank_only_in)}</span>
                  <span>− bank only out {formatINR(b.bank_only_out)}</span><span>= <b>{b.expected_bank == null ? '?' : formatINR(b.expected_bank)}</b></span>
                  <span>Bank statement <b>{b.bank_closing == null ? '?' : formatINR(b.bank_closing)}</b></span>
                </div>
              </details>
            </div>)}
          {review.missing_in_tally.length > 0 && <div className="rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm" role="alert">{review.missing_in_tally.length} matched Tally entr{review.missing_in_tally.length === 1 ? 'y is' : 'ies are'} no longer in Tally (deleted or changed). Unlink and match again.</div>}
          {problem && <div className="rounded-lg border border-error/40 bg-error/5 p-3 text-sm text-error" role="alert">{problem}</div>}

          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Money">
            {([['all', 'All money', null], ['in', 'Money in (Invoices)', side('in')], ['out', 'Money out (Bills)', side('out')]] as ['all' | 'in' | 'out', string, ReturnType<typeof side> | null][]).map(([k, t, sd]) => (
              <button key={k} type="button" aria-pressed={flow === k} onClick={() => setFlow(k)} data-testid={`flow-${k}`}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold border ${flow === k ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:text-text'}`}>
                {t}{sd ? ` · ${sd.n} line${sd.n === 1 ? '' : 's'} · ${formatINR(sd.total)}${sd.missing ? ` · ${sd.missing} not in Tally` : ''}` : ''}</button>))}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Lines to show">
              {([['look', `To look at (${review.counts.suggested + review.counts.bank_only + review.counts.books_only})`], ['all', 'All lines']] as [Tab, string][]).map(([k, t]) => (
                <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold border ${tab === k ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:text-text'}`}>{t}</button>))}
            </div>
            <div className="flex gap-2">
              <input aria-label="Search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search UTR, name, amount" className={`${input} w-56 text-xs`} />
              {!done && suggestedIds.length > 0 && <button type="button" onClick={() => act(() => api.post(`/banking/reconciliations/${review.id}/accept`, { match_ids: suggestedIds }), 'Suggestions accepted')}
                className="px-3 py-1.5 rounded-lg bg-primary text-white text-xs font-bold">Accept all suggestions ({suggestedIds.length})</button>}
            </div>
          </div>

          {!done && selectedLines.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-primary/40 bg-primary/10 px-3 py-2 text-xs" data-testid="bulk-bar">
              <div>
                <b>{selectedLines.length}</b> selected
                {' · '}
                {selMixed
                  ? <span className="text-error font-semibold">Mixed Out ({selOut.length}) and In ({selIn.length}) — select only Money out or only Money in together</span>
                  : <span className="font-mono font-semibold">{selOut.length ? 'Out' : 'In'} {formatINR(selTotal)}</span>}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {selMixed && <button type="button" onClick={() => setSelected(new Set(selOut.map((x) => x.id)))} className="px-2.5 py-1 rounded-lg border border-border font-semibold hover:bg-surface">Keep Out only ({selOut.length})</button>}
                {!selMixed && (
                  <button type="button" onClick={() => setPosting(selectedLines)} data-testid="bulk-post-open"
                    className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-primary text-white font-bold hover:bg-primary-hover">
                    <Send className="w-3.5 h-3.5" /> Post {selectedLines.length} in Tally
                  </button>
                )}
                <button type="button" onClick={() => setSelected(new Set())} className="px-2.5 py-1 rounded-lg border border-border font-semibold hover:bg-surface">Clear</button>
              </div>
            </div>
          )}

          {bulkResult && (
            <div className={`rounded-xl border p-3 text-xs space-y-1.5 ${bulkResult.failed.length ? 'border-warn/40 bg-warn/10' : 'border-success/40 bg-success/10'}`} data-testid="bulk-result">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span><b>{bulkResult.done.length}</b> entry(ies) posted in Tally{bulkResult.ledger ? ` (${bulkResult.ledger})` : ''} and matched with the bank lines.</span>
                <div className="flex items-center gap-2">
                  {!done && bulkResult.batch && bulkResult.done.length > 0 && (
                    <button type="button" disabled={!!busy} onClick={() => undoBulk(bulkResult.batch!)} data-testid="undo-bulk-batch"
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-error/40 text-error font-bold hover:bg-error/10 disabled:opacity-50">
                      <Undo2 className="w-3.5 h-3.5" /> {busy === 'undo-bulk' ? 'Undoing...' : 'Undo this batch'}
                    </button>
                  )}
                  <button type="button" aria-label="Dismiss result" onClick={() => setBulkResult(null)} className="p-0.5 text-text-muted hover:text-text"><X className="w-3.5 h-3.5" /></button>
                </div>
              </div>
              {bulkResult.failed.map((f) => <div key={f.line_id} className="text-error">Not posted{f.date ? ` (${dmy(f.date)})` : ''}: {f.message}</div>)}
            </div>
          )}

          <section className="rounded-xl border border-border bg-surface overflow-x-auto" aria-label="Lines">
            <table className="w-full text-sm">
              <thead className="bg-surface-raised text-text-muted"><tr>
                {!done && <th className="px-2 py-2.5 text-left w-8">
                  {filteredBankOnly.length > 0 && (
                    <input type="checkbox" aria-label="Select all" title={`Select all ${filteredBankOnly.length} filtered bank-only line(s)`}
                      ref={(el) => { if (el) el.indeterminate = someFilteredSelected && !allFilteredSelected; }}
                      checked={allFilteredSelected} onChange={toggleAllFiltered} />
                  )}
                </th>}
                <th className="px-3 py-2.5 text-left font-semibold">Date</th><th className="px-3 py-2.5 text-left font-semibold">Bank line</th>
                <th className="px-3 py-2.5 text-right font-semibold">Out</th><th className="px-3 py-2.5 text-right font-semibold">In</th>
                <th className="px-3 py-2.5 text-left font-semibold">Tally entry</th><th className="px-3 py-2.5 text-left font-semibold">Status</th></tr></thead>
              <tbody>
                {view.rows.map((x) => 'books' in x ? (
                  <tr key={`b${x.master_id}`} className="border-t border-border align-top" data-testid="books-row">
                    {!done && <td className="px-2 py-2 w-8" />}
                    <td className="px-3 py-2 text-text-muted">-</td><td className="px-3 py-2 text-text-muted">not in the bank</td><td /><td />
                    <td className="px-3 py-2">{x.type} {x.number} · {dmy(x.date)} · {x.party} · {formatINR(x.amount)} {x.direction === 'out' ? 'out' : 'in'}{x.refs.length ? <div className="text-2xs text-text-muted font-mono">{x.refs.join(', ')}</div> : null}</td>
                    <td className="px-3 py-2"><span className={`inline-block px-2 py-0.5 rounded-full border text-2xs font-bold ${BADGE.books_only}`}>Books only</span>
                      <div className="text-2xs text-text-muted">{x.direction === 'out' ? 'issued, not presented yet' : 'deposited, not credited yet'}{x.age_days != null && x.age_days > 0 ? ` · ${x.age_days} days` : ''}</div>
                      {x.stale && x.direction === 'out' && <div className="text-2xs font-bold text-error" data-testid="stale">Stale: over 90 days. Ask the party, or cancel it in Tally.</div>}
                      {x.stale && x.direction === 'in' && <div className="text-2xs font-bold text-warn">Over 90 days: check with the bank.</div>}</td>
                  </tr>) : (
                  <tr key={x.id} className={`border-t border-border align-top ${selected.has(x.id) ? 'bg-primary/5' : ''}`} data-testid="bank-row">
                    {!done && <td className="px-2 py-2 w-8">
                      {x.status === 'bank_only' && (
                        <input type="checkbox" aria-label={`Select ${x.narration || dmy(x.date)}`}
                          checked={selected.has(x.id)} onChange={() => toggleLine(x.id)} />
                      )}
                    </td>}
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
                        {x.status === 'bank_only' && <button type="button" onClick={() => setPosting([x])} className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded border border-primary/40 text-primary text-2xs font-bold"><Send className="w-3 h-3" /> Post in Tally</button>}
                        {x.status === 'bank_only' && !x.reverses && (x.kind === 'receipt' || x.kind === 'payment') && <button type="button" onClick={() => elsewhere(x)} className="px-2 py-0.5 rounded border border-border text-2xs font-bold">{x.out ? 'Pay Bill' : 'Receive Payment'}</button>}
                        {x.status === 'bank_only' && <button type="button" onClick={() => { const r = window.prompt('Why is this bank line not in Tally? (it is listed in the BRS)'); if (r) act(() => api.put(`/banking/reconciliations/${review.id}/lines/${x.id}/explain`, { reason: r })); }} className="px-2 py-0.5 rounded border border-border text-2xs font-bold">Explain</button>}
                        {x.status === 'explained' && <button type="button" onClick={() => act(() => api.put(`/banking/reconciliations/${review.id}/lines/${x.id}/explain`, { reason: '' }))} className="px-2 py-0.5 rounded border border-border text-2xs font-bold">Remove why</button>}
                      </div>}
                    </td>
                  </tr>))}
                {rows.length === 0 && <tr><td colSpan={done ? 6 : 7} className="p-6 text-center text-text-muted">{tab === 'look' ? 'Nothing to look at: every bank line is matched.' : 'Nothing here.'}</td></tr>}
              </tbody></table>
            <LinePages total={rows.length} page={view.page} pages={view.pages} from={view.from} to={view.to} size={size} onPage={setPage} onSize={setSize} />
          </section>
          {!done && <p className="text-xs text-text-muted">Bank only: post it in Tally (charges, interest, a transfer, any ledger), enter a customer receipt or supplier payment on its own screen and click Match again, or explain why it stays out. When nothing is left to look at, finish the month.</p>}
        </>
      )}
    </div>
  );
};

const PreviewBox: React.FC<{ p: Preview; mapping: Record<string, number>; setMapping: (m: Record<string, number>) => void; busy: string; onReread: () => void; onMatch: () => void; from: string; to: string; onUseFileDates: () => void }> = ({ p, mapping, setMapping, busy, onReread, onMatch, from, to, onUseFileDates }) => (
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
    {p.first_date && p.last_date && (p.first_date < from || p.last_date > to) && (
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 p-2 text-xs" data-testid="file-dates">
        <span>The file runs from <b>{dmy(p.first_date)}</b> to <b>{dmy(p.last_date)}</b>, but the dates chosen above are {dmy(from)} to {dmy(to)}.</span>
        <button type="button" onClick={onUseFileDates} className="px-3 py-1 rounded-lg bg-primary text-white font-bold">Use the file's dates</button>
      </div>)}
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

type Sure = { named?: boolean; line_id: number; date: string; amount: number; narration: string; ref: string; how: string; party: string; doc: string; doc_balance: number; writeoff: number; roundoff: number };
type Unsure = { line_id: number; date: string; amount: number; narration: string; ref: string; party: string; why: string };
type Settled = { done: { line_id: number }[]; failed: { line_id: number; message: string; party?: string; doc?: string }[]; batch?: string | null };
type Plan = { ready: Record<string, any>[]; part?: Record<string, any>[]; split?: Record<string, any>[]; to_ledger?: Record<string, any>[]; needs_you: Record<string, any>[]; open_invoices?: number; open_bills?: number; not_bills?: number };

/** Every deposit (invoices) or payment (bills) not in Tally, with the invoice / bill it settles. The sure ones are posted together;
 *  for the rest it says why not. */
const SettleModal: React.FC<{ review: Review; direction: 'in' | 'out'; onClose: () => void; onDone: (r: Review) => void; onOpenLine: (l: Line) => void }> = ({ review, direction, onClose, onDone, onOpenLine }) => {
  const qc = useQueryClient();
  const { error } = useToast();
  const inn = direction === 'in';
  const word = inn ? { thing: 'deposit', doc: 'invoice', party: 'customer', voucher: 'receipt', title: 'Settle the deposits against invoices' } : { thing: 'payment', doc: 'bill', party: 'supplier', voucher: 'payment', title: 'Settle the payments against bills' };
  const plan = useQuery<Plan>({
    queryKey: ['settle-plan', review.id, direction, review.counts.bank_only], retry: false, staleTime: 0, gcTime: 0,
    queryFn: async () => (await api.get(`/banking/reconciliations/${review.id}/settle-plan`, { params: { direction } })).data });
  const [off, setOff] = useState<Set<number>>(new Set());          // the sure lines the user switched off
  const [partOn, setPartOn] = useState<Set<number>>(new Set());    // the part payments the user ticked (none until ticked)
  const [splitOn, setSplitOn] = useState<Set<number>>(new Set());  // one deposit for several invoices: ticked by the user
  const [ledgerOff, setLedgerOff] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState('');
  const [result, setResult] = useState<Settled | null>(null);
  // one shape for both sides
  const ready: Sure[] = (plan.data?.ready || []).map((r) => inn
    ? { named: r.named, line_id: r.line_id, date: r.date, amount: r.amount, narration: r.narration, ref: r.ref, how: r.how, party: r.customer, doc: r.invoice_ref, doc_balance: r.invoice_balance, writeoff: r.writeoff, roundoff: r.roundoff }
    : { named: r.named, line_id: r.line_id, date: r.date, amount: r.amount, narration: r.narration, ref: r.ref, how: r.how, party: r.vendor, doc: r.bill_ref, doc_balance: r.bill_balance, writeoff: 0, roundoff: 0 });
  // a match by amount alone (the payer's name is not in the narration) may be somebody else's money: not ticked until the user ticks it
  const seeded = useRef('');
  useEffect(() => {
    const key = `${review.id}|${direction}|${plan.dataUpdatedAt}`;
    if (!plan.data || seeded.current === key) return;
    seeded.current = key;
    setOff(new Set((plan.data.ready || []).filter((r) => r.named === false).map((r) => r.line_id)));
  }, [plan.data, plan.dataUpdatedAt, review.id, direction]);
  const parts: (Sure & { left: number })[] = (plan.data?.part || []).map((r) => ({ line_id: r.line_id, date: r.date, amount: r.amount, narration: r.narration, ref: r.ref, how: r.how, party: r.customer, doc: r.invoice_ref, doc_balance: r.invoice_balance, writeoff: 0, roundoff: 0, left: r.left }));
  const needs: Unsure[] = (plan.data?.needs_you || []).map((u) => ({ line_id: u.line_id, date: u.date, amount: u.amount, narration: u.narration, ref: u.ref, party: (inn ? u.customer : u.vendor) || '', why: u.why }));
  const splits = plan.data?.split || [];
  // A part payment / split can be planned against what an earlier unposted one leaves on the invoice (`after`): ticking it ticks the earlier
  // line too, and unticking the earlier line unticks the ones that follow.
  const deps: Record<number, number[]> = {};
  for (const r of [...(plan.data?.part || []), ...splits]) deps[r.line_id as number] = (r.after as number[]) || [];
  const flip = (id: number) => {
    const turnOn = !(partOn.has(id) || splitOn.has(id));
    const ids = new Set<number>([id]);
    for (let grew = true; grew;) {
      grew = false;
      for (const [k, v] of Object.entries(deps)) {
        const kid = Number(k);
        const hit = turnOn ? ids.has(kid) && v.some((x) => !ids.has(x)) : v.some((x) => ids.has(x)) && !ids.has(kid);
        if (!hit) continue;
        if (turnOn) v.forEach((x) => ids.add(x)); else ids.add(kid);
        grew = true;
      }
    }
    const upd = (o: Set<number>) => { const n = new Set(o); ids.forEach((i) => (turnOn ? n.add(i) : n.delete(i))); return n; };
    setPartOn(upd); setSplitOn(upd);
  };
  const toLedger = plan.data?.to_ledger || [];
  const ledgerChosen = toLedger.filter((r) => !ledgerOff.has(r.line_id));
  const chosen = [...ready.filter((r) => !off.has(r.line_id)), ...parts.filter((r) => partOn.has(r.line_id)), ...splits.filter((r) => splitOn.has(r.line_id)).map((r) => ({ line_id: r.line_id, amount: r.amount as number }))];
  const total = chosen.reduce((a, r) => a + r.amount, 0);
  const send = async (path: string, body: unknown, key: string) => {
    setBusy(key);
    try {
      const r = await api.post<Review & { settled?: Settled }>(path, body);
      const same = r.data.counts.bank_only === review.counts.bank_only;
      onDone(r.data); qc.invalidateQueries({ queryKey: [inn ? 'unpaid-invoices' : 'unpaid-bills'] });
      if (same) await plan.refetch();      // the plan's query key holds the count: when it changed, the plan is fetched again by itself
      return r.data;
    } catch (e) { error('Not posted', apiError(e, 'Tally did not accept it.')); return null; } finally { setBusy(''); }
  };
  const settle = async () => {
    const r = await send(`/banking/reconciliations/${review.id}/settle`, { line_ids: chosen.map((c) => c.line_id), direction }, 'settle');
    if (r?.settled) setResult(r.settled);
  };
  const settleLedgers = async () => {
    const r = await send(`/banking/reconciliations/${review.id}/settle-ledgers`, { line_ids: ledgerChosen.map((c) => c.line_id), direction }, 'ledgers');
    if (r?.settled) setResult(r.settled);
  };
  const undoBatch = async (id: string) => {
    if (!window.confirm('Undo this batch? Every voucher it posted is deleted in Tally, and the bank lines are "not in Tally" again.')) return;
    setBusy('undo');
    try {
      const r = await api.post<Review>(`/banking/reconciliations/${review.id}/batches/${id}/undo`);
      const same = r.data.counts.bank_only === review.counts.bank_only;
      onDone(r.data); setResult(null); qc.invalidateQueries({ queryKey: [inn ? 'unpaid-invoices' : 'unpaid-bills'] });
      if (same) await plan.refetch();
    } catch (e) { error('Not undone', apiError(e, 'Tally did not delete it.')); } finally { setBusy(''); }
  };
  const onAccount = async (u: Unsure) => {
    if (!window.confirm(`Receive ${formatINR(u.amount)} from ${u.party} on account (not against an invoice), dated ${dmy(u.date)}?`)) return;
    await send(`/banking/reconciliations/${review.id}/lines/${u.line_id}/receive`, { customer: u.party }, `acc${u.line_id}`);
  };
  const findLine = (id: number) => review.lines.find((l) => l.id === id);
  const openCount = (plan.data?.open_invoices ?? plan.data?.open_bills) ?? 0;
  return (
    <Modal wide label={inn ? 'Settle deposits' : 'Settle payments'} title={word.title} onClose={onClose}
      footer={<><button type="button" onClick={onClose} className="px-3 py-1.5 rounded-lg border border-border text-xs font-bold">Close</button>
        <button type="button" onClick={settle} disabled={!!busy || chosen.length === 0} data-testid="settle-go" className="px-3 py-1.5 rounded-lg bg-primary text-white text-xs font-bold disabled:opacity-50">
          {busy === 'settle' ? 'Posting in Tally...' : `Post ${chosen.length} ${word.thing}${chosen.length === 1 ? '' : 's'} (${formatINR(total)})`}</button></>}>
      {plan.isLoading && <div className="text-text-muted">Reading the open {word.doc}s from Tally...</div>}
      {plan.isError && <div className="rounded-lg border border-error/40 bg-error/5 p-3 text-error" role="alert">{apiError(plan.error, `Could not read the open ${word.doc}s.`)}</div>}
      {result && (
        <div className="rounded-lg border border-success/40 bg-success/10 p-3 space-y-1" data-testid="settle-result">
          <div><b>{result.done.length}</b> {word.voucher}(s) posted in Tally and matched with the bank lines.</div>
          {result.failed.map((f) => <div key={f.line_id} className="text-error">Not posted{f.party ? ` (${f.party} ${f.doc || ''})` : ''}: {f.message}</div>)}
          {result.batch && result.done.length > 0 && <button type="button" disabled={!!busy} onClick={() => undoBatch(result.batch!)} data-testid="undo-batch" className="mt-1 inline-flex items-center gap-1 px-2 py-1 rounded-md border border-border font-bold hover:bg-surface-raised"><Undo2 className="w-3 h-3" /> Undo this batch</button>}
        </div>)}
      {plan.data && (
        <>
          <div className="text-xs text-text-muted">{openCount} open {word.doc}(s) in Tally. Each {word.voucher} carries the bank's date and UTR / cheque number and the way of payment.{inn
            ? ' A deposit a few paise off its invoice is closed with a small write-off (short) or round-off (extra).' : ' A payment must equal the bill: an advance is not allowed.'}</div>
          <h4 className="font-bold text-text">Sure ({ready.length}): will be {inn ? 'received against the invoice' : 'paid against the bill'}</h4>
          {ready.length === 0 && <div className="text-text-muted">No {word.thing} matches one open {word.doc} exactly.</div>}
          {ready.length > 0 && (
            <table className="w-full text-xs" data-testid="settle-ready"><thead className="text-text-muted"><tr>
              <th className="px-2 py-1.5 text-left"><input type="checkbox" aria-label="All" checked={off.size === 0} onChange={(e) => setOff(e.target.checked ? new Set() : new Set(ready.map((r) => r.line_id)))} /></th>
              <th className="px-2 py-1.5 text-left">Bank date</th><th className="px-2 py-1.5 text-right">{inn ? 'Deposit' : 'Payment'}</th><th className="px-2 py-1.5 text-left">{inn ? 'Customer' : 'Supplier'} / {word.doc}</th><th className="px-2 py-1.5 text-left">Why</th></tr></thead>
              <tbody>{ready.map((r) => (
                <tr key={r.line_id} className="border-t border-border align-top">
                  <td className="px-2 py-1.5"><input type="checkbox" aria-label={`${inn ? 'Receive' : 'Pay'} ${r.party} ${r.doc}`} checked={!off.has(r.line_id)}
                    onChange={() => setOff((o) => { const n = new Set(o); if (n.has(r.line_id)) n.delete(r.line_id); else n.add(r.line_id); return n; })} /></td>
                  <td className="px-2 py-1.5 font-mono">{dmy(r.date)}</td><td className="px-2 py-1.5 text-right font-mono">{formatINR(r.amount)}</td>
                  <td className="px-2 py-1.5"><b>{r.party}</b> · {r.doc} <span className="text-text-muted">({formatINR(r.doc_balance)})</span>
                    {r.writeoff > 0 && <div className="text-warn">written off {formatINR(r.writeoff)}</div>}{r.roundoff > 0 && <div className="text-warn">rounded off {formatINR(r.roundoff)}</div>}</td>
                  <td className="px-2 py-1.5 text-text-muted">{r.how}{r.named === false && <div className="text-warn">Not ticked: the name is not in the narration, so check it is the same person.</div>}</td></tr>))}</tbody></table>)}
          {parts.length > 0 && (
            <>
              <h4 className="font-bold text-text pt-2">Part payments ({parts.length}): tick the ones that are right</h4>
              <div className="text-xs text-text-muted">The customer's name is in the narration and the deposit is less than their oldest open invoice (an instalment). Nothing is ticked until you tick it.</div>
              <table className="w-full text-xs" data-testid="settle-part"><tbody>{parts.map((r) => (
                <tr key={r.line_id} className="border-t border-border align-top">
                  <td className="px-2 py-1.5"><input type="checkbox" aria-label={`Part payment ${r.party} ${r.doc} ${r.date}`} checked={partOn.has(r.line_id)}
                    onChange={() => flip(r.line_id)} /></td>
                  <td className="px-2 py-1.5 font-mono">{dmy(r.date)}</td><td className="px-2 py-1.5 text-right font-mono">{formatINR(r.amount)}</td>
                  <td className="px-2 py-1.5"><b>{r.party}</b> · {r.doc} <span className="text-text-muted">({formatINR(r.doc_balance)}, {formatINR(r.left)} stays due)</span></td></tr>))}</tbody></table>
            </>)}
          {splits.length > 0 && (
            <>
              <h4 className="font-bold text-text pt-2">One deposit, several invoices ({splits.length}): tick the ones that are right</h4>
              <div className="text-xs text-text-muted">The deposit pays this customer's oldest open invoices in turn. One Receipt is posted for each invoice, all with the same UTR.</div>
              <table className="w-full text-xs" data-testid="settle-split"><tbody>{splits.map((r) => (
                <tr key={r.line_id} className="border-t border-border align-top">
                  <td className="px-2 py-1.5"><input type="checkbox" aria-label={`Split ${r.customer} ${r.date}`} checked={splitOn.has(r.line_id)}
                    onChange={() => flip(r.line_id)} /></td>
                  <td className="px-2 py-1.5 font-mono">{dmy(r.date)}</td><td className="px-2 py-1.5 text-right font-mono">{formatINR(r.amount)}</td>
                  <td className="px-2 py-1.5"><b>{r.customer}</b>
                    {(r.allocations as { invoice_ref: string; amount: number; full: boolean }[]).map((a) => <div key={a.invoice_ref}>{a.invoice_ref}: {formatINR(a.amount)} {a.full ? '' : <span className="text-warn">(part)</span>}</div>)}
                    <div className="text-text-muted">{r.how}</div></td></tr>))}</tbody></table>
            </>)}
          {toLedger.length > 0 && (
            <>
              <h4 className="font-bold text-text pt-2">Remembered ledgers ({toLedger.length}): the same as last time</h4>
              <table className="w-full text-xs" data-testid="settle-ledgers"><tbody>{toLedger.map((r) => (
                <tr key={r.line_id} className="border-t border-border align-top">
                  <td className="px-2 py-1.5"><input type="checkbox" aria-label={`Post ${r.ledger} ${r.date}`} checked={!ledgerOff.has(r.line_id)}
                    onChange={() => setLedgerOff((o) => { const n = new Set(o); if (n.has(r.line_id)) n.delete(r.line_id); else n.add(r.line_id); return n; })} /></td>
                  <td className="px-2 py-1.5 font-mono">{dmy(r.date)}</td><td className="px-2 py-1.5 text-right font-mono">{formatINR(r.amount)}</td>
                  <td className="px-2 py-1.5"><div className="text-text-muted truncate max-w-[260px]" title={r.narration}>{r.narration}</div><b>{r.ledger}</b> <span className="text-text-muted">{r.how}</span></td></tr>))}</tbody></table>
              <button type="button" onClick={settleLedgers} disabled={!!busy || ledgerChosen.length === 0} data-testid="settle-ledgers-go" className="px-3 py-1.5 rounded-lg border border-primary/40 text-primary text-xs font-bold hover:bg-primary/10 disabled:opacity-50">
                {busy === 'ledgers' ? 'Posting in Tally...' : `Post ${ledgerChosen.length} to their remembered ledgers`}</button>
            </>)}
          {needs.length > 0 && (
            <>
              <h4 className="font-bold text-text pt-2">Need you ({needs.length}): not sure which {word.doc}</h4>
              <table className="w-full text-xs" data-testid="settle-needs"><tbody>{needs.map((u) => (
                <tr key={u.line_id} className="border-t border-border align-top">
                  <td className="px-2 py-1.5 font-mono whitespace-nowrap">{dmy(u.date)}</td><td className="px-2 py-1.5 text-right font-mono whitespace-nowrap">{formatINR(u.amount)}</td>
                  <td className="px-2 py-1.5"><div className="text-text-muted truncate max-w-[260px]" title={u.narration}>{u.narration}</div><div>{u.why}</div></td>
                  <td className="px-2 py-1.5 text-right whitespace-nowrap space-x-1">
                    {inn && u.party && <button type="button" disabled={!!busy} onClick={() => onAccount(u)} className="px-2 py-1 rounded-md border border-border font-bold hover:bg-surface-raised">On account from {u.party}</button>}
                    <button type="button" onClick={() => { const l = findLine(u.line_id); if (l) onOpenLine(l); }} className="px-2 py-1 rounded-md border border-primary/40 text-primary font-bold hover:bg-primary/10">Choose...</button></td></tr>))}</tbody></table>
            </>)}
          {!inn && (plan.data.not_bills ?? 0) > 0 && <div className="text-xs text-text-muted" data-testid="not-bills">{plan.data.not_bills} other payment(s) are not for a supplier bill (salaries, expenses, transfers): use Post in Tally on each line to post them to their ledger.</div>}
        </>)}
    </Modal>
  );
};

type Remembered = { payers: Record<string, { customer: string; name?: string; n: number }>; ledgers: Record<string, { ledger: string; name?: string; n: number }> };

/** What TallyFlow has learned for this company: which payer pays for which customer, where recurring money goes. Each can be forgotten. */
const RememberedModal: React.FC<{ company: string; onClose: () => void }> = ({ company, onClose }) => {
  const q = useQuery<Remembered>({ queryKey: ['bank-remembered', company], retry: false, staleTime: 0, gcTime: 0,
    queryFn: async () => (await api.get('/banking/remembered', { params: { company } })).data });
  const { error } = useToast();
  const forget = async (what: 'payer' | 'ledger', key: string) => {
    try { await api.delete('/banking/remembered', { params: { company, what, key } }); await q.refetch(); }
    catch (e) { error('Not forgotten', apiError(e, 'That did not work.')); }
  };
  const payers = Object.entries(q.data?.payers || {});
  const ledgers = Object.entries(q.data?.ledgers || {});
  return (
    <Modal label="Remembered" title="What TallyFlow remembers" onClose={onClose}
      footer={<button type="button" onClick={onClose} className="px-3 py-1.5 rounded-lg border border-border text-xs font-bold">Close</button>}>
      {q.isLoading && <div className="text-text-muted">Reading...</div>}
      {q.isError && <div className="text-error" role="alert">{apiError(q.error, 'Could not read it.')}</div>}
      {q.data && (
        <>
          <div className="text-xs text-text-muted">Learned from what you posted. It only helps TallyFlow suggest: nothing is posted without your click. Forget a line if it is wrong.</div>
          <h4 className="font-bold text-text">Who pays for whom ({payers.length})</h4>
          {payers.length === 0 && <div className="text-text-muted">Nothing yet. When you post a deposit to a customer whose name is not in the narration, it is remembered here.</div>}
          <ul className="space-y-1" data-testid="remembered-payers">{payers.map(([k, v]) => (
            <li key={k} className="flex items-center justify-between gap-2 border-t border-border pt-1"><span><b>{v.name || k}</b> pays for <b>{v.customer}</b> <span className="text-text-muted">({v.n}x)</span></span>
              <button type="button" onClick={() => forget('payer', k)} aria-label={`Forget ${k}`} className="px-2 py-1 rounded-md border border-border font-bold hover:bg-surface-raised">Forget</button></li>))}</ul>
          <h4 className="font-bold text-text pt-2">Where money goes ({ledgers.length})</h4>
          {ledgers.length === 0 && <div className="text-text-muted">Nothing yet. When you post a line to a ledger such as Rent or Salaries, it is remembered here.</div>}
          <ul className="space-y-1" data-testid="remembered-ledgers">{ledgers.map(([k, v]) => (
            <li key={k} className="flex items-center justify-between gap-2 border-t border-border pt-1"><span>{k.startsWith('in|') ? 'Money from' : 'Money to'} <b>{v.name || k.slice(k.indexOf('|') + 1)}</b> goes to <b>{v.ledger}</b> <span className="text-text-muted">({v.n}x)</span></span>
              <button type="button" onClick={() => forget('ledger', k)} aria-label={`Forget ${k}`} className="px-2 py-1 rounded-md border border-border font-bold hover:bg-surface-raised">Forget</button></li>))}</ul>
        </>)}
    </Modal>
  );
};

type Batch = { id: string; at: string; by: string; kind: string; direction: string; undone: boolean; items: { line_id: number; amount: number; party: string; date: string }[] };

/** The batches posted from this reconciliation: one click deletes, in Tally, every voucher a batch posted. */
const BatchesModal: React.FC<{ review: Review; onClose: () => void; onDone: (r: Review) => void }> = ({ review, onClose, onDone }) => {
  const q = useQuery<{ batches: Batch[] }>({ queryKey: ['bank-batches', review.id], retry: false, staleTime: 0, gcTime: 0,
    queryFn: async () => (await api.get(`/banking/reconciliations/${review.id}/batches`)).data });
  const { error, success } = useToast();
  const [busy, setBusy] = useState('');
  const undo = async (b: Batch) => {
    if (!window.confirm(`Undo this batch of ${b.items.length} ${b.kind}? Each voucher is deleted in Tally, and the bank lines are "not in Tally" again.`)) return;
    setBusy(b.id);
    try {
      const r = await api.post<Review & { undone: { done: unknown[]; failed: { message: string }[] } }>(`/banking/reconciliations/${review.id}/batches/${b.id}/undo`);
      onDone(r.data); await q.refetch();
      if (r.data.undone.failed.length) error('Part of it was not undone', r.data.undone.failed.map((f) => f.message).join(' '));
      else success('Batch undone', `${r.data.undone.done.length} voucher(s) deleted in Tally.`);
    } catch (e) { error('Not undone', apiError(e, 'Tally did not delete it.')); } finally { setBusy(''); }
  };
  const list = q.data?.batches || [];
  return (
    <Modal label="Posted batches" title="Posted batches" onClose={onClose}
      footer={<button type="button" onClick={onClose} className="px-3 py-1.5 rounded-lg border border-border text-xs font-bold">Close</button>}>
      {q.isLoading && <div className="text-text-muted">Reading...</div>}
      {q.data && list.length === 0 && <div className="text-text-muted">Nothing was posted in a batch from this month yet. Settle deposits, Settle payments and the remembered ledgers make batches.</div>}
      <ul className="space-y-2" data-testid="batches">{list.map((b) => (
        <li key={b.id} className="border-t border-border pt-2 flex items-start justify-between gap-2">
          <span><b>{b.items.length} {b.kind}</b> · {formatINR(b.items.reduce((a, i) => a + i.amount, 0))} · {b.by}, {b.at.replace('T', ' ')}
            <div className="text-text-muted">{b.items.slice(0, 4).map((i) => i.party).join(', ')}{b.items.length > 4 ? '...' : ''}</div></span>
          {b.undone ? <span className="text-text-muted font-semibold">Undone</span>
            : <button type="button" disabled={!!busy} onClick={() => undo(b)} data-testid="undo-batch-list" className="px-2 py-1 rounded-md border border-error/40 text-error font-bold disabled:opacity-50">{busy === b.id ? 'Deleting in Tally...' : 'Undo'}</button>}
        </li>))}</ul>
    </Modal>
  );
};

type PostKind = 'customer' | 'charges' | 'interest' | 'contra' | 'other';
type OpenInv = { customer: string; ref: string; date: string; amount: number; original_amount: number };
type BulkResult = { done: { line_id: number; date?: string; ledger?: string; amount?: number }[]; failed: { line_id: number; date?: string; message: string }[]; batch?: string | null; ledger?: string };

/** Post one or more bank-only lines in Tally: bank charges (GST split out), interest, a transfer to your own bank / cash, or any ledger. */
const PostModal: React.FC<{ review: Review; lines: Line[]; company: string; onClose: () => void; onPosted: (r: Review, bulk?: BulkResult) => void }> = ({ review, lines, company, onClose, onPosted }) => {
  const bulk = lines.length > 1;
  const line = lines[0];
  const out = lines.every((l) => l.out > 0);
  const amt = lines.reduce((s, l) => s + (l.out || l.in), 0);
  const first: PostKind = !bulk && line.reverses
    ? 'other'
    : lines.every((l) => l.kind === 'charges') && out
      ? 'charges'
      : lines.every((l) => l.kind === 'interest') && !out
        ? 'interest'
        : !bulk && line.kind === 'receipt' && !out
          ? 'customer'
          : 'other';
  const defaultGroup = (k: PostKind) => (k === 'charges' ? 'Indirect Expenses' : k === 'interest' ? 'Indirect Incomes' : '');
  const [kind, setKind] = useState<PostKind>(first);
  const [ledger, setLedger] = useState(!bulk ? (line.reverses?.party || '') : '');
  const [group, setGroup] = useState(() => defaultGroup(first));
  const [groupDirty, setGroupDirty] = useState(false);
  const [newParent, setNewParent] = useState('');
  const [rate, setRate] = useState(first === 'charges' ? 18 : 0);
  const [gstKind, setGstKind] = useState<'intra' | 'inter'>('intra');
  const [date, setDate] = useState(line.date);
  const [narration, setNarration] = useState(!bulk && line.reverses ? `Cheque / transfer returned by the bank: ${line.narration}`.slice(0, 200) : line.narration.slice(0, 200));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const qc = useQueryClient();
  const [pick, setPick] = useState<OpenInv | null>(null);          // customer kind: the invoice this money is for
  const [findInv, setFindInv] = useState('');
  const [writeOff, setWriteOff] = useState(true);
  const open = useQuery<{ items: OpenInv[] }>({ queryKey: ['unpaid-invoices', company, 'all'], enabled: !bulk && !out,
    queryFn: async () => (await api.get('/customers/unpaid', { params: { company } })).data, staleTime: 30000, retry: false });
  const left = pick ? Math.round((pick.amount - amt) * 100) / 100 : 0;      // still due after this money (negative: more than due)
  const small = pick != null && left > 0 && left <= 5;                      // GST rounding: Rs 0.01 to 5.00 still due
  const extra = pick != null && left < -0.004 && left >= -5;                // or Rs 0.01 to 5.00 MORE than the invoice
  const [roundOff, setRoundOff] = useState(true);
  const invoices = useMemo(() => {
    const q = findInv.trim().toLowerCase();
    const words = line.narration.toLowerCase().split(/[^a-z]+/).filter((w) => w.length >= 4);
    const score = (i: OpenInv) => (Math.abs(i.amount - amt) <= 5 ? 0 : 10) + (words.some((w) => i.customer.toLowerCase().includes(w)) ? 0 : 5) + Math.min(Math.abs(i.amount - amt) / 1000, 4);
    return (open.data?.items || []).filter((i) => !q || `${i.customer} ${i.ref}`.toLowerCase().includes(q)).sort((a, b) => score(a) - score(b)).slice(0, 12);
  }, [open.data, findInv, amt, line.narration]);
  const masters = useQuery<{ all_ledgers?: string[]; bank_ledgers?: string[]; cash?: string[]; entry_groups?: string[]; groups?: string[]; ledger_groups?: Record<string, string> }>({
    queryKey: ['bank-ledgers', company], queryFn: async () => (await api.get('/banking/ledgers', { params: { company } })).data, staleTime: 60000, retry: false,
  });
  const shownGroup = groupDirty ? group : (group || (!bulk && line.reverses?.party ? groupFor(masters.data?.ledger_groups, line.reverses.party) : ''));
  const allOwn = [...(masters.data?.bank_ledgers || []), ...(masters.data?.cash || [])];
  const own = allOwn.filter((n) => n !== review.bank_ledger);
  const fallbackLedger = kind === 'charges' ? 'Bank Charges' : kind === 'interest' ? 'Bank Interest' : '';
  const {
    name: effectiveLedger, typedName, isNew, inTally, groups, blockedGroup, finalGroup, effectiveGroup, making, offered,
  } = resolveEntryGroupState({
    ledger, group: shownGroup, allLedgers: masters.data?.all_ledgers, ledgerGroups: masters.data?.ledger_groups,
    entryGroups: masters.data?.entry_groups, allGroups: masters.data?.groups,
    excludedLedgers: new Set(allOwn.map((n) => n.toLowerCase())), fallbackLedger,
  });
  const parent = newParent || (out ? 'Indirect Expenses' : 'Indirect Incomes');
  const chooseGroup = (g: string) => {
    setGroupDirty(true);
    setGroup(g);
    const picked = groups.find((x) => sameMasterName(x, g));
    if (picked && inTally && !sameMasterName(inTally, picked)) setLedger('');
  };
  const chooseLedger = (v: string) => {
    setLedger(v);
    const trimmed = v.trim();
    if (!trimmed) return;
    const tallyG = groupFor(masters.data?.ledger_groups, trimmed);
    if (tallyG) { setGroupDirty(true); setGroup(tallyG); return; }
    const usualG = masterGroupOf(trimmed);
    if (usualG) { setGroupDirty(true); setGroup(usualG); }
  };
  const gst = kind === 'charges' && rate ? Math.round((amt - Math.round((amt * 100 / (100 + rate)) * 100) / 100) * 100) / 100 : 0;
  const kinds: [PostKind, string, boolean][] = [['customer', 'Customer paid an invoice', !bulk && !out], ['charges', 'Bank charges', out], ['interest', 'Interest received', !out], ['contra', out ? 'Moved to my other bank / cash' : 'Came from my other bank / cash', true], ['other', 'Another ledger', true]];
  const pickKind = (k: PostKind) => {
    const revParty = !bulk && k === 'other' && line.reverses ? line.reverses.party : '';
    setKind(k); setProblem(''); setNewParent(''); setLedger(revParty);
    setGroupDirty(false);
    setGroup(revParty ? (groupFor(masters.data?.ledger_groups, revParty) || masterGroupOf(revParty)) : defaultGroup(k));
    setRate(k === 'charges' ? 18 : 0);
  };
  const usesGroupAndLedger = kind === 'charges' || kind === 'interest' || kind === 'other';
  const sendNewGroup = usesGroupAndLedger && isNew && (
    kind === 'other' || !!typedName || !sameMasterName(finalGroup, defaultGroup(kind))
  );
  const post = async () => {
    setProblem('');
    if (usesGroupAndLedger) {
      if (kind === 'other' && !typedName) { setProblem('Choose the ledger.'); return; }
      if (blockedGroup) { setProblem(`'${finalGroup}' cannot be used for a new ledger in Tally. Pick a ledger group such as Indirect Expenses or Loans (Liability).`); return; }
      if (isNew && !finalGroup) { setProblem(`'${effectiveLedger}' is a new ledger: choose the Tally group it goes under.`); return; }
    }
    setBusy(true);
    try {
      const targetPayload = {
        kind, ledger: kind === 'charges' || kind === 'interest' ? ledger || '' : ledger,
        gst_rate: kind === 'charges' ? rate : 0, gst_kind: gstKind,
        ...(sendNewGroup ? { new_group: finalGroup, ...(making ? { new_group_parent: parent } : {}) } : {}),
      };
      const r = bulk
        ? await api.post<Review & { bulk?: BulkResult }>(`/banking/reconciliations/${review.id}/post-bulk`, { line_ids: lines.map((l) => l.id), ...targetPayload })
        : kind === 'customer'
          ? await api.post<Review>(`/banking/reconciliations/${review.id}/lines/${line.id}/receive`, { customer: pick!.customer, invoice_ref: pick!.ref, date, writeoff: small && writeOff ? left : 0, roundoff: extra && roundOff ? Math.round(-left * 100) / 100 : 0 })
          : await api.post<Review & { posted?: { new_ledger?: boolean } }>(`/banking/reconciliations/${review.id}/lines/${line.id}/post`, { ...targetPayload, date, narration });
      if (kind === 'customer') qc.invalidateQueries({ queryKey: ['unpaid-invoices'] });
      else {
        qc.invalidateQueries({ queryKey: ['bank-ledgers', company] });
        qc.invalidateQueries({ queryKey: ['masters', company] });
      }
      onPosted(r.data, bulk ? (r.data as Review & { bulk?: BulkResult }).bulk : undefined);
    } catch (e) { setProblem(apiError(e, 'Tally did not accept the entry.')); } finally { setBusy(false); }
  };
  const submitWord = kind === 'contra' ? (bulk ? 'contras' : 'contra') : out ? (bulk ? 'payments' : 'payment') : (bulk ? 'receipts' : 'receipt');
  return (
    <Modal label="Post in Tally" title={bulk ? `Post ${lines.length} lines in Tally · ${out ? 'Out' : 'In'} ${formatINR(amt)}` : `Post in Tally · ${dmy(line.date)} · ${out ? 'Out' : 'In'} ${formatINR(amt)}`} onClose={onClose}
      footer={<><button type="button" onClick={onClose} className="px-4 py-2 text-sm font-semibold border border-border rounded-lg">Cancel</button>
        <button type="button" onClick={post} disabled={busy || ((kind === 'contra' || kind === 'other') && !typedName) || (!bulk && kind === 'customer' && (!pick || left < -5 || (extra && !roundOff)))} className="px-4 py-2 text-sm font-bold rounded-lg bg-primary text-white disabled:opacity-50">{busy ? 'Posting...' : `Post ${bulk ? `${lines.length} ` : ''}${submitWord}`}</button></>}>
      {bulk
        ? <div className="text-xs text-text-muted space-y-0.5">
            <div>{lines.slice(0, 3).map((l) => `${dmy(l.date)} ${l.narration}`).join(' · ')}{lines.length > 3 ? ` (+${lines.length - 3} more)` : ''}</div>
            <div>Each voucher keeps its own bank date, UTR reference and narration.</div>
          </div>
        : <div className="text-xs text-text-muted">{line.narration}{line.ref ? ` · ${line.ref}` : ''}</div>}
      {!bulk && line.reverses && <div className="rounded-lg border border-warn/40 bg-warn/10 p-2 text-xs">The bank took back {line.reverses.type} {line.reverses.number}{line.reverses.party ? ` of ${line.reverses.party}` : ''}. Posting it to {line.reverses.party || 'the party'} puts the amount back on their account.</div>}
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="What is it">
        {kinds.filter(([, , ok]) => ok).map(([k, t]) => <button key={k} type="button" aria-pressed={kind === k} onClick={() => pickKind(k)}
          className={`px-3 py-1.5 rounded-lg text-xs font-bold border ${kind === k ? 'bg-primary text-white border-primary' : 'border-border text-text-muted'}`}>{t}</button>)}
      </div>
      {kind === 'customer' && (
        <div className="space-y-2" data-testid="customer-pick">
          <input aria-label="Find customer or invoice" value={findInv} onChange={(e) => setFindInv(e.target.value)} placeholder="Find the customer or invoice" className={input} />
          {open.isLoading && <div className="text-xs text-text-muted">Reading the open invoices from Tally...</div>}
          {!open.isLoading && invoices.length === 0 && <div className="text-xs text-text-muted">No open invoice found. Use "Another ledger" to post it to the customer's ledger without an invoice.</div>}
          <div className="max-h-52 overflow-auto rounded-lg border border-border divide-y divide-border" role="radiogroup" aria-label="Open invoices">
            {invoices.map((i) => {
              const exact = Math.abs(i.amount - amt) < 0.005, near = !exact && Math.abs(i.amount - amt) <= 5, on = pick?.customer === i.customer && pick?.ref === i.ref;
              return (
                <label key={`${i.customer}|${i.ref}`} className={`flex items-center gap-2 px-2 py-1.5 text-xs cursor-pointer ${on ? 'bg-primary/10' : ''}`}>
                  <input type="radio" name="open-invoice" checked={on} onChange={() => setPick(i)} />
                  <span className="flex-1"><b>{i.customer}</b> · {i.ref} · {dmy(i.date)}</span>
                  <span className="font-mono">{formatINR(i.amount)}</span>
                  {exact && <span className="text-success font-bold">same amount</span>}{near && <span className="text-warn font-bold">almost</span>}
                </label>);
            })}
          </div>
          {pick && left > 0 && !small && <div className="text-xs text-text-muted">Part payment: {formatINR(left)} stays due on {pick.ref}.</div>}
          {pick && small && <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={writeOff} onChange={(e) => setWriteOff(e.target.checked)} />
            Write off the {formatINR(left)} left on {pick.ref} (GST rounding), so the invoice is closed</label>}
          {pick && extra && <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={roundOff} onChange={(e) => setRoundOff(e.target.checked)} />
            The bank received {formatINR(-left)} more than {pick.ref} needs (GST rounding): take it to Round Off, so the invoice is closed</label>}
          {pick && left < -5 && <div className="text-xs text-warn">The bank received {formatINR(-left)} more than {pick.ref} needs. Tally will not take more than the invoice: choose another invoice, or "Another ledger".</div>}
        </div>)}
      {usesGroupAndLedger && (
        <div className="space-y-2.5">
          <div>
            <label htmlFor="bp-group" className="block text-xs font-semibold text-text-muted mb-1">Tally Group{isNew ? ' *' : ''}</label>
            <TypeOrPick id="bp-group" aria-label="Tally Group" value={shownGroup} onChange={chooseGroup} options={groups} className={`${input} w-full`} placeholder="Pick from the list, or type a new group" />
            {blockedGroup && (
              <p className="text-xs text-error mt-1">'{finalGroup}' cannot be used here in Tally. Pick a ledger group such as Indirect Expenses or Loans (Liability).</p>
            )}
            {making && (
              <div className="flex flex-wrap items-center gap-2 mt-1.5 text-xs text-primary">
                <span>New group. It goes under</span>
                <select aria-label="New group goes under" value={parent} onChange={(e) => setNewParent(e.target.value)}
                  className="bg-background border border-border text-text rounded-lg px-2 py-1 focus:outline-none focus:border-primary">
                  {MASTER_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
                </select>
              </div>)}
          </div>
          <div>
            <label htmlFor="bp-ledger" className="block text-xs font-semibold text-text-muted mb-1">Ledger (made in Tally if it is not there)</label>
            <TypeOrPick id="bp-ledger" aria-label="Ledger" value={ledger} onChange={chooseLedger} options={offered} className={`${input} w-full`}
              placeholder={kind === 'charges' ? 'Bank Charges' : kind === 'interest' ? 'Bank Interest' : 'Pick from the list, or type a new name'} />
            {isNew && !blockedGroup && (typedName || !sameMasterName(finalGroup, defaultGroup(kind))) && (
              <p className="text-xs text-primary mt-1">New ledger: '{effectiveLedger}' will be created in Tally{finalGroup ? ` under ${finalGroup}` : ''}.</p>
            )}
          </div>
        </div>)}
      {kind === 'contra' && (
        <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">{out ? 'Moved to' : 'Came from'}
          <select aria-label="Other account" value={ledger} onChange={(e) => setLedger(e.target.value)} className={input}>
            <option value="">Choose the bank or cash account</option>{own.map((n) => <option key={n} value={n}>{n}</option>)}</select></label>)}
      {kind === 'charges' && (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-1.5 text-xs" role="group" aria-label="GST on the charges"><span className="text-text-muted font-semibold">GST included:</span>
            {[0, 18].map((r) => <button key={r} type="button" aria-pressed={rate === r} onClick={() => setRate(r)} className={`px-2.5 py-1 rounded border font-bold ${rate === r ? 'bg-primary text-white border-primary' : 'border-border'}`}>{r ? `${r}%` : 'No GST'}</button>)}
            {rate > 0 && <select aria-label="GST type" value={gstKind} onChange={(e) => setGstKind(e.target.value as 'intra' | 'inter')} className="bg-background border border-border rounded px-2 py-1 text-xs">
              <option value="intra">CGST + SGST</option><option value="inter">IGST</option></select>}
          </div>
          {rate > 0 && <div className="text-xs text-text-muted" data-testid="gst-split">Charges {formatINR(Math.round((amt - gst) * 100) / 100)} + GST {formatINR(gst)} (input credit) = {formatINR(amt)}</div>}
        </div>)}
      {!bulk && (
        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Date<input aria-label="Date" type="date" value={date} min={review.period_from} max={review.period_to} onChange={(e) => setDate(e.target.value)} className={input} /></label>
          <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Narration<input aria-label="Narration" value={narration} maxLength={200} onChange={(e) => setNarration(e.target.value)} className={input} /></label>
        </div>
      )}
      {kind === 'customer' ? <div className="text-xs text-text-muted">Tally gets a Receipt: Dr {review.bank_ledger}, Cr {pick ? `${pick.customer} against ${pick.ref}` : 'the customer'}, dated {dmy(date)}, with the bank reference {line.pay_ref || line.ref || '(none)'} as {line.pay_mode === 'UPI' ? 'UPI' : line.pay_mode === 'Bank Cheque' ? 'cheque' : 'NEFT / RTGS'}.</div>
      : <div className="text-xs text-text-muted">Tally gets {bulk ? `${lines.length} ${submitWord}` : `a ${kind === 'contra' ? 'Contra' : out ? 'Payment' : 'Receipt'}`}: {out ? `Dr ${effectiveLedger || '...'}${effectiveGroup ? ` (${effectiveGroup})` : ''}${gst ? ' + Input GST' : ''}, Cr ${review.bank_ledger}` : `Dr ${review.bank_ledger}, Cr ${effectiveLedger || '...'}${effectiveGroup ? ` (${effectiveGroup})` : ''}`}{!bulk && line.ref ? `, with the bank reference ${line.ref}` : ''}{bulk ? ` (total ${formatINR(amt)}, each dated its bank date)` : ''}.</div>}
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
