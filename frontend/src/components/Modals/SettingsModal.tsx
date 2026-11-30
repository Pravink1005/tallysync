import React, { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { X, KeyRound, Server, ShieldAlert, Scale, HardDrive, Settings as SettingsIcon, CheckCircle2, AlertCircle, RefreshCw } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import api from '../../services/api';
import { TallyConnectionStatus } from '../../types';
import { formatINR } from '../../utils/formatters';
import { TallyPicker } from '../Tally/TallyPicker';
import { CashLimitModal } from './CashLimitModal';
import { StorageLocations } from './StorageLocations';
import { CreditDaysModal } from './CreditDaysModal';
import { TdsMasterModal } from '../Tds/TdsMasterModal';
import { useTdsSettings } from '../Tds/useTds';

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

type Section = 'tally' | 'rules' | 'data' | 'password';

const Card: React.FC<{ title: string; icon?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode }> = ({ title, icon, action, children }) => (
  <section className="rounded-lg border border-border bg-surface-raised p-4">
    <div className="flex items-start justify-between gap-3">
      <h4 className="text-sm font-bold text-text flex items-center gap-2">{icon}{title}</h4>
      {action}
    </div>
    <div className="mt-2 text-xs text-text-muted space-y-2">{children}</div>
  </section>
);

const ActionButton: React.FC<React.ButtonHTMLAttributes<HTMLButtonElement>> = ({ className = '', ...props }) => (
  <button
    type="button"
    {...props}
    className={`shrink-0 px-3 py-1.5 text-xs font-bold rounded-md border border-border text-text hover:bg-surface hover:border-primary/50 disabled:opacity-50 transition-colors ${className}`}
  />
);

export const SettingsModal: React.FC<SettingsModalProps> = ({ isOpen, onClose }) => {
  const { user, updateUserPassword, isAdmin, selectedCompany } = useAuth();
  const { success, error } = useToast();
  const mustChange = !!user?.must_change_password;
  const admin = !!user && !mustChange && isAdmin();
  const [section, setSection] = useState<Section>(mustChange ? 'password' : 'tally');
  const [cashOpen, setCashOpen] = useState(false);
  const [creditOpen, setCreditOpen] = useState(false);
  const [tdsMasterOpen, setTdsMasterOpen] = useState(false);
  const [tdsSaving, setTdsSaving] = useState(false);
  const [custCreditOpen, setCustCreditOpen] = useState(false);
  const [woDraft, setWoDraft] = useState<string | null>(null);
  const [woSaving, setWoSaving] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (isOpen) setSection(mustChange ? 'password' : 'tally');
  }, [isOpen, mustChange]);

  const tallyQuery = useQuery<TallyConnectionStatus>({
    queryKey: ['tally-connection'],
    queryFn: async () => (await api.get<TallyConnectionStatus>('/tally/connection')).data,
    enabled: isOpen && !!user && !mustChange,
    staleTime: 0,
    retry: false,
  });
  const { data: health } = useQuery<{ version?: string }>({
    queryKey: ['health-version'],
    queryFn: async () => (await api.get('/health')).data,
    enabled: isOpen,
    staleTime: 300000,
  });
  const tdsSettings = useTdsSettings(isOpen && admin && section === 'rules' ? selectedCompany : undefined);
  const { data: cashRule } = useQuery<{ single_limit: number; day_notice: boolean; day_limit: number }>({
    queryKey: ['cash-limit-rule'],
    queryFn: async () => (await api.get('/settings/cash-limit')).data,
    enabled: isOpen && admin && section === 'rules',
    staleTime: 0,
  });
  const { data: credit } = useQuery<{ default: number; suppliers: Record<string, number> }>({
    queryKey: ['credit-days', selectedCompany],
    queryFn: async () => (await api.get('/settings/credit-days', { params: { company: selectedCompany } })).data,
    enabled: isOpen && admin && section === 'rules' && !!selectedCompany,
    staleTime: 0,
  });

  const { data: custCredit } = useQuery<{ default: number; suppliers: Record<string, number> }>({
    queryKey: ['credit-days', selectedCompany, 'customer'],
    queryFn: async () => (await api.get('/settings/credit-days', { params: { company: selectedCompany, side: 'customer' } })).data,
    enabled: isOpen && admin && section === 'rules' && !!selectedCompany,
    staleTime: 0,
  });
  const receiptRules = useQuery<{ writeoff_limit: number; cash_limit: number }>({
    queryKey: ['receipt-rules-settings'],
    queryFn: async () => (await api.get('/settings/receipt-rules')).data,
    enabled: isOpen && admin && section === 'rules',
    staleTime: 0,
  });

  const prefix = useQuery<{ prefix: string; example: string }>({
    queryKey: ['invoice-prefix', selectedCompany],
    queryFn: async () => (await api.get('/settings/invoice-prefix', { params: { company: selectedCompany } })).data,
    enabled: isOpen && admin && section === 'rules' && !!selectedCompany,
    staleTime: 0,
  });
  const [pfxDraft, setPfxDraft] = useState<string | null>(null);
  const [pfxSaving, setPfxSaving] = useState(false);
  useEffect(() => setPfxDraft(null), [selectedCompany]);

  if (!isOpen) return null;

  const savePrefix = async () => {
    setPfxSaving(true);
    try {
      const r = (await api.put('/settings/invoice-prefix', { company: selectedCompany, prefix: pfxDraft ?? '' })).data;
      await prefix.refetch();
      setPfxDraft(null);
      success('Saved', `New invoices of ${selectedCompany} will be numbered like ${r.example}.`);
    } catch {
      // message shown by the api layer
    } finally {
      setPfxSaving(false);
    }
  };

  const saveTds = async (patch: { enabled?: boolean; goods_buyer?: boolean; catch_up?: boolean; rounding?: 'rupee' | 'paise'; default_choice?: 'ask' | 'yes' | 'no' }) => {
    setTdsSaving(true);
    try {
      await api.put('/tds/settings', { company: selectedCompany, ...patch });
      await tdsSettings.refetch();
      if (patch.enabled !== undefined) success(patch.enabled ? 'TDS is on' : 'TDS is off', `${selectedCompany}: ${patch.enabled ? 'TDS details can now be used for this company.' : 'bills are posted exactly as before.'}`);
    } catch {
      // message shown by the api layer
    } finally {
      setTdsSaving(false);
    }
  };

  const saveWriteOff = async () => {
    const v = parseFloat(woDraft ?? '');
    if (Number.isNaN(v) || v < 0 || v > 10000) {
      error('Write-off limit', 'Enter an amount from 0 to 10,000.');
      return;
    }
    setWoSaving(true);
    try {
      await api.put('/settings/receipt-rules', { writeoff_limit: v });
      await receiptRules.refetch();
      setWoDraft(null);
      success('Saved', `Up to ${formatINR(v)} can now be written off on a receipt.`);
    } catch {
      // message shown by the api layer
    } finally {
      setWoSaving(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPassword.length < 8) {
      error('Password Too Short', 'New password must be at least 8 characters long.');
      return;
    }
    if (newPassword !== confirmPassword) {
      error('Passwords Do Not Match', 'New password and confirmation must match exactly.');
      return;
    }
    setIsSubmitting(true);
    try {
      await updateUserPassword({ old_password: oldPassword, new_password: newPassword });
      success('Password Updated', 'Your password has been changed successfully.');
      setOldPassword('');
      setNewPassword('');
      setConfirmPassword('');
      onClose();
    } catch {
      // Toast is handled by api interceptor
    } finally {
      setIsSubmitting(false);
    }
  };

  const refreshVch = async () => {
    setRefreshing(true);
    try {
      const r = (await api.post('/vouchers/refresh', { company: selectedCompany })).data;
      success('Vch numbers refreshed', `${r.changed.length} folder(s) renamed, ${r.unchanged} unchanged.`);
    } catch {
      // message shown by the api layer
    } finally {
      setRefreshing(false);
    }
  };

  const nav: { id: Section; label: string; icon: React.ReactNode; show: boolean }[] = [
    { id: 'tally', label: 'Tally connection', icon: <Server className="w-4 h-4" />, show: !mustChange },
    { id: 'rules', label: 'Rules', icon: <Scale className="w-4 h-4" />, show: admin },
    { id: 'data', label: 'Data & folders', icon: <HardDrive className="w-4 h-4" />, show: admin },
    { id: 'password', label: 'My password', icon: <KeyRound className="w-4 h-4" />, show: true },
  ];
  const t = tallyQuery.data;
  const input = 'w-full bg-background border border-border text-text text-sm rounded-md px-3 py-2 focus:outline-none focus:border-primary transition-colors';
  const ownDays = credit ? Object.keys(credit.suppliers || {}).length : 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4" role="dialog" aria-modal="true" aria-label="Settings">
      <div className="bg-surface border border-border rounded-xl shadow-2xl w-full max-w-3xl overflow-hidden animate-in fade-in zoom-in-95 duration-150 flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-border">
          <div className="flex items-center gap-2.5">
            <SettingsIcon className="w-5 h-5 text-primary" />
            <h3 className="font-bold text-base text-text">Settings</h3>
            {health?.version && <span className="text-2xs text-text-muted font-mono px-1.5 py-0.5 rounded border border-border">v{health.version}</span>}
          </div>
          <button data-dialog-close onClick={onClose} className="text-text-muted hover:text-text p-1.5 rounded-md hover:bg-surface-raised" aria-label="Close settings">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex flex-col sm:flex-row flex-1 min-h-0">
          {/* Menu */}
          <nav className="sm:w-48 shrink-0 border-b sm:border-b-0 sm:border-r border-border p-2 flex sm:flex-col gap-1 overflow-x-auto" aria-label="Settings sections">
            {nav.filter((n) => n.show).map((n) => (
              <button
                key={n.id}
                type="button"
                onClick={() => setSection(n.id)}
                aria-current={section === n.id ? 'page' : undefined}
                className={`flex items-center gap-2 px-3 py-2 rounded-md text-xs font-semibold whitespace-nowrap transition-colors ${
                  section === n.id ? 'bg-primary/10 text-primary' : 'text-text-muted hover:text-text hover:bg-surface-raised'
                }`}
              >
                {n.icon}
                {n.label}
              </button>
            ))}
          </nav>

          {/* Content */}
          <div className="flex-1 min-w-0 p-5 overflow-y-auto space-y-4 sm:min-h-[420px]">
            {section === 'tally' && (
              <>
                <Card
                  title="Tally Prime"
                  icon={<Server className="w-4 h-4 text-primary" />}
                  action={
                    <span className={`inline-flex items-center gap-1.5 text-xs font-bold ${t?.online ? 'text-emerald-400' : 'text-rose-400'}`}>
                      {t?.online ? <CheckCircle2 className="w-4 h-4" /> : <AlertCircle className="w-4 h-4" />}
                      {t ? (t.online ? 'Connected' : 'Not connected') : '...'}
                    </span>
                  }
                >
                  <div className="grid grid-cols-2 gap-3 pt-1">
                    <div>
                      <div className="text-2xs uppercase tracking-wider">Address</div>
                      <div className="font-mono text-sm text-text font-bold">{t?.host ?? '127.0.0.1'}</div>
                    </div>
                    <div>
                      <div className="text-2xs uppercase tracking-wider">Port</div>
                      <div className="font-mono text-sm text-text font-bold">{t?.port ?? '-'}</div>
                    </div>
                    <div>
                      <div className="text-2xs uppercase tracking-wider">Signed in as</div>
                      <div className="text-sm text-text font-bold">{user?.username}</div>
                    </div>
                    <div>
                      <div className="text-2xs uppercase tracking-wider">Company in use</div>
                      <div className="text-sm text-text font-bold truncate">{selectedCompany || '-'}</div>
                    </div>
                  </div>
                </Card>
                <Card title="Choose the Tally to use" icon={<RefreshCw className="w-4 h-4 text-primary" />}>
                  <TallyPicker status={t} isLoading={tallyQuery.isFetching} onRefresh={() => tallyQuery.refetch()} />
                </Card>
              </>
            )}

            {section === 'rules' && admin && (
              <>
                <Card title="Cash payments" icon={<Scale className="w-4 h-4 text-primary" />}
                  action={<ActionButton onClick={() => setCashOpen(true)}>Change</ActionButton>}>
                  {cashRule ? (
                    <ul className="space-y-1">
                      <li>One cash payment can be at most <b className="text-text">{formatINR(cashRule.single_limit)}</b> (no exceptions).</li>
                      <li>{cashRule.day_notice
                        ? <>A notice is shown when one supplier gets more than <b className="text-text">{formatINR(cashRule.day_limit)}</b> in cash on one day (Income Tax s.40A(3)).</>
                        : 'Day notice is off.'}</li>
                    </ul>
                  ) : '...'}
                </Card>
                <Card title={`Supplier credit days${selectedCompany ? ` - ${selectedCompany}` : ''}`} icon={<Scale className="w-4 h-4 text-primary" />}
                  action={<ActionButton disabled={!selectedCompany} onClick={() => setCreditOpen(true)}>Change</ActionButton>}>
                  {!selectedCompany ? 'Choose a company first.' : credit ? (
                    <ul className="space-y-1">
                      <li>Bills are due <b className="text-text">{credit.default} days</b> after the bill date.</li>
                      <li>{ownDays ? `${ownDays} supplier${ownDays === 1 ? ' has' : 's have'} their own days.` : 'No supplier has its own days.'}</li>
                      <li>When a bill has a due date in Tally, that date is used.</li>
                    </ul>
                  ) : '...'}
                </Card>
                <Card title={`Customer credit days${selectedCompany ? ` - ${selectedCompany}` : ''}`} icon={<Scale className="w-4 h-4 text-primary" />}
                  action={<ActionButton disabled={!selectedCompany} onClick={() => setCustCreditOpen(true)}>Change</ActionButton>}>
                  {!selectedCompany ? 'Choose a company first.' : custCredit ? (
                    <ul className="space-y-1">
                      <li>Customers should pay <b className="text-text">{custCredit.default} days</b> after the invoice date.</li>
                      <li>{Object.keys(custCredit.suppliers || {}).length
                        ? `${Object.keys(custCredit.suppliers).length} customer(s) have their own days.` : 'No customer has its own days.'}</li>
                      <li>When an invoice has a due date in Tally, that date is used.</li>
                    </ul>
                  ) : '...'}
                </Card>
                <Card title={`TDS${selectedCompany ? ` - ${selectedCompany}` : ''}`} icon={<Scale className="w-4 h-4 text-primary" />}
                  action={tdsSettings.data?.enabled ? <ActionButton onClick={() => setTdsMasterOpen(true)}>TDS master</ActionButton> : undefined}>
                  {!selectedCompany ? 'Choose a company first.' : tdsSettings.data ? (
                    <div className="space-y-2">
                      <label className="flex items-center gap-2 font-semibold text-text">
                        <input type="checkbox" disabled={tdsSaving} checked={tdsSettings.data.enabled} onChange={(e) => saveTds({ enabled: e.target.checked })} />
                        Deduct TDS on supplier bills
                      </label>
                      <p>{tdsSettings.data.enabled ? 'On. Choose the TDS on each bill. Your CA should check the TDS master first.' : 'Off. Bills are posted exactly as before.'}</p>
                      {tdsSettings.data.enabled && (
                        <label className="flex flex-wrap items-center gap-2 text-text">
                          On a new supplier bill, "Deduct TDS?" starts as
                          <select aria-label="TDS default on bills" disabled={tdsSaving} value={tdsSettings.data.default_choice}
                            onChange={(e) => saveTds({ default_choice: e.target.value as 'ask' | 'yes' | 'no' })}
                            className="bg-background border border-border rounded px-2 py-1 text-xs text-text">
                            <option value="ask">Ask me each time</option>
                            <option value="yes">Yes</option>
                            <option value="no">No</option>
                          </select>
                          <span className="text-2xs text-text-muted w-full">A supplier can have its own choice under Supplier PAN.</span>
                        </label>
                      )}
                      {tdsSettings.data.enabled && (
                        <details className="text-text">
                          <summary className="cursor-pointer text-text-muted font-semibold">More options</summary>
                          <div className="space-y-2 pt-2">
                            <label className="flex items-center gap-2">
                              <input type="checkbox" disabled={tdsSaving} checked={tdsSettings.data.goods_buyer} onChange={(e) => saveTds({ goods_buyer: e.target.checked })} />
                              Buyer covered by the purchase-of-goods rule (0.1% above ₹50 lakh)
                            </label>
                            <label className="flex items-start gap-2">
                              <input type="checkbox" className="mt-0.5" disabled={tdsSaving} checked={tdsSettings.data.catch_up} onChange={(e) => saveTds({ catch_up: e.target.checked })} />
                              <span>When a yearly limit is crossed, also deduct on earlier payments (catch-up)</span>
                            </label>
                            <label className="flex items-center gap-2">
                              Round TDS to
                              <select disabled={tdsSaving} value={tdsSettings.data.rounding} onChange={(e) => saveTds({ rounding: e.target.value as 'rupee' | 'paise' })}
                                className="bg-background border border-border rounded px-2 py-1 text-xs text-text">
                                <option value="rupee">the nearest rupee</option>
                                <option value="paise">paise</option>
                              </select>
                            </label>
                          </div>
                        </details>
                      )}
                    </div>
                  ) : '...'}
                </Card>
                <Card title="Receiving money from customers" icon={<Scale className="w-4 h-4 text-primary" />}>
                  <ul className="space-y-1">
                    <li>Cash of <b className="text-text">₹2,00,000 or more</b> from one customer in a day is blocked (Income Tax s.269ST, no exceptions).</li>
                    <li className="flex flex-wrap items-center gap-2">
                      <span>A small difference of up to</span>
                      <input aria-label="Write-off limit" type="number" min="0" max="10000" step="1"
                        value={woDraft ?? String(receiptRules.data?.writeoff_limit ?? '')}
                        onChange={(e) => setWoDraft(e.target.value)}
                        className="w-24 bg-background border border-border rounded px-2 py-1 text-xs font-mono text-text focus:outline-none focus:border-primary" />
                      <span>can be written off as discount.</span>
                      {woDraft !== null && <ActionButton disabled={woSaving} onClick={saveWriteOff}>{woSaving ? 'Saving...' : 'Save'}</ActionButton>}
                    </li>
                  </ul>
                </Card>
                <Card title={`Invoice numbers${selectedCompany ? ` - ${selectedCompany}` : ''}`} icon={<Scale className="w-4 h-4 text-primary" />}>
                  {!selectedCompany ? 'Choose a company first.' : (
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span>Prefix</span>
                        <input aria-label="Invoice prefix" maxLength={12} value={pfxDraft ?? prefix.data?.prefix ?? ''}
                          onChange={(e) => setPfxDraft(e.target.value.replace(/[^A-Za-z0-9-]/g, '').slice(0, 12))} placeholder="INV"
                          className="w-28 bg-background border border-border rounded px-2 py-1 text-xs font-mono text-text focus:outline-none focus:border-primary" />
                        {pfxDraft !== null && pfxDraft !== prefix.data?.prefix && (
                          <ActionButton disabled={pfxSaving || !pfxDraft} onClick={savePrefix}>{pfxSaving ? 'Saving...' : 'Save'}</ActionButton>
                        )}
                      </div>
                      <div>Next invoices look like <b className="font-mono text-text">
                        {pfxDraft ? (prefix.data?.example || '').replace(/^[^/]*/, pfxDraft) : prefix.data?.example || '...'}</b>
                        {' '}(the year and number are added for you; you can still type your own number on Add Invoice).</div>
                    </div>
                  )}
                </Card>
              </>
            )}

            {section === 'data' && admin && (
              <>
                <Card title="Tally voucher numbers" icon={<RefreshCw className="w-4 h-4 text-primary" />}
                  action={<ActionButton disabled={refreshing || !selectedCompany} onClick={refreshVch}>{refreshing ? 'Refreshing...' : 'Refresh'}</ActionButton>}>
                  If Tally renumbered vouchers (for example after deleting one), refresh to rename the voucher folders of {selectedCompany || 'the current company'}.
                </Card>
                <Card title="Where your data is saved" icon={<HardDrive className="w-4 h-4 text-primary" />}>
                  <StorageLocations defaultOpen hideToggle />
                </Card>
              </>
            )}

            {section === 'password' && (
              <form onSubmit={handleSubmit} className="max-w-sm space-y-3">
                <h4 className="text-sm font-bold text-text flex items-center gap-2"><KeyRound className="w-4 h-4 text-primary" />Change my password</h4>
                {mustChange && (
                  <div className="p-3 bg-accent/10 border border-accent/30 rounded-md text-xs text-text flex items-start gap-2">
                    <ShieldAlert className="w-4 h-4 text-accent shrink-0 mt-0.5" />
                    <span>You are using the first-time password. Please choose your own password to continue.</span>
                  </div>
                )}
                <label className="block text-xs font-semibold text-text-muted">Current password
                  <input type="password" required value={oldPassword} onChange={(e) => setOldPassword(e.target.value)} className={`mt-1 ${input}`} />
                </label>
                <label className="block text-xs font-semibold text-text-muted">New password (at least 8 characters)
                  <input type="password" required minLength={8} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} className={`mt-1 ${input}`} />
                </label>
                <label className="block text-xs font-semibold text-text-muted">Type the new password again
                  <input type="password" required minLength={8} value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} className={`mt-1 ${input}`} />
                </label>
                <div className="pt-1 flex gap-2">
                  <button type="submit" disabled={isSubmitting}
                    className="px-4 py-2 text-xs font-bold text-white bg-primary hover:bg-primary-hover rounded-md disabled:opacity-50">
                    {isSubmitting ? 'Saving...' : 'Save new password'}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
        {cashOpen && <CashLimitModal onClose={() => setCashOpen(false)} />}
        {tdsMasterOpen && <TdsMasterModal onClose={() => setTdsMasterOpen(false)} />}
        {creditOpen && selectedCompany && <CreditDaysModal company={selectedCompany} onClose={() => setCreditOpen(false)} />}
        {custCreditOpen && selectedCompany && <CreditDaysModal company={selectedCompany} side="customer" onClose={() => setCustCreditOpen(false)} />}
      </div>
    </div>
  );
};
