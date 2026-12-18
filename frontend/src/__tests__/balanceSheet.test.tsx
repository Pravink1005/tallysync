import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const m = vi.hoisted(() => ({ get: vi.fn(), dl: vi.fn(), err: vi.fn(), perms: true }));
vi.mock('../utils/download', () => ({ downloadFile: (...a: unknown[]) => m.dl(...a), downloadError: async (_e: unknown, f: string) => f }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ error: m.err, success: vi.fn() }) }));
vi.mock('../services/api', () => ({ api: { get: (...a: unknown[]) => m.get(...a) } }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => m.perms }) }));
vi.mock('../components/Common/useCompanies', () => ({
  useTallyOnline: () => true,
  useCompanies: () => ({ companies: ['Demo'], company: 'Demo', setCompany: () => {}, refresh: () => {} }),
}));

import { BalanceSheetPage, asOn, sides, type BalanceSheetReport } from '../pages/BalanceSheetPage';
import balancedJson from './fixtures/bs_balanced.json';        // real backend output for Demo: balances, all three checks green (see backend/tests/fixtures/pnl)
import unbalancedJson from './fixtures/bs_unbalanced.json';    // ... and for Pratice, whose Tally reply is short by 49,882.41
const balanced = () => structuredClone(balancedJson) as unknown as BalanceSheetReport;
const unbalanced = () => structuredClone(unbalancedJson) as unknown as BalanceSheetReport;

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><BalanceSheetPage /></QueryClientProvider>);

beforeEach(() => { m.get.mockReset(); m.dl.mockReset(); m.err.mockReset(); m.perms = true; });

describe('asOn (the quick dates)', () => {
  const day = (y: number, mo: number, d: number) => new Date(y, mo - 1, d);
  it('today is today', () => expect(asOn('today', day(2026, 12, 17))).toBe('2026-12-17'));
  it('FY end is the next 31 March (or this one before April)', () => {
    expect(asOn('fy', day(2026, 12, 17))).toBe('2027-03-31');
    expect(asOn('fy', day(2027, 2, 1))).toBe('2027-03-31');
    expect(asOn('fy', day(2026, 4, 1))).toBe('2027-03-31');
    expect(asOn('fy', day(2026, 3, 31))).toBe('2026-03-31');
  });
  it('last month end is the last day of last month', () => {
    expect(asOn('month', day(2026, 12, 17))).toBe('2026-11-30');
    expect(asOn('month', day(2027, 3, 1))).toBe('2027-02-28');
    expect(asOn('month', day(2027, 1, 5))).toBe('2026-12-31');
  });
  it('last quarter end is the latest 30 Jun / 30 Sep / 31 Dec / 31 Mar before today', () => {
    expect(asOn('quarter', day(2026, 12, 17))).toBe('2026-09-30');
    expect(asOn('quarter', day(2027, 1, 10))).toBe('2026-12-31');
    expect(asOn('quarter', day(2026, 5, 20))).toBe('2026-03-31');
    expect(asOn('quarter', day(2026, 6, 30))).toBe('2026-03-31');
    expect(asOn('quarter', day(2026, 7, 1))).toBe('2026-06-30');
  });
});

describe('sides (what is listed)', () => {
  it('hides nil groups and lines unless asked', () => {
    const r = balanced();
    expect(sides(r).liabilities.map((x) => x.label)).not.toContain('Capital Account');
    expect(sides(r, true).liabilities.map((x) => x.label)).toContain('Capital Account');
  });
  it('condensed keeps group rows and drops ledger lines', () => {
    const r = balanced();
    expect(sides(r).assets.some((x) => x.level === 1)).toBe(true);
    expect(sides(r, false, false).assets.every((x) => x.level === 0)).toBe(true);
  });
});

