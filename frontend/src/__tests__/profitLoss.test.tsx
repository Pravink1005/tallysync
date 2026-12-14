import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const m = vi.hoisted(() => ({ get: vi.fn(), perms: true }));
const get = m.get;
vi.mock('../services/api', () => ({ api: { get: (...a: unknown[]) => m.get(...a) } }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => m.perms }) }));
vi.mock('../components/Common/useCompanies', () => ({
  useTallyOnline: () => true,
  useCompanies: () => ({ companies: ['Pratice'], company: 'Pratice', setCompany: () => {}, refresh: () => {} }),
}));

import { ProfitLossPage, period, tFormat, type ProfitLossReport } from '../pages/ProfitLossPage';

const sec = (kind: string, name: string, amount: number, lines: [string, number, boolean?][] = []) =>
  ({ kind, name, amount, lines: lines.map(([n, a, g]) => ({ name: n, amount: a, is_group: !!g })) });
const base = (over: Partial<ProfitLossReport> = {}): ProfitLossReport => ({
  company: 'Pratice', date_from: '2026-04-01', date_to: '2026-12-31',
  sections: {
    opening_stock: sec('opening_stock', 'Opening Stock', 0), purchase: sec('purchase', 'Purchase Accounts', 0), direct_expense: sec('direct_expense', 'Direct Expenses', 0),
    sales: sec('sales', 'Sales Accounts', 340447.56, [['Course Fees', 302317.02], ['Internship Fees', 38130.54], ['Zero Fees', 0]]),
    direct_income: sec('direct_income', 'Direct Incomes', 0), closing_stock: sec('closing_stock', 'Closing Stock', 0),
    indirect_income: sec('indirect_income', 'Indirect Incomes', 0.86, [['Round Off', 0.86]]),
    indirect_expense: sec('indirect_expense', 'Indirect Expenses', 733238.43, [['Salaries and Fees Paid', 504500], ['Rent', 24000]]),
  } as ProfitLossReport['sections'],
  trading: { debit_total: 340447.56, credit_total: 340447.56, gross: 340447.56, gross_label: 'Gross Profit' },
  profit_loss: { debit_total: 733238.43, credit_total: 733238.43, net: -392790.01, net_label: 'Nett Loss' },
  cards: { revenue: 340448.42, gross: 340447.56, gross_pct: 100, expenses: 733238.43, net: -392790.01 },
  check: { checked: true, tally_net_profit: -392790.01, match: true }, warnings: [], pending_count: 0, ...over,
});

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ProfitLossPage /></QueryClientProvider>);

describe('tFormat (the two columns)', () => {
  it('profit: Gross Profit c/o on the debit side, Nett Loss on the credit side, both sides add to the same total', () => {
    const r = base(), t = tFormat(r);
    expect(t.tradingDr.at(-1)).toMatchObject({ label: 'Gross Profit c/o', amount: 340447.56 });
    expect(t.plCr.at(-1)).toMatchObject({ label: 'Nett Loss', amount: 392790.01 });
    expect(t.plCr[0]).toMatchObject({ label: 'Gross Profit b/f' });
    const sum = (rows: { amount: number; level: number }[]) => rows.filter((x) => x.level === 0).reduce((a, x) => a + x.amount, 0);
    expect(sum(t.tradingDr)).toBeCloseTo(r.trading.debit_total, 2); expect(sum(t.tradingCr)).toBeCloseTo(r.trading.credit_total, 2);
    expect(sum(t.plDr)).toBeCloseTo(r.profit_loss.debit_total, 2); expect(sum(t.plCr)).toBeCloseTo(r.profit_loss.credit_total, 2);
  });
  it('loss at gross level puts Gross Loss c/o on the credit side and Gross Loss b/f on the debit side of the P&L', () => {
    const r = base({ trading: { debit_total: 136000, credit_total: 136000, gross: -114000, gross_label: 'Gross Loss' } });
    const t = tFormat(r);
    expect(t.tradingCr.at(-1)).toMatchObject({ label: 'Gross Loss c/o', amount: 114000 });
    expect(t.plDr[0]).toMatchObject({ label: 'Gross Loss b/f', amount: 114000 });
  });
  it('nett profit sits on the debit side', () => {
    const t = tFormat(base({ profit_loss: { debit_total: 5, credit_total: 5, net: 5, net_label: 'Nett Profit' } }));
    expect(t.plDr.at(-1)).toMatchObject({ label: 'Nett Profit', amount: 5 });
  });
  it('hides nil ledgers unless asked, and keeps empty groups out', () => {
    expect(tFormat(base()).tradingCr.map((r) => r.label)).not.toContain('Zero Fees');
    expect(tFormat(base(), true).tradingCr.map((r) => r.label)).toContain('Zero Fees');
    expect(tFormat(base()).tradingDr.map((r) => r.label)).not.toContain('Purchase Accounts');
  });
});

