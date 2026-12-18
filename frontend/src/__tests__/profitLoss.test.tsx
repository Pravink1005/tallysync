import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const m = vi.hoisted(() => ({ get: vi.fn(), perms: true }));
const get = m.get;
vi.mock('../services/api', () => ({ api: { get: (...a: unknown[]) => m.get(...a) } }));
const dl = vi.hoisted(() => ({ downloadFile: vi.fn((..._a: unknown[]) => Promise.resolve()), error: vi.fn() }));
vi.mock('../utils/download', () => ({ downloadFile: dl.downloadFile, downloadError: async (_e: unknown, f: string) => f }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ error: dl.error, success: vi.fn() }) }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => m.perms }) }));
vi.mock('../components/Common/useCompanies', () => ({
  useTallyOnline: () => true,
  useCompanies: () => ({ companies: ['Pratice'], company: 'Pratice', setCompany: () => {}, refresh: () => {} }),
}));

import { ProfitLossPage, period, tFormat, type ProfitLossReport } from '../pages/ProfitLossPage';

import profitJson from './fixtures/pnl_profit.json';          // real backend output for a profit-and-loss company (see backend/tests/fixtures/pnl)
import grossLossJson from './fixtures/pnl_gross_loss.json';    // ... and for one with a gross loss and a Cost of Sales group
const profit = () => structuredClone(profitJson) as unknown as ProfitLossReport;
const grossLoss = () => structuredClone(grossLossJson) as unknown as ProfitLossReport;
const base = (over: Partial<ProfitLossReport> = {}): ProfitLossReport => ({ ...profit(), ...over });

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ProfitLossPage /></QueryClientProvider>);

