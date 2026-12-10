import React, { useState } from 'react';
import { X } from 'lucide-react';
import { api } from '../../services/api';
import { apiError } from '../../utils/customerChanges';
import { formatINR } from '../../utils/formatters';

const dmy = (s?: string | null) => (s && s.length >= 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s || '');
const input = 'bg-background border border-border text-text text-sm rounded-lg px-3 py-2 focus:outline-none focus:border-primary';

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

/** A company with no bank ledger yet: create it in Tally (Bank Accounts) with its opening balance. */
export const AddBankModal: React.FC<{ company: string; onClose: () => void; onAdded: (name: string) => void }> = ({ company, onClose, onAdded }) => {
  const [name, setName] = useState('');
  const [opening, setOpening] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [found, setFound] = useState<{ opening: number | null; first_date: string | null } | null>(null);   // what the chosen statement starts from
  const readFile = async (f: File | undefined) => {
    setFound(null); if (!f) return;
    const form = new FormData(); form.append('company', company); form.append('file', f);
    try { setFound((await api.post('/banking/statement-opening', form, { headers: { 'Content-Type': 'multipart/form-data' } })).data); }
    catch (e) { setProblem(apiError(e, 'Could not read that file.')); }
  };
  const save = async () => {
    setBusy(true); setProblem('');
    try {
      const r = await api.post<{ bank_ledger: string }>('/banking/accounts', { company, name, opening: Number(opening || 0) });
      onAdded(r.data.bank_ledger);
    } catch (e) { setProblem(apiError(e, 'Tally did not create the bank ledger.')); } finally { setBusy(false); }
  };
  return (
    <Modal label="Add a bank account" title={`Add a bank account to ${company}`} onClose={onClose}
      footer={<><button type="button" onClick={onClose} className="px-3 py-1.5 rounded-lg border border-border text-xs font-bold">Cancel</button>
        <button type="button" onClick={save} disabled={busy || !name.trim()} className="px-3 py-1.5 rounded-lg bg-primary text-white text-xs font-bold disabled:opacity-50">{busy ? 'Creating in Tally...' : 'Create in Tally'}</button></>}>
      <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Bank name, as you want it in Tally
        <input aria-label="Bank name" value={name} onChange={(e) => setName(e.target.value)} placeholder="TMB Bank" className={input} /></label>
      <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Opening balance on the day the books begin (money in the bank; minus for an overdraft)
        <input aria-label="Opening balance" type="number" step="0.01" value={opening} onChange={(e) => setOpening(e.target.value)} placeholder="0.00" className={input} /></label>
      <div className="rounded-lg border border-border p-3 space-y-1.5">
        <label className="flex flex-col gap-1 text-xs font-semibold text-text-muted">Not sure? Choose your bank statement and TallyFlow reads the balance it starts from (optional)
          <input aria-label="Statement for the opening balance" type="file" accept=".xlsx,.xls,.csv,.txt,.htm,.html" onChange={(e) => { setProblem(''); readFile(e.target.files?.[0]); }} className="text-sm" /></label>
        {found && found.opening != null && (
          <div className="text-xs" data-testid="opening-suggestion">The statement starts {found.first_date ? `on ${dmy(found.first_date)} ` : ''}from <b>{formatINR(found.opening)}</b>.{' '}
            <button type="button" onClick={() => setOpening(String(found.opening))} className="font-bold text-primary underline">Use {formatINR(found.opening)}</button>
            <div className="text-text-muted mt-0.5">Right only if your books begin with this statement. If the books began earlier, use the balance on the day before your first entry.</div></div>)}
        {found && found.opening == null && <div className="text-xs text-warn" data-testid="opening-missing">This file has no balance column, so it cannot tell the opening balance. Type it from the statement.</div>}
      </div>
      <p className="text-xs text-text-muted">The ledger goes under Bank Accounts. You can leave the balance empty (0) if the account held no money when your books began.</p>
      {problem && <div className="rounded-lg border border-error/40 bg-error/5 p-3 text-error" role="alert">{problem}</div>}
    </Modal>
  );
};
