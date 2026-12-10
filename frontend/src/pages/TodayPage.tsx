import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowRight, Coins, FileText, FilePlus2, HandCoins, IndianRupee, Landmark } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useCompanies } from '../components/Common/useCompanies';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { NewCompanyButton } from '../components/Common/NewCompanyButton';
import { PageHeader } from '../components/Common/PageHeader';
import { StatCard } from '../components/Common/StatCard';
import { usePendingSummary, useCanUsePending } from '../components/Pending/usePending';
import { useTdsSettings } from '../components/Tds/useTds';
import { formatINR } from '../utils/formatters';
import { Home } from 'lucide-react';

interface ToPayItem { id: string; kind: 'bill' | 'tds'; party: string; what: string; due_date: string; days_to_due: number | null; status: string; amount: number }
interface ToPay { items: ToPayItem[]; totals: { total: number; late: number; week: number; government: number; late_count: number; count: number }; as_of: string | null }
interface Unpaid { total: number; count: number; late_total: number; late_count: number }

const dmy = (s: string) => (s && s.length === 10 ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : s || '');
const greeting = (d = new Date()) => (d.getHours() < 12 ? 'Good morning' : d.getHours() < 17 ? 'Good afternoon' : 'Good evening');

/** The home page: what needs attention today, the money to pay and collect, and the four things people enter. */
export const TodayPage: React.FC = () => {
  const { hasPermission, user } = useAuth();
  const navigate = useNavigate();
  const { companies, company, setCompany } = useCompanies();
  const tds = useTdsSettings(company);
  const canPay = hasPermission('unpaid_bills') || hasPermission('reports');
  const canCollect = hasPermission('customers');
  const canSeeTds = (hasPermission('reports') || hasPermission('all_suppliers')) && !!tds.data?.enabled;
  const canUsePending = useCanUsePending();
  const { data: pending } = usePendingSummary();

  const toPay = useQuery<ToPay>({
    queryKey: ['unpaid_bills', 'today', company],
    queryFn: async () => (await api.get('/reports/to-pay', { params: { company, kind: hasPermission('reports') ? 'all' : 'suppliers' } })).data,
    enabled: !!company && canPay, retry: false,
  });
  // Money in each bank and in cash, as per Tally (read with the company's ledgers)
  const canSeeBank = hasPermission('pay_bill') || hasPermission('reports') || hasPermission('unpaid_bills');
  const canRecon = hasPermission('bank_reconcile');
  const recon = useQuery<{ accounts: { bank_ledger: string; reconciled_to: string | null; open: { id: string }[] }[] }>({
    queryKey: ['bank-accounts', company], queryFn: async () => (await api.get('/banking/accounts', { params: { company } })).data,
    enabled: !!company && canRecon, retry: false, staleTime: 60000,
  });
  const money = useQuery<{ bank_balances?: Record<string, number>; cash_balances?: Record<string, number>; as_of?: string | null }>({
    queryKey: ['masters', company],
    queryFn: async () => (await api.get('/masters', { params: { company } })).data,
    enabled: canSeeBank && !!company,
    staleTime: 15000,
    retry: false,
  });
  const unpaid = useQuery<Unpaid>({
    queryKey: ['unpaid-invoices', company, 'today'],
    queryFn: async () => (await api.get('/customers/unpaid', { params: { company } })).data,
    enabled: !!company && canCollect, retry: false,
  });
  const pans = useQuery<{ missing_pan: number }>({
    queryKey: ['tds-suppliers-count', company],
    queryFn: async () => (await api.get('/tds/suppliers', { params: { company } })).data,
    enabled: !!company && canSeeTds && hasPermission('all_suppliers'), retry: false,
  });

  const t = toPay.data?.totals;
  const lateTotal = t?.late ?? 0;
  const due = (toPay.data?.items || []).filter((i) => i.status === 'late' || i.status === 'week').slice(0, 5);
  const failed = pending?.failed ?? 0;
  const waiting = (pending?.total_open ?? 0) - failed;
  const missing = pans.data?.missing_pan ?? 0;

  const attention: { key: string; tone: 'error' | 'warn' | 'info'; badge: string; title: string; text: string; to: string; action: string }[] = [];
  // TDS reminder: a month of TDS due within a week, or already late (the usual date is the 7th of the next month)
  if (canSeeTds && hasPermission('reports')) {
    (toPay.data?.items || []).filter((i) => i.kind === 'tds' && (i.status === 'late' || i.status === 'week')).forEach((i) => {
      const month = i.what.replace('TDS deducted in ', '');
      attention.push({ key: `tds-${i.id}`, tone: i.status === 'late' ? 'error' : 'warn', badge: 'TDS',
        title: i.status === 'late' ? `TDS of ${month} (${formatINR(i.amount)}) is late` : `TDS of ${month} (${formatINR(i.amount)}) is due by ${dmy(i.due_date)}`,
        text: i.status === 'late' ? `It was due on ${dmy(i.due_date)}. Pay the challan, then post it from What to pay.` : 'Pay the challan, then post it from What to pay.',
        to: '/to-pay?view=government', action: 'Pay' });
    });
  }
  // bank reconciliation: once a company has started it, a bank not reconciled up to the end of last month is a reminder
  const accts = recon.data?.accounts || [];
  if (canRecon && accts.some((a) => a.reconciled_to || a.open.length)) {
    const d = new Date(); const end = new Date(d.getFullYear(), d.getMonth(), 0);
    const endIso = `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`;
    const behind = accts.filter((a) => !a.reconciled_to || a.reconciled_to < endIso);
    const month = end.toLocaleString('en-IN', { month: 'long', year: 'numeric' });
    if (behind.length) attention.push({ key: 'bank-recon', tone: 'info', badge: 'BRS', title: `${behind.length === 1 ? behind[0].bank_ledger + ' is' : `${behind.length} banks are`} not reconciled for ${month}`,
      text: behind.length === 1 ? 'Upload its statement and finish the month.' : behind.map((a) => a.bank_ledger).join(', '), to: '/bank-reconcile', action: 'Reconcile' });
  }
  if (canUsePending && failed > 0) attention.push({ key: 'failed', tone: 'error', badge: '!', title: `${failed} saved ${failed === 1 ? 'entry' : 'entries'} could not be posted`, text: 'Open Pending to edit or delete them.', to: '/pending', action: 'Open' });
  if (missing > 0) attention.push({ key: 'pan', tone: 'warn', badge: 'PAN', title: `${missing} supplier${missing === 1 ? ' has' : 's have'} no valid PAN`, text: 'TDS is deducted at the higher rate until a PAN is added.', to: '/tds?tab=pan', action: 'Add' });
  if (canUsePending && waiting > 0) attention.push({ key: 'waiting', tone: 'info', badge: String(waiting), title: `${waiting} ${waiting === 1 ? 'entry is' : 'entries are'} waiting for Tally`, text: 'They post by themselves when Tally is back.', to: '/pending', action: 'See' });

  const enter = [
    { to: '/add-bill', title: 'New bill', text: 'A supplier bill, with GST and TDS', hint: 'F9', icon: FilePlus2, visible: hasPermission('add_bill') },
    { to: '/pay-bill', title: 'Pay a supplier', text: 'Against an unpaid bill', hint: 'F5', icon: IndianRupee, visible: hasPermission('pay_bill') },
    { to: '/add-invoice', title: 'New invoice', text: 'A sale to a customer', hint: 'F8', icon: FileText, visible: hasPermission('add_invoice') },
    { to: '/receive-payment', title: 'Receive money', text: 'Against an invoice', hint: 'F6', icon: HandCoins, visible: hasPermission('receive_payment') },
  ].filter((e) => e.visible);

  const tone = { error: 'bg-error/10 text-error', warn: 'bg-warn/10 text-warn', info: 'bg-info/10 text-info' } as const;
  const chip = (i: ToPayItem) => i.status === 'late' ? 'bg-error/10 text-error' : 'bg-warn/10 text-warn';
  const chipText = (i: ToPayItem) => i.status === 'late' ? `Late ${Math.abs(i.days_to_due ?? 0)} day${Math.abs(i.days_to_due ?? 0) === 1 ? '' : 's'}` : i.days_to_due === 0 ? 'Today' : `In ${i.days_to_due} day${i.days_to_due === 1 ? '' : 's'}`;

  return (
    <div className="space-y-5">
      <PageHeader icon={Home} title={`${greeting()}${user?.full_name ? `, ${user.full_name.split(' ')[0]}` : ''}. Here is your day.`}
        subtitle={`${company || 'No company open in Tally'} · ${new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}`}
        actions={<>
          <select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
            className="bg-surface border border-border rounded-lg px-3 py-2 text-sm font-bold text-text focus:outline-none focus:border-primary">
            {companies.length === 0 && <option value="">No company open in Tally</option>}
            <CompanyOptions companies={companies} />
          </select>
          <NewCompanyButton /></>
        } />

      {attention.some((a) => a.tone !== 'info') && (
        <div className="flex flex-wrap items-center gap-3 px-4 py-3 rounded-xl border border-error/40 bg-error/10 text-sm" role="alert" data-testid="today-alert">
          <AlertTriangle className="w-4 h-4 text-error shrink-0" />
          <span className="flex-1 min-w-[220px] text-text"><b>{attention.filter((a) => a.tone !== 'info').length === 1 ? '1 thing needs' : `${attention.filter((a) => a.tone !== 'info').length} things need`} you first.</b>{' '}
            {attention.filter((a) => a.tone !== 'info').map((a) => a.title).join('. ')}.</span>
        </div>
      )}

      {(canPay || canCollect) && (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
          {canPay && <StatCard label="Late to pay" tag="Creditors" value={t ? formatINR(lateTotal) : '-'} tone={lateTotal > 0.01 ? 'error' : 'success'}
            sub={t ? (t.late_count ? `${t.late_count} past the due date` : 'Nothing is late') : 'Reading Tally...'} />}
          {canPay && <StatCard label="To pay this week" tag="Creditors" value={t ? formatINR(t.week) : '-'} tone={(t?.week ?? 0) > 0.01 ? 'warn' : 'default'}
            sub="Suppliers, today and the next 6 days" />}
          {canSeeTds && hasPermission('reports') && <StatCard label="TDS due to government" tag="Government" value={t ? formatINR(t.government) : '-'} sub="Deducted, not yet paid" />}
          {canPay && !(canSeeTds && hasPermission('reports')) && <StatCard label="All unpaid bills" tag="Creditors" value={t ? formatINR(t.total) : '-'} sub={t ? `${t.count} item${t.count === 1 ? '' : 's'}` : ''} />}
          {canCollect && <StatCard label="To collect" tag="Debtors" value={unpaid.data ? formatINR(unpaid.data.total) : '-'}
            sub={unpaid.data ? (unpaid.data.late_total > 0.01 ? `${formatINR(unpaid.data.late_total)} of it is late` : `${unpaid.data.count} customer invoice${unpaid.data.count === 1 ? '' : 's'}`) : 'Reading Tally...'}
            tone={unpaid.data && unpaid.data.late_total > 0.01 ? 'success' : 'default'} subTone={unpaid.data && unpaid.data.late_total > 0.01 ? 'error' : 'default'} />}
        </div>
      )}

      {canSeeBank && money.data && (Object.keys(money.data.bank_balances || {}).length + Object.keys(money.data.cash_balances || {}).length) > 0 && (
        <section className="rounded-xl border border-border bg-surface px-4 py-3" aria-label="Money in the bank" data-testid="today-bank">
          <div className="flex items-center gap-2 text-3xs font-bold uppercase tracking-widest text-text-muted mb-2">
            <Landmark className="w-3.5 h-3.5" /> Money in the bank and cash, as in Tally{money.data.as_of ? ` (copy of ${money.data.as_of}: Tally is offline)` : ''}
          </div>
          <div className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
            {[...Object.entries(money.data.bank_balances || {}), ...Object.entries(money.data.cash_balances || {})].map(([name, bal]) => (
              <div key={name} data-testid="today-bank-row"><span className="text-text-muted">{name}</span>{' '}
                <b className={`font-mono ${bal < -0.004 ? 'text-error' : 'text-text'}`}>{formatINR(bal)}</b>
                {bal < -0.004 && <span className="text-2xs text-error"> overdrawn</span>}</div>))}
          </div>
        </section>
      )}

      {enter.length > 0 && (
        <div>
          <div className="text-3xs font-bold uppercase tracking-widest text-text-muted mb-2">Enter something new</div>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
            {enter.map((e) => {
              const I = e.icon;
              return (
                <button key={e.to} type="button" onClick={() => navigate(e.to)}
                  className="text-left rounded-xl border border-border bg-surface px-4 py-3 hover:border-primary hover:bg-primary/5 transition-colors">
                  <span className="flex items-center gap-2 font-bold text-text"><I className="w-4 h-4 text-primary" /> {e.title}</span>
                  <span className="block text-sm text-text-muted mt-0.5">{e.text}</span>
                  <kbd className="inline-block mt-1.5 text-3xs font-semibold text-text-muted bg-surface-raised border border-border rounded px-1.5">{e.hint}</kbd>
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-4">
        {canPay && (
          <section className="rounded-xl border border-border bg-surface overflow-hidden" aria-label="Due in the next 7 days">
            <header className="flex items-center justify-between px-4 py-3 border-b border-border">
              <h3 className="font-bold text-text">Suppliers to pay: late and due in 7 days</h3>
              <Link to="/to-pay" className="text-sm font-semibold text-primary hover:underline inline-flex items-center gap-1">What to pay <ArrowRight className="w-3.5 h-3.5" /></Link>
            </header>
            {due.length === 0 ? (
              <p className="px-4 py-6 text-sm text-text-muted">{toPay.isLoading ? 'Reading Tally...' : toPay.isError ? 'Could not read the bills from Tally.' : 'Nothing is late and nothing is due this week.'}</p>
            ) : due.map((i) => (
              <div key={i.id} className="grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-3 px-4 py-2.5 border-t border-border first:border-t-0">
                <div className="min-w-0"><div className="font-semibold text-text truncate">{i.party}</div><div className="text-xs text-text-muted truncate">{i.what} · due {dmy(i.due_date)}</div></div>
                <span className={`text-xs font-bold px-2.5 py-0.5 rounded-full whitespace-nowrap ${chip(i)}`}>{chipText(i)}</span>
                <span className="font-mono font-bold text-right">{formatINR(i.amount)}</span>
              </div>
            ))}
          </section>
        )}
        <section className="rounded-xl border border-border bg-surface overflow-hidden" aria-label="Needs attention">
          <header className="flex items-center justify-between px-4 py-3 border-b border-border">
            <h3 className="font-bold text-text">Needs attention</h3>
            {canUsePending && <Link to="/pending" className="text-sm font-semibold text-primary hover:underline">Pending</Link>}
          </header>
          {attention.length === 0 ? (
            <p className="px-4 py-6 text-sm text-text-muted">Nothing needs you right now.</p>
          ) : attention.map((a) => (
            <div key={a.key} className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3 px-4 py-3 border-t border-border first:border-t-0">
              <span className={`min-w-8 h-8 px-1.5 rounded-lg grid place-items-center text-xs font-extrabold ${tone[a.tone]}`}>{a.badge}</span>
              <div className="min-w-0"><div className="font-semibold text-text">{a.title}</div><div className="text-xs text-text-muted">{a.text}</div></div>
              <Link to={a.to} className="px-3 py-1.5 rounded-lg border border-border bg-surface text-sm font-semibold text-text hover:bg-surface-raised">{a.action}</Link>
            </div>
          ))}
        </section>
      </div>

      {!canPay && !canCollect && enter.length === 0 && (
        <p className="text-sm text-text-muted">Your account has no screens yet. Ask an administrator to give you access.</p>
      )}
      {toPay.data?.as_of && <p className="text-xs text-text-muted">Tally Prime is offline: the bills shown are the last copy read ({toPay.data.as_of}).</p>}
      {/* a TDS note only people who can see TDS get */}
      {canSeeTds && hasPermission('reports') && (t?.government ?? 0) > 0.01 && (
        <p className="text-xs text-text-muted"><Coins className="inline w-3.5 h-3.5 mr-1" />The TDS above is the usual due date, the 7th of the next month. <Link to="/to-pay" className="text-primary font-semibold">See it by supplier</Link>.</p>
      )}
    </div>
  );
};