describe('period presets', () => {
  it('runs April to March', () => {
    expect(period('fy', new Date(2026, 10, 15))).toEqual(['2026-04-01', '2027-03-31']);
    expect(period('fy', new Date(2027, 1, 10))).toEqual(['2026-04-01', '2027-03-31']);
    expect(period('last', new Date(2026, 0, 5))).toEqual(['2025-12-01', '2025-12-31']);
    expect(period('quarter', new Date(2026, 10, 15))).toEqual(['2026-10-01', '2026-12-31']);
  });
});

describe('Profit & Loss page', () => {
  beforeEach(() => { get.mockReset(); m.perms = true; });

  it('shows the cards, both accounts, and that it matches Tally', async () => {
    get.mockResolvedValue({ data: base() });
    show();
    expect(await screen.findByText(/Matches Tally's Balance Sheet/)).toBeTruthy();
    expect(screen.getByText('Nett loss')).toBeTruthy();
    expect(screen.getByText('Course Fees')).toBeTruthy();
    expect(screen.getByText('Gross Profit c/o')).toBeTruthy();
    expect(get).toHaveBeenCalledWith('/reports/profit-loss', { params: expect.objectContaining({ company: 'Pratice' }) });
  });

  it('warns when entries are still in Pending', async () => {
    get.mockResolvedValue({ data: base({ pending_count: 2 }) });
    show();
    expect((await screen.findByTestId('pl-pending')).textContent).toContain('2 entries are in Pending');
  });

  it('shows a mismatch with Tally and any warning', async () => {
    get.mockResolvedValue({ data: base({ check: { checked: true, tally_net_profit: 1, match: false }, warnings: ['Check this'] }) });
    show();
    expect(await screen.findByText("Does not match Tally's Balance Sheet")).toBeTruthy();
    expect(screen.getByText('Check this')).toBeTruthy();
  });

  it('clicking a ledger opens its vouchers', async () => {
    get.mockImplementation((url: string) => Promise.resolve({ data: url.endsWith('/vouchers')
      ? { vouchers: [{ date: '2026-05-02', type: 'Payment', number: '7', party: 'Landlord', ref: '', narration: '', amount: -24000 }], total: -24000, ledgers: 1 }
      : base() }));
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Vouchers of Rent' }));
    expect(await screen.findByRole('dialog', { name: 'Vouchers of Rent' })).toBeTruthy();
    expect(await screen.findByText('Landlord')).toBeTruthy();
    expect(get).toHaveBeenCalledWith('/reports/profit-loss/vouchers', { params: expect.objectContaining({ name: 'Rent' }) });
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it("shows Tally's message when it cannot answer", async () => {
    get.mockRejectedValue({ response: { data: { detail: 'Tally Prime is offline or unreachable' } } });
    show();
    expect((await screen.findByRole('alert')).textContent).toContain('offline');
  });

  it('refuses a backwards period without asking Tally', async () => {
    get.mockResolvedValue({ data: base() });
    show();
    await screen.findByText(/Matches Tally/);
    get.mockClear();
    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2030-01-01' } });
    expect(await screen.findByText(/From date must be on or before/)).toBeTruthy();
    expect(get).not.toHaveBeenCalled();
  });

  it('needs the Reports permission', () => {
    m.perms = false;
    show();
    expect(screen.getByText(/needs the Reports permission/)).toBeTruthy();
    expect(get).not.toHaveBeenCalled();
  });
});
