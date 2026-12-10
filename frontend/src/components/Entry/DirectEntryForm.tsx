import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Check, CheckCircle2, CloudOff, FileText } from 'lucide-react';
import { api } from '../../services/api';
import { useToast } from '../../context/ToastContext';
import { useAuth } from '../../context/AuthContext';
import { AddBankModal } from '../Banking/AddBankModal';
import { apiError } from '../../utils/customerChanges';
import { canAddBank } from '../../utils/canAddBank';
import { MASTER_GROUPS, MASTER_LEDGERS, masterGroupOf } from '../../utils/masterLedgers';
import { TypeOrPick } from '../Common/TypeOrPick';
import { formatINR } from '../../utils/formatters';
import type { HealthStatus, MastersData } from '../../types';

const MODES: [string, string][] = [['Cash', 'Cash'], ['UPI', 'UPI'], ['Bank Cheque', 'Cheque'], ['Net Banking (NEFT)', 'NEFT / RTGS']];
const input = 'w-full bg-background border border-border text-text text-sm rounded-lg px-3 py-2.5 focus:outline-none focus:border-primary';
const lbl = 'block text-xs font-bold text-text-muted mb-1';
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

/** The switch at the top of Receipt / Payment: against an invoice (bill), or money with no invoice (bill) at all. */
export const EntryKindSwitch: React.FC<{ direct: boolean; onChange: (direct: boolean) => void; doc: 'invoice' | 'bill' }> = ({ direct, onChange, doc }) => (
  <div className="flex flex-wrap gap-2" role="group" aria-label="What is this for">
    {([[false, doc === 'invoice' ? 'Against an invoice' : 'Against a bill'], [true, `No ${doc} (loan, capital, expense...)`]] as [boolean, string][]).map(([v, t]) => (
      <button key={t} type="button" aria-pressed={direct === v} onClick={() => onChange(v)}
        className={`px-4 py-2 rounded-lg border text-sm font-bold ${direct === v ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:text-text'}`}>{t}</button>))}
  </div>
);

/** Pay a Bill keeps one form: this tick swaps the bill number for "what is it for". A button, so Enter in the form skips over it. */
export const NoBillTick: React.FC<{ checked: boolean; onChange: (v: boolean) => void }> = ({ checked, onChange }) => (
  <button type="button" role="checkbox" aria-checked={checked} onClick={() => onChange(!checked)}
    className="inline-flex items-center gap-2 text-xs font-semibold text-text-muted hover:text-text cursor-pointer">
    <span className={`w-4 h-4 rounded border flex items-center justify-center ${checked ? 'bg-primary border-primary text-white' : 'border-border bg-background'}`}>
      {checked && <Check className="w-3 h-3" />}</span>
    I have no bill (loan, rent, salary...)
  </button>
);

/** Money received or paid with no invoice / bill: pick the ledger, the bank and the amount. A warning says there is no invoice, and
 *  it asks once more before anything goes to Tally. `tick`: shown under the first box, in one box with the voucher preview beside it. */