describe('Balance Sheet page', () => {
  it('shows both sides with equal totals and three green checks', async () => {
    m.get.mockResolvedValue({ data: balanced() });
    show();
    expect((await screen.findByTestId('total-liabilities')).textContent).toContain('2,79,534.56');
    expect(screen.getByTestId('total-assets').textContent).toContain('2,79,534.56');
    for (const k of ['sides', 'profit', 'groups']) expect(screen.getByTestId(`check-${k}`).dataset.ok).toBe('true');
    expect(screen.queryByTestId('bs-warning')).toBeNull();
    expect(screen.getByText('Sundry Creditors')).toBeTruthy();
    expect(screen.getByText('Profit & Loss A/c')).toBeTruthy();                // Demo made a loss: it is printed with the assets
  });

  it('turns red and says so when the sides do not add up', async () => {
    m.get.mockResolvedValue({ data: unbalanced() });
    show();
    expect((await screen.findByTestId('bs-warning')).textContent).toContain('Compare with Tally');
    expect(screen.getByTestId('check-sides').dataset.ok).toBe('false');
    expect(screen.getByTestId('check-sides').textContent).toContain('difference 49882.41');
    expect(screen.getByTestId('check-groups').dataset.ok).toBe('true');
  });

  it('shows a check that could not be made as open, not as passed', async () => {
    const r = balanced(); r.checks[1] = { ...r.checks[1], ok: null, detail: 'Not checked: the books began in an earlier year' };
    m.get.mockResolvedValue({ data: r });
    show();
    expect((await screen.findByTestId('check-profit')).dataset.ok).toBe('null');
    expect(screen.queryByTestId('bs-warning')).toBeNull();
  });

  it('asks Tally for the date chosen with a quick button', async () => {
    m.get.mockResolvedValue({ data: balanced() });
    show();
    await screen.findByTestId('total-assets');
    fireEvent.click(screen.getByRole('button', { name: 'FY end' }));
    await waitFor(() => expect(m.get).toHaveBeenCalledWith('/reports/balance-sheet', { params: { company: 'Demo', as_on: asOn('fy') } }));
    fireEvent.change(screen.getByLabelText('As on date'), { target: { value: '2026-09-30' } });
    await waitFor(() => expect(m.get).toHaveBeenCalledWith('/reports/balance-sheet', { params: { company: 'Demo', as_on: '2026-09-30' } }));
  });

  it('condensed hides the ledger lines', async () => {
    m.get.mockResolvedValue({ data: balanced() });
    show();
    await screen.findByTestId('total-assets');
    expect(screen.getByText('Goods/Services')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Condensed' }));
    expect(screen.queryByText('Goods/Services')).toBeNull();
    expect(screen.getByText('Fixed Assets')).toBeTruthy();
  });

  it('counts entries still waiting in Pending', async () => {
    m.get.mockResolvedValue({ data: { ...balanced(), pending_count: 2 } });
    show();
    expect((await screen.findByTestId('bs-pending')).textContent).toContain('2 entries are in Pending');
  });

  it('shows the server message when Tally cannot be read', async () => {
    m.get.mockRejectedValue({ response: { data: { detail: 'Tally Prime is offline' } } });
    show();
    expect((await screen.findByRole('alert')).textContent).toContain('Tally Prime is offline');
  });

  it('needs the Reports permission', () => {
    m.perms = false;
    show();
    expect(screen.getByText(/needs the Reports permission/)).toBeTruthy();
    expect(m.get).not.toHaveBeenCalled();
  });
});

describe('Opening difference', () => {
  it('shows the explained difference on its own in amber and keeps the checks green', async () => {
    const r = balanced();
    r.layout.liabilities.push({ key: 'L-opening-diff', label: 'Difference in Opening Balances', amount: 4988241 / 100, level: 0, drill: null, zero: false, tone: 'warn' });
    r.opening_difference = { amount: 49882.41, explained: true };
    r.warnings = ['Tally keeps a difference in opening balances of 49,882.41. Its export leaves the line out, so it is added here on its own.'];
    m.get.mockResolvedValue({ data: r });
    show();
    const row = await screen.findByText('Difference in Opening Balances');
    expect((row.closest('li') as HTMLElement).className).toContain('text-warn');
    expect(screen.queryByTestId('bs-warning')).toBeNull();
    expect(screen.getByText(/difference in opening balances of 49,882.41/)).toBeTruthy();
  });
});


describe('Downloads', () => {
  it('Excel and PDF ask for what is on screen: date, detail and zero switch', async () => {
    m.get.mockResolvedValue({ data: balanced() }); m.dl.mockResolvedValue(undefined);
    show();
    await screen.findByTestId('bs-sides-ok').catch(() => null);
    await waitFor(() => expect((screen.getByRole('button', { name: /Excel/ }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: 'Condensed' }));
    fireEvent.click(screen.getByRole('button', { name: /Excel/ }));
    await waitFor(() => expect(m.dl).toHaveBeenCalledTimes(1));
    expect(m.dl.mock.calls[0][0]).toBe('/reports/balance-sheet');
    expect(m.dl.mock.calls[0][1]).toMatchObject({ company: 'Demo', format: 'xlsx', detail: 'condensed', show_zero: false });
    fireEvent.click(screen.getByRole('button', { name: /PDF/ }));
    await waitFor(() => expect(m.dl).toHaveBeenCalledTimes(2));
    expect(m.dl.mock.calls[1][1]).toMatchObject({ format: 'pdf' });
  });
  it('a failed download says so', async () => {
    m.get.mockResolvedValue({ data: balanced() }); m.dl.mockRejectedValue(new Error('x'));
    show();
    await waitFor(() => expect((screen.getByRole('button', { name: /PDF/ }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: /PDF/ }));
    await waitFor(() => expect(m.err).toHaveBeenCalledWith('Download failed', 'Could not make the PDF.'));
  });
  it('the buttons wait until the report is there', () => {
    m.get.mockReturnValue(new Promise(() => {}));
    show();
    expect((screen.getByRole('button', { name: /Excel/ }) as HTMLButtonElement).disabled).toBe(true);
  });
});
