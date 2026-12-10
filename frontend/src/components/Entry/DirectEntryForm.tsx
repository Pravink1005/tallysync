import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, CloudOff } from 'lucide-react';
import { api } from '../../services/api';
import { useToast } from '../../context/ToastContext';
import { useAuth } from '../../context/AuthContext';
import { AddBankModal } from '../Banking/AddBankModal';
import { apiError } from '../../utils/customerChanges';
import { canAddBank } from '../../utils/canAddBank';
import { formatINR } from '../../utils/formatters';
import type { HealthStatus, MastersData } from '../../types';

const NEW_GROUPS = ['Loans (Liability)', 'Capital Account', 'Current Liabilities', 'Duties & Taxes', 'Provisions', 'Loans & Advances (Asset)', 'Fixed Assets', 'Indirect Expenses', 'Direct Expenses', 'Indirect Incomes', 'Direct Incomes'];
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

/** Money received or paid with no invoice / bill: pick the ledger, the bank and the amount. A warning says there is no invoice, and
 *  it asks once more before anything goes to Tally. */
export const DirectEntryForm: React.FC<{ company: string; direction: 'in' | 'out' }> = ({ company, direction }) => {
  const inn = direction === 'in';
  const doc = inn ? 'invoice' : 'bill';
  const { error, success } = useToast();
  const { user } = useAuth();
  const qc = useQueryClient();
  const [ledger, setLedger] = useState('');
  const [group, setGroup] = useState('');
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

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setProblem(''); setDone('');
    const wrong = !name ? 'Choose the ledger: what is this money for?'
      : isParty ? `'${name}' is a ${inn ? 'customer or supplier' : 'supplier or customer'}. Use "Against ${inn ? 'an invoice' : 'a bill'}" for them.`
        : isNew && !group ? `'${name}' is a new ledger: choose the group it goes under.`
          : value <= 0 ? 'Enter the amount.'
            : mode !== 'Cash' && !chosenBank ? 'Choose the bank account.'
              : mode !== 'Cash' && !reference.trim() ? 'Type the UTR or cheque number.' : '';
    if (wrong) { setProblem(wrong); return; }
    if (!window.confirm(`There is NO ${doc.toUpperCase()} for this entry.\n\n${formatINR(value)} ${inn ? 'received into' : 'paid to'} "${name}"${isNew ? ' (new ledger)' : ''}.\n\nSave it in Tally?`)) return;
    setBusy(true);
    try {
      const r = (await api.post('/banking/direct-entry', {
        company, direction, ledger: name, amount: value, entry_date: date, mode, bank_account: mode === 'Cash' ? '' : chosenBank,
        reference: mode === 'Cash' ? '' : reference.trim(), note: note.trim(), new_group: isNew ? group : '',
        instrument_date: mode === 'Bank Cheque' ? chequeDate : '',
      })).data;
      setDone(r.message); success('Saved in Tally', r.message);
      setLedger(''); setGroup(''); setAmount(''); setReference(''); setNote('');
      qc.invalidateQueries({ queryKey: ['masters'] }); qc.invalidateQueries({ queryKey: ['bank-accounts'] });
    } catch (err) {
      const msg = apiError(err, 'Tally did not accept the entry.');
      setProblem(msg); error('Not saved', msg);
    } finally { setBusy(false); }
  };

  return (
    <form onSubmit={save} noValidate className="max-w-2xl space-y-4 rounded-xl border border-border bg-surface p-5" aria-label={`Entry with no ${doc}`}>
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
        <label className={lbl} htmlFor="de-ledger">{inn ? 'Received from (ledger)' : 'Paid for (ledger)'}</label>
        <input id="de-ledger" list="de-ledgers" value={ledger} onChange={(e) => setLedger(e.target.value)} className={input}
          placeholder={inn ? 'e.g. Loan from HDFC, Capital, Interest Received' : 'e.g. Rent, Salary, Loan from HDFC'} />
        <datalist id="de-ledgers">{ledgers.map((n) => <option key={n} value={n} />)}</datalist>
      </div>
      {isNew && !isParty && (
        <div>
          <label className={lbl} htmlFor="de-group">New ledger: put it under</label>
          <select id="de-group" value={group} onChange={(e) => setGroup(e.target.value)} className={input}>
            <option value="">Choose the group</option>{NEW_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}</select>
        </div>)}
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
        <input id="de-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} className={input} placeholder="What is it for?" /></div>
      {problem && <div className="rounded-lg border border-error/40 bg-error/5 p-3 text-sm text-error" role="alert">{problem}</div>}
      {done && <div className="flex items-center gap-2 rounded-lg border border-success/40 bg-success/10 p-3 text-sm" role="status"><CheckCircle2 className="w-4 h-4 text-success" /> {done}</div>}
      <button type="submit" disabled={busy || !company || offline} className="px-5 py-2.5 rounded-lg bg-primary text-white text-sm font-bold disabled:opacity-50">
        {busy ? 'Saving in Tally...' : `Save ${inn ? 'receipt' : 'payment'} without ${doc}`}</button>
    </form>
  );
};