describe('tFormat (the columns, from the server rows)', () => {
  const sum = (rows: { amount: number; level: number; tone?: string }[]) => rows.filter((x) => x.level === 0 && x.tone !== 'total').reduce((a, x) => a + x.amount, 0);
  it('profit: Gross Profit c/o on the debit side, Nett Loss on the credit side, both sides add to the same total', () => {
    const r = profit(), t = tFormat(r);
    expect(t.tradingDr.at(-1)).toMatchObject({ label: 'Gross Profit c/o', amount: 340447.56 });
    expect(t.plCr.at(-1)).toMatchObject({ label: 'Nett Loss', amount: 392790.01 });
    expect(t.plCr[0]).toMatchObject({ label: 'Gross Profit b/f' });
    expect(sum(t.tradingDr)).toBeCloseTo(r.trading.debit_total, 2); expect(sum(t.tradingCr)).toBeCloseTo(r.trading.credit_total, 2);
    expect(sum(t.plDr)).toBeCloseTo(r.profit_loss.debit_total, 2); expect(sum(t.plCr)).toBeCloseTo(r.profit_loss.credit_total, 2);
  });
  it('gross loss: Gross Loss c/o on the credit side and Gross Loss b/f on the debit side of the P&L', () => {
    const r = grossLoss(), t = tFormat(r);
    expect(t.tradingCr.at(-1)).toMatchObject({ label: 'Gross Loss c/o', amount: 114000, tone: 'bad' });
    expect(t.plDr[0]).toMatchObject({ label: 'Gross Loss b/f', amount: 114000 });
    expect(sum(t.tradingDr)).toBeCloseTo(r.trading.debit_total, 2); expect(sum(t.tradingCr)).toBeCloseTo(r.trading.credit_total, 2);
    expect(sum(t.plDr)).toBeCloseTo(r.profit_loss.debit_total, 2); expect(sum(t.plCr)).toBeCloseTo(r.profit_loss.credit_total, 2);
  });
  it('hides nil lines unless asked, and empty groups with them', () => {
    const r = profit();
    r.layout.t.trading_cr.push({ key: 'z', label: 'Zero Fees', amount: 0, level: 1, zero: true });
    expect(tFormat(r).tradingCr.map((x) => x.label)).not.toContain('Zero Fees');
    expect(tFormat(r, true).tradingCr.map((x) => x.label)).toContain('Zero Fees');
    expect(tFormat(r).tradingDr.map((x) => x.label)).not.toContain('Purchase Accounts');
  });
  it('condensed keeps group totals and drops the ledger lines', () => {
    const r = profit();
    expect(tFormat(r).plDr.map((x) => x.label)).toContain('Salaries and Fees Paid');
    const c = tFormat(r, false, false);
    expect(c.plDr.map((x) => x.label)).toEqual(['Indirect Expenses']);
    expect(c.plDr[0].amount).toBe(733238.43);
    expect(c.tradingCr.map((x) => x.label)).toEqual(['Sales Accounts', 'Gross Profit c/o'].filter((l) => l === 'Sales Accounts'));
  });
  it('vertical: income, cost, gross, then the rest down to the nett result', () => {
    const v = tFormat(grossLoss()).vertical.filter((x) => x.level === 0).map((x) => x.label);
    expect(v).toEqual(['Sales Accounts', 'Total income (trading)', 'Purchase Accounts', 'Direct Expenses', 'Total cost (trading)', 'Gross Loss', 'Indirect Expenses', 'Nett Loss']);
    const g = tFormat(grossLoss()).vertical;
    expect(g.find((x) => x.label === 'Gross Loss')).toMatchObject({ amount: 114000, tone: 'bad' });
    expect(g.at(-1)).toMatchObject({ label: 'Nett Loss', amount: 312500 });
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

const pickItem = (menu: string, item: string | RegExp) => { fireEvent.click(screen.getByTestId(menu)); fireEvent.click(screen.getByRole('button', { name: item })); };

describe('Profit & Loss page', () => {
  beforeEach(() => { get.mockReset(); m.perms = true; dl.downloadFile.mockClear(); dl.error.mockClear(); localStorage.clear(); });

  it('shows the cards, both accounts, and that it matches Tally', async () => {
    get.mockResolvedValue({ data: base() });
    show();
    expect((await screen.findByTestId('checks-strip')).textContent).toContain("agrees with Tally's Balance Sheet");
    expect(screen.getByTestId('checks-strip').dataset.state).toBe('ok');
    expect(screen.getByText('Nett loss')).toBeTruthy();
    expect(screen.getAllByText('Revenue').length + screen.getAllByText('Expenses').length).toBe(2);     // three cards now: Revenue, Expenses, Nett loss
    expect(screen.queryByText('Gross profit')).toBeNull();
    expect(screen.getByText('Sales Accounts')).toBeTruthy();                       // groups start closed
    expect(screen.queryByText('Course Fees')).toBeNull();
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
    expect((await screen.findByTestId('pl-warning')).textContent).toContain('1 check needs attention');
    expect(screen.getByTestId('check-tally').dataset.ok).toBe('false');
    expect(screen.getByTestId('checks-strip').textContent).toContain("Compare with Tally's Profit & Loss");
    expect(screen.getByText('Check this')).toBeTruthy();
  });

  it('clicking a ledger opens its vouchers', async () => {
    get.mockImplementation((url: string) => Promise.resolve({ data: url.endsWith('/vouchers')
      ? { vouchers: [{ date: '2026-05-02', type: 'Payment', number: '7', party: 'Landlord', ref: '', narration: '', amount: -24000 }], total: -24000, ledgers: 1 }
      : base() }));
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'Show Indirect Expenses' }));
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
    await screen.findByTestId('checks-strip');
    get.mockClear();
    fireEvent.click(screen.getByTestId('menu-period'));
    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2030-01-01' } });
    expect(await screen.findByText(/From date must be on or before/)).toBeTruthy();
    expect(get).not.toHaveBeenCalled();
  });

  it('Vertical shows one column; T-Format brings the two accounts back; the choice is remembered', async () => {
    get.mockResolvedValue({ data: grossLoss() });
    const view = show();
    await screen.findByText('Trading Account');
    pickItem('menu-view', /One column/);
    expect(screen.queryByText('Trading Account')).toBeNull();
    expect(screen.getByText('Total cost (trading)')).toBeTruthy();
    expect(screen.getByText('Gross Loss')).toBeTruthy();
    expect(localStorage.getItem('tf_pl_view')).toBe('vertical');
    view.unmount();
    show();                                                              // reopened: still vertical
    await screen.findByText('Total cost (trading)');
    pickItem('menu-view', /T-format/);
    expect(await screen.findByText('Trading Account')).toBeTruthy();
  });

  it('groups start closed; a click opens one; View opens all or closes all and remembers it', async () => {
    get.mockResolvedValue({ data: profit() });
    show();
    expect(await screen.findByText('Indirect Expenses')).toBeTruthy();
    expect(screen.queryByText('Salaries and Fees Paid')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Show Indirect Expenses' }));
    expect(screen.getByText('Salaries and Fees Paid')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Hide Indirect Expenses' }));
    expect(screen.queryByText('Salaries and Fees Paid')).toBeNull();
    pickItem('menu-view', /All open/);
    expect(screen.getByText('Salaries and Fees Paid')).toBeTruthy();
    expect(localStorage.getItem('tf_pl_lines')).toBe('open');
    pickItem('menu-view', /Closed/);
    expect(screen.queryByText('Salaries and Fees Paid')).toBeNull();
    expect(localStorage.getItem('tf_pl_lines')).toBe('closed');
  });

  it('Excel and PDF ask for the same period and layout that is on screen', async () => {
    get.mockResolvedValue({ data: profit() });
    show();
    await screen.findByText('Trading Account');
    pickItem('menu-view', /One column/);
    fireEvent.click(screen.getByTestId('menu-view')); fireEvent.click(screen.getByLabelText(/₹0/));
    fireEvent.click(screen.getByTestId('menu-download'));
    fireEvent.click(screen.getByLabelText('Include ledger lines'));
    fireEvent.click(screen.getByRole('button', { name: /Excel/ }));
    await waitFor(() => expect(dl.downloadFile).toHaveBeenCalledTimes(1));
    expect(dl.downloadFile.mock.calls[0]).toMatchObject(['/reports/profit-loss', { company: 'Pratice', format: 'xlsx', view: 'vertical', detail: 'condensed', show_zero: true }, 'Profit_Loss.xlsx']);
    pickItem('menu-download', /PDF/);
    await waitFor(() => expect(dl.downloadFile).toHaveBeenCalledTimes(2));
    expect(dl.downloadFile.mock.calls[1][1]).toMatchObject({ format: 'pdf', view: 'vertical' });
  });

  it('the Period menu offers the presets and custom dates, and shows the choice', async () => {
    get.mockResolvedValue({ data: base() });
    show();
    await screen.findByTestId('checks-strip');
    expect(screen.getByTestId('menu-period').textContent).toContain('This FY');
    pickItem('menu-period', 'This month');
    expect(screen.getByTestId('menu-period').textContent).toContain('This month');
    fireEvent.click(screen.getByTestId('menu-period'));
    fireEvent.change(screen.getByLabelText('To'), { target: { value: '2026-12-30' } });
    expect(screen.getByTestId('menu-period').textContent).toMatch(/\d\d-\d\d-\d{4} – 30-12-2026/);
  });

  it('a menu closes on Escape and when the user clicks elsewhere', async () => {
    get.mockResolvedValue({ data: base() });
    show();
    await screen.findByTestId('checks-strip');
    fireEvent.click(screen.getByTestId('menu-view'));
    expect(screen.getByRole('button', { name: /Closed/ })).toBeTruthy();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('button', { name: /Closed/ })).toBeNull();
    fireEvent.click(screen.getByTestId('menu-view'));
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole('button', { name: /Closed/ })).toBeNull();
  });

  it('tells the user when a download fails', async () => {
    get.mockResolvedValue({ data: profit() });
    dl.downloadFile.mockRejectedValueOnce(new Error('x'));
    show();
    await screen.findByText('Trading Account');
    pickItem('menu-download', /Excel/);
    await waitFor(() => expect(dl.error).toHaveBeenCalledWith('Download failed', 'Could not make the Excel file.'));
  });

  it('needs the Reports permission', () => {
    m.perms = false;
    show();
    expect(screen.getByText(/needs the Reports permission/)).toBeTruthy();
    expect(get).not.toHaveBeenCalled();
  });
});