export const DirectEntryForm: React.FC<{ company: string; direction: 'in' | 'out'; tick?: React.ReactNode }> = ({ company, direction, tick }) => {
  const single = !!tick;
  const inn = direction === 'in';
  const doc = inn ? 'invoice' : 'bill';
  const { error, success } = useToast();
  const { user } = useAuth();
  const qc = useQueryClient();
  const [ledger, setLedger] = useState('');
  const [group, setGroup] = useState('');
  const [newParent, setNewParent] = useState('');    // for a new Tally group: the group it goes inside
  const [mode, setMode] = useState('UPI');
  const [bank, setBank] = useState('');
  const [reference, setReference] = useState('');
  const [chequeDate, setChequeDate] = useState(today);
  const [amount, setAmount] = useState('');
  const [date, setDate] = useState(today);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [done, setDone] = useState('');
  const [addingBank, setAddingBank] = useState(false);
  const { data: masters } = useQuery<MastersData>({
    queryKey: ['masters', company], queryFn: async () => (await api.get('/masters', { params: { company } })).data, enabled: !!company, retry: false });
  // This entry cannot wait in Pending like a bill can: say so before the form is filled in.
  const { data: health } = useQuery<HealthStatus>({
    queryKey: ['health'], queryFn: async () => (await api.get<HealthStatus>('/health')).data, refetchInterval: 10000 });
  const offline = health?.tally_online === false;
  const banks = masters?.bank_ledgers || [];
  const chosenBank = bank || banks[0] || '';
  const skip = new Set([...(masters?.customers || []), ...(masters?.vendors || [])].map((n) => n.toLowerCase()));
  const ledgers = (masters?.all_ledgers || []).filter((n) => !skip.has(n.toLowerCase()));
  const name = ledger.trim();
  const isParty = !!name && skip.has(name.toLowerCase());
  const isNew = !!name && !!masters && !(masters.all_ledgers || []).some((n) => n.toLowerCase() === name.toLowerCase());
  const value = parseFloat(amount) || 0;
  // The Tally group of the chosen ledger: read from Tally when it exists, chosen here when it is new.
  const groupInTally = (n: string) => Object.entries(masters?.ledger_groups || {}).find(([k]) => k.toLowerCase() === n.toLowerCase())?.[1] || '';
  const inTally = name && !isNew ? groupInTally(name) : '';
  // Shown in the group box: the ledger's own group; for a new ledger the chosen one, or the one the usual list has it under.
  const shownGroup = inTally || group || (isNew ? masterGroupOf(name) : '');
  const sameGroup = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
  const groups = [...MASTER_GROUPS, ...(masters?.entry_groups || []).filter((g) => !MASTER_GROUPS.some((x) => sameGroup(x, g)))];
  const knownGroup = groups.find((g) => sameGroup(g, shownGroup.trim()));
  const finalGroup = knownGroup || shownGroup.trim();
  const making = !!finalGroup && !knownGroup && !inTally;              // a typed name that is not a group yet
  const parent = newParent || (inn ? 'Indirect Incomes' : 'Indirect Expenses');
  // Names offered for "what is it for": those of the chosen group, from Tally and from the usual list.
  const filterBy = groups.find((g) => sameGroup(g, group.trim())) || '';
  const have = new Set((masters?.all_ledgers || []).map((n) => n.toLowerCase()));
  const usual = (filterBy ? MASTER_LEDGERS[filterBy] || [] : MASTER_GROUPS.flatMap((g) => MASTER_LEDGERS[g])).filter((n) => !have.has(n.toLowerCase()) && !skip.has(n.toLowerCase()));
  const offered = [...new Set([...(filterBy ? ledgers.filter((n) => sameGroup(groupInTally(n), filterBy)) : ledgers), ...usual])];
  const chooseGroup = (g: string) => {
    setGroup(g);
    if (inTally && !sameGroup(inTally, g)) setLedger('');              // that ledger belongs to another group
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setProblem(''); setDone('');
    const wrong = !name ? 'Choose the ledger: what is this money for?'
      : isParty ? `'${name}' is a ${inn ? 'customer or supplier' : 'supplier or customer'}. ${single ? 'Untick "I have no bill" to pay their bill.' : `Use "Against ${inn ? 'an invoice' : 'a bill'}" for them.`}`
        : isNew && !finalGroup ? `'${name}' is a new ledger: choose the Tally group it goes under.`
          : value <= 0 ? 'Enter the amount.'
            : mode !== 'Cash' && !chosenBank ? 'Choose the bank account.'
              : mode !== 'Cash' && !reference.trim() ? 'Type the UTR or cheque number.' : '';
    if (wrong) { setProblem(wrong); return; }
    if (!window.confirm(`There is NO ${doc.toUpperCase()} for this entry.\n\n${formatINR(value)} ${inn ? 'received into' : 'paid to'} "${name}"${isNew ? ' (new ledger)' : ''}.\n\nSave it in Tally?`)) return;
    setBusy(true);
    try {
      const r = (await api.post('/banking/direct-entry', {
        company, direction, ledger: name, amount: value, entry_date: date, mode, bank_account: mode === 'Cash' ? '' : chosenBank,
        reference: mode === 'Cash' ? '' : reference.trim(), note: note.trim(), new_group: isNew ? finalGroup : '', new_group_parent: isNew && making ? parent : '',
        instrument_date: mode === 'Bank Cheque' ? chequeDate : '',
      })).data;
      setDone(r.message); success('Saved in Tally', r.message);
      setLedger(''); setGroup(''); setNewParent(''); setAmount(''); setReference(''); setNote('');
      qc.invalidateQueries({ queryKey: ['masters'] }); qc.invalidateQueries({ queryKey: ['bank-accounts'] });
    } catch (err) {
      const msg = apiError(err, 'Tally did not accept the entry.');
      setProblem(msg); error('Not saved', msg);
    } finally { setBusy(false); }
  };

  const form = (
    <form onSubmit={save} noValidate className={`${single ? 'space-y-3 p-4 min-w-0' : 'max-w-2xl space-y-4 p-5'} rounded-xl border border-border bg-surface`} aria-label={`Entry with no ${doc}`}>
      {addingBank && <AddBankModal company={company} onClose={() => setAddingBank(false)}
        onAdded={(n) => { setAddingBank(false); setBank(n); qc.invalidateQueries({ queryKey: ['masters', company] }); }} />}
      {offline && (
        <div className="flex items-start gap-3 rounded-lg border border-error/40 bg-error/5 p-3 text-sm" role="status" data-testid="direct-offline">
          <CloudOff className="w-5 h-5 text-error shrink-0" />
          <div><b className="text-text">Tally Prime is offline.</b>{' '}
            <span className="text-text-muted">An entry with no {doc} cannot be saved for later. Open Tally, then save it.</span></div>
        </div>)}
      <div className="flex items-start gap-3 rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm" role="alert" data-testid="no-doc-alert">
        <AlertTriangle className="w-5 h-5 text-warn shrink-0" />
        <div><b className="text-text">There is no {doc} for this entry.</b>{' '}
          <span className="text-text-muted">It goes straight to the ledger you choose, with no {doc} number and no GST. {inn
            ? 'For a sale, make an invoice instead.' : 'If the supplier gave a bill, use Add Bill instead.'}</span></div>
      </div>
      <div>
        <label className={lbl} htmlFor="de-group">Tally group <span className="text-error">*</span></label>
        <TypeOrPick id="de-group" value={shownGroup} onChange={chooseGroup} options={groups} className={input} placeholder="Pick from the list, or type a new group" />
        {making && (
          <div className="flex flex-wrap items-center gap-2 mt-2 text-xs text-primary">
            <span>New group. It goes under</span>
            <select aria-label="New group goes under" value={parent} onChange={(e) => setNewParent(e.target.value)}
              className="bg-background border border-border text-text rounded-lg px-2 py-1.5 focus:outline-none focus:border-primary">
              {MASTER_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
          </div>)}
      </div>
      <div>
        <label className={lbl} htmlFor="de-ledger">{single ? 'What is it for? (ledger)' : inn ? 'Received from (ledger)' : 'Paid for (ledger)'}</label>
        <TypeOrPick id="de-ledger" value={ledger} onChange={setLedger} options={offered} className={input} placeholder="Pick from the list, or type a new name" />
        {isNew && !isParty && <p className="text-xs text-primary mt-1">New ledger: it will be created in Tally{finalGroup ? ` under ${finalGroup}` : ''}.</p>}
        {tick && <div className="mt-2">{tick}</div>}
      </div>
      <div>
        <span className={lbl}>{inn ? 'Received by' : 'Paid by'}</span>
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={inn ? 'Received by' : 'Paid by'}>
          {MODES.map(([m, t]) => (
            <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
              className={`px-4 py-2 rounded-lg border text-sm font-semibold ${mode === m ? 'bg-primary text-white border-primary' : 'border-border text-text-muted hover:text-text'}`}>{t}</button>))}
        </div>
      </div>
      {mode !== 'Cash' && (
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className={lbl} htmlFor="de-bank">{inn ? 'Into bank account' : 'From bank account'}</label>
            <select id="de-bank" value={chosenBank} onChange={(e) => setBank(e.target.value)} className={input}>
              {banks.length === 0 && <option value="">No bank ledger in Tally</option>}
              {banks.map((b) => <option key={b} value={b}>{b}</option>)}
              {bank && !banks.includes(bank) && <option value={bank}>{bank}</option>}
            </select>
            {canAddBank(user) && company && <button type="button" onClick={() => setAddingBank(true)} className="mt-1 text-xs font-bold text-primary hover:underline">+ Add a new bank</button>}
          </div>
          <div>
            <label className={lbl} htmlFor="de-ref">{mode === 'Bank Cheque' ? 'Cheque number' : 'UTR / reference number'}</label>
            <input id="de-ref" value={reference} onChange={(e) => setReference(e.target.value)} className={`${input} font-mono`} />
          </div>
        </div>)}
      {mode === 'Bank Cheque' && (
        <div className="sm:w-1/2"><label className={lbl} htmlFor="de-cheque-date">Cheque date</label>
          <input id="de-cheque-date" type="date" value={chequeDate} onChange={(e) => setChequeDate(e.target.value)} className={input} /></div>)}
      <div className="grid gap-4 sm:grid-cols-2">
        <div><label className={lbl} htmlFor="de-amount">Amount (₹)</label>
          <input id="de-amount" type="number" step="0.01" min="0" value={amount} onChange={(e) => setAmount(e.target.value)} className={`${input} font-mono`} placeholder="0.00" /></div>
        <div><label className={lbl} htmlFor="de-date">Date</label>
          <input id="de-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={input} /></div>
      </div>
      <div><label className={lbl} htmlFor="de-note">Note (optional)</label>
        <input id="de-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} className={input} placeholder={single ? 'Anything to remember' : 'What is it for?'} /></div>
      {problem && <div className="rounded-lg border border-error/40 bg-error/5 p-3 text-sm text-error" role="alert">{problem}</div>}
      {done && <div className="flex items-center gap-2 rounded-lg border border-success/40 bg-success/10 p-3 text-sm" role="status"><CheckCircle2 className="w-4 h-4 text-success" /> {done}</div>}
      <button type="submit" disabled={busy || !company || offline} className="px-5 py-2.5 rounded-lg bg-primary text-white text-sm font-bold disabled:opacity-50">
        {busy ? 'Saving in Tally...' : `Save ${inn ? 'receipt' : 'payment'} without ${doc}`}</button>
    </form>
  );
  if (!single) return form;

  const paidFrom = mode === 'Cash' ? 'Cash' : chosenBank || 'Bank';
  const forWhat = name || 'What it is for';
  return (
    <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-4 w-full items-start">
      {form}
      <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs space-y-2.5 text-xs min-w-0" data-testid="direct-preview">
        <div className="flex items-center gap-2 pb-2 border-b border-border">
          <FileText className="w-3.5 h-3.5 text-success" />
          <h3 className="font-bold text-2xs uppercase tracking-wider text-text">{inn ? 'Receipt' : 'Payment'} Voucher Preview</h3>
        </div>
        <div className="bg-surface-raised rounded-lg p-2.5 border border-border space-y-2">
          <div className="flex justify-between gap-2"><span className="text-text-muted">Company:</span><b className="text-text">{company}</b></div>
          <div className="flex justify-between gap-2"><span className="text-text-muted">Voucher Date:</span><span className="font-semibold text-text">{date || 'N/A'}</span></div>
          <div className="flex justify-between gap-2"><span className="text-text-muted">Against {doc}:</span><span className="font-semibold text-warn">No {doc}</span></div>
          <div className="border-t border-border pt-2 space-y-1.5">
            {([['Dr', inn ? paidFrom : forWhat], ['Cr', inn ? forWhat : paidFrom]] as [string, string][]).map(([side, who]) => (
              <div key={side} className="flex justify-between items-center gap-2">
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className={`text-3xs font-bold px-1 rounded ${side === 'Dr' ? 'text-primary bg-primary/10' : 'text-success bg-success/10'}`}>{side}</span>
                  <span className="text-text truncate">{who}</span>
                </div>
                <span className="font-mono font-bold text-text">{formatINR(value)}</span>
              </div>))}
          </div>
          <div className="border-t border-border pt-2 flex justify-between items-baseline">
            <span className="text-2xs uppercase font-bold text-text-muted">Total {inn ? 'received' : 'paid'}:</span>
            <span className="text-base font-mono font-bold text-success">{formatINR(value)}</span>
          </div>
        </div>
      </div>
    </div>
  );
};
