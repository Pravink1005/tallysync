import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const m = vi.hoisted(() => ({ get: vi.fn(), perms: true, dl: vi.fn(), err: vi.fn() }));
vi.mock('../utils/download', () => ({ downloadFile: (...a: unknown[]) => m.dl(...a), downloadError: async (_e: unknown, f: string) => f }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ error: m.err, success: vi.fn() }) }));
vi.mock('../services/api', () => ({ api: { get: (...a: unknown[]) => m.get(...a) } }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => m.perms }) }));
vi.mock('../components/Common/useCompanies', () => ({
  useTallyOnline: () => true,
  useCompanies: () => ({ companies: ['Pratice'], company: 'Pratice', setCompany: () => {}, refresh: () => {} }),
}));

import { TrialBalancePage, findLines, tbChecks, type TrialBalanceReport } from '../pages/TrialBalancePage';
import explainedJson from './fixtures/tb_explained.json';      // real backend output for Pratice: Tally's opening difference is explained
import fullJson from './fixtures/tb_full.json';             // real backend output, Pratice Oct-Dec: Opening | Transactions | Closing
import unbalancedJson from './fixtures/tb_unbalanced.json';    // ... and the same reply with nothing to explain the 49,882.41
const explained = () => structuredClone(explainedJson) as unknown as TrialBalanceReport;
const full = () => structuredClone(fullJson) as unknown as TrialBalanceReport;
const unbalanced = () => structuredClone(unbalancedJson) as unknown as TrialBalanceReport;
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TrialBalancePage /></QueryClientProvider>);

beforeEach(() => { m.get.mockReset(); m.dl.mockReset(); m.err.mockReset(); m.perms = true; localStorage.clear(); });
const pick = (menu: string, item: string | RegExp) => { fireEvent.click(screen.getByTestId(menu)); fireEvent.click(screen.getByRole('button', { name: item })); };

describe('tbChecks', () => {
  it('all green when explained; profit compared', () => {
    const c = tbChecks(explained());
    expect(c.map((x) => x.ok)).toEqual([true, true, true]);
    expect(c[0].detail).toContain('difference in opening balances');
  });
  it('red when Debit and Credit differ without an explanation', () => {
    expect(tbChecks(unbalanced())[0].ok).toBe(false);
  });
  it('profit is "not compared" (null), never passed, when it was not compared', () => {
    const r = explained(); r.checks.profit = { checked: false, implied: 0, pl_net: null, match: null, reason: 'Tally has valued stock.' };
    const p = tbChecks(r)[2];
    expect(p.ok).toBeNull(); expect(p.detail).toContain('Not compared');
  });
});

describe('Trial Balance page', () => {
  it('shows groups, equal totals, the opening difference on its own and green checks', async () => {
    m.get.mockResolvedValue({ data: explained() });
    show();
    await waitFor(() => expect(screen.getByTestId('total-debit')).toBeTruthy());
    expect(screen.getByTestId('total-debit').textContent).toBe(screen.getByTestId('total-credit').textContent);
    expect(screen.getByText('Difference in opening balances')).toBeTruthy();
    expect(screen.getByText('Indirect Expenses')).toBeTruthy();
    expect(['balanced', 'groups', 'profit'].map((k) => screen.getByTestId(`check-${k}`).getAttribute('data-ok'))).toEqual(['true', 'true', 'true']);
    expect(screen.queryByTestId('tb-warning')).toBeNull();
    expect(screen.getByTestId('checks-strip').dataset.state).toBe('ok');
    expect(screen.getByText('explained')).toBeTruthy();                                  // the opening difference is one amber row with a tag
    expect(screen.queryByText('Course Fees')).toBeNull();                                // groups start closed
    expect(m.get.mock.calls[0][0]).toBe('/reports/trial-balance');
  });
  it('an unexplained difference turns the page red with a warning', async () => {
    m.get.mockResolvedValue({ data: unbalanced() });
    show();
    await waitFor(() => expect(screen.getByTestId('tb-warning')).toBeTruthy());
    expect(screen.getByTestId('check-balanced').getAttribute('data-ok')).toBe('false');
    expect(screen.getByTestId('checks-strip').dataset.state).toBe('bad');
    expect((screen.getByLabelText('Checks') as HTMLElement).hidden).toBe(false);          // a failed check opens by itself
  });
  it('groups start closed; a click opens one; View opens all or closes all and remembers it', async () => {
    m.get.mockResolvedValue({ data: explained() });
    show();
    await waitFor(() => expect(screen.getByText('Sales Accounts')).toBeTruthy());
    expect(screen.queryByText('Course Fees')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Show Sales Accounts' }));
    expect(screen.getByText('Course Fees')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Hide Sales Accounts' }));
    expect(screen.queryByText('Course Fees')).toBeNull();
    pick('menu-view', /All open/);
    expect(screen.getByText('Course Fees')).toBeTruthy();
    expect(localStorage.getItem('tf_tb_lines')).toBe('open');
    pick('menu-view', /Closed/);
    expect(screen.queryByText('Course Fees')).toBeNull();
  });
  it('shows Find and the two totals beside it, with the totals red when they differ', async () => {
    m.get.mockResolvedValue({ data: unbalanced() });
    show();
    await waitFor(() => expect(screen.getByText('Debit total')).toBeTruthy());
    expect(screen.getByLabelText('Find a ledger')).toBeTruthy();
    expect(screen.getByText('Credit total')).toBeTruthy();
    expect(screen.queryByText('Total debit')).toBeNull();                                // the old four cards are gone
  });
  it('pending entries are counted', async () => {
    const r = explained(); r.pending_count = 2; m.get.mockResolvedValue({ data: r });
    show();
    await waitFor(() => expect(screen.getByTestId('tb-pending').textContent).toContain('2 entries'));
  });
  it('shows the reason when Tally cannot be read', async () => {
    m.get.mockRejectedValue({ response: { data: { detail: 'Tally Prime is offline.' } } });
    show();
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('offline'));
  });
  it('needs the Reports permission', () => {
    m.perms = false; show();
    expect(screen.getByText(/needs the Reports permission/)).toBeTruthy();
    expect(m.get).not.toHaveBeenCalled();
  });
});

describe('Full CA view', () => {
  it('asks for view=full and shows three Debit/Credit pairs that each balance', async () => {
    m.get.mockResolvedValue({ data: full() });
    show();
    await waitFor(() => expect(screen.getByTestId('total-debit')).toBeTruthy());
    pick('menu-view', /Full CA view/);
    await waitFor(() => expect(screen.getByTestId('full-total-0')).toBeTruthy());
    expect(m.get.mock.calls.at(-1)?.[1].params.view).toBe('full');
    expect(localStorage.getItem('tf_tb_view')).toBe('full');
    for (const [a, b] of [[0, 1], [2, 3], [4, 5]]) expect(screen.getByTestId(`full-total-${a}`).textContent).toBe(screen.getByTestId(`full-total-${b}`).textContent);
    expect(screen.getByText('Opening')).toBeTruthy(); expect(screen.getByText('Transactions')).toBeTruthy();
    expect(screen.getAllByText('Profit & Loss A/c').length).toBeGreaterThan(0);
  });
  it('adds the two extra checks, all green for the real data', async () => {
    const r = full();
    expect(tbChecks(r).map((c) => c.key)).toEqual(['balanced', 'groups', 'profit', 'movement', 'opening']);
    expect(tbChecks(r).filter((c) => c.ok === false)).toEqual([]);
  });
  it('a failed opening check is red and says why', () => {
    const r = full(); r.full!.checks.opening = { ok: false, nominal_not_nil: [], differs_from_tally: ['Current Assets'], against_tally: true };
    const c = tbChecks(r).find((x) => x.key === 'opening')!;
    expect(c.ok).toBe(false); expect(c.detail).toContain('Current Assets differs');
  });
  it('clicking a line shows its vouchers and the proof line', async () => {
    m.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/reports/trial-balance' ? full()
      : { vouchers: [{ date: '2026-10-05', type: 'Receipt', number: '7', party: 'Customer A', narration: '', amount: -1500 }] } }));
    show();
    await waitFor(() => expect(screen.getByTestId('total-debit')).toBeTruthy());
    pick('menu-view', /Full CA view/);
    fireEvent.click(await screen.findByRole('button', { name: 'Vouchers of Current Assets' }));
    await waitFor(() => expect(screen.getByText('Customer A')).toBeTruthy());
    expect(screen.getByTestId('proof').textContent).toMatch(/Closing ₹1,75,923.13 Dr/);
    expect(m.get.mock.calls.at(-1)?.[1].params.name).toBe('Current Assets');
    fireEvent.click(screen.getByRole('button', { name: 'Close vouchers' }));
    expect(screen.queryByTestId('proof')).toBeNull();
  });
  it('a line with thousands of vouchers draws them a page at a time; the proof does not change', async () => {
    const many = Array.from({ length: 1000 }, (_, i) => ({ date: '2026-10-05', type: 'Receipt', number: String(i + 1), party: `Customer ${i + 1}`, narration: '', amount: -10 }));
    m.get.mockImplementation((url: string) => Promise.resolve({ data: url === '/reports/trial-balance' ? full() : { vouchers: many } }));
    show();
    await waitFor(() => expect(screen.getByTestId('total-debit')).toBeTruthy());
    pick('menu-view', /Full CA view/);
    fireEvent.click(await screen.findByRole('button', { name: 'Vouchers of Current Assets' }));
    await screen.findByText('Customer 1');
    expect(screen.queryByText('Customer 301')).toBeNull();
    expect(screen.getByTestId('more-vouchers').textContent).toContain('Showing 300 of 1,000');
    fireEvent.click(screen.getByTestId('more-vouchers'));
    expect(await screen.findByText('Customer 600')).toBeTruthy();
    expect(screen.getByTestId('proof').textContent).toMatch(/Closing ₹1,75,923.13 Dr/);
  });
});

describe('Downloads', () => {
  it('Excel and PDF ask for what is on screen: the view, ledger lines and zero switch', async () => {
    m.get.mockResolvedValue({ data: full() }); m.dl.mockResolvedValue(undefined);
    show();
    await waitFor(() => expect(screen.getByTestId('total-debit')).toBeTruthy());
    pick('menu-view', /Full CA view/);
    await waitFor(() => expect(screen.getByTestId('full-total-0')).toBeTruthy());
    fireEvent.click(screen.getByTestId('menu-download'));
    fireEvent.click(screen.getByLabelText('Include ledger lines'));
    fireEvent.click(screen.getByRole('button', { name: /Excel/ }));
    await waitFor(() => expect(m.dl).toHaveBeenCalledTimes(1));
    expect(m.dl.mock.calls[0][0]).toBe('/reports/trial-balance');
    expect(m.dl.mock.calls[0][1]).toMatchObject({ company: 'Pratice', format: 'xlsx', view: 'full', detail: 'condensed', show_zero: false });
    pick('menu-download', /PDF/);
    await waitFor(() => expect(m.dl).toHaveBeenCalledTimes(2));
    expect(m.dl.mock.calls[1][1]).toMatchObject({ format: 'pdf', view: 'full' });
  });
  it('a failed download says so', async () => {
    m.get.mockResolvedValue({ data: explained() }); m.dl.mockRejectedValue(new Error('x'));
    show();
    await waitFor(() => expect(screen.getByTestId('total-debit')).toBeTruthy());
    pick('menu-download', /PDF/);
    await waitFor(() => expect(m.err).toHaveBeenCalledWith('Download failed', 'Could not make the PDF.'));
  });
  it('the Download menu waits until the report is there', () => {
    m.get.mockReturnValue(new Promise(() => {}));
    show();
    expect((screen.getByTestId('menu-download') as HTMLButtonElement).disabled).toBe(true);
  });
});

describe('Find a ledger by name', () => {
  const g = [{ name: 'Indirect Expenses', children: [{ name: 'Rent' }, { name: 'Office rent' }, { name: 'Bank Charges' }] },
             { name: 'Sales Accounts', children: [{ name: 'Course Fees' }] }];
  it('keeps a group with only its matching lines; a matching group keeps all its lines', () => {
    expect(findLines(g, 'rent').map((x) => [x.name, x.children.map((c) => c.name)])).toEqual([['Indirect Expenses', ['Rent', 'Office rent']]]);
    expect(findLines(g, 'sales')[0].children).toHaveLength(1);
    expect(findLines(g, 'INDIRECT')[0].children).toHaveLength(3);
  });
  it('ignores case and spaces around, and an empty search shows everything', () => {
    expect(findLines(g, '  BANK  ')).toHaveLength(1);
    expect(findLines(g, '   ')).toBe(g);
    expect(findLines(g, 'zzz')).toEqual([]);
  });
  it('filters the screen in both views and says when nothing matches', async () => {
    m.get.mockResolvedValue({ data: full() });
    show();
    await waitFor(() => expect(screen.getByText('Sales Accounts')).toBeTruthy());
    fireEvent.change(screen.getByLabelText('Find a ledger'), { target: { value: 'rent' } });     // a search opens the groups that hold a match
    expect(screen.getByText('Rent')).toBeTruthy();
    expect(screen.queryByText('Course Fees')).toBeNull();
    expect(screen.getByTestId('tb-found').textContent).toContain('Showing only the matches');
    expect(screen.getByTestId('total-debit')).toBeTruthy();                                    // totals stay for the whole report
    pick('menu-view', /Full CA view/);
    await waitFor(() => expect(screen.getByTestId('full-total-0')).toBeTruthy());
    expect(screen.queryByText('Course Fees')).toBeNull();
    fireEvent.change(screen.getByLabelText('Find a ledger'), { target: { value: 'nothing like this' } });
    expect(screen.getByTestId('tb-found').textContent).toContain('Nothing named "nothing like this"');
    fireEvent.change(screen.getByLabelText('Find a ledger'), { target: { value: '' } });
    expect(screen.getByText('Sales Accounts')).toBeTruthy();
  });
  it('can find the opening-difference line', async () => {
    m.get.mockResolvedValue({ data: explained() });
    show();
    await waitFor(() => expect(screen.getByText('Difference in opening balances')).toBeTruthy());
    fireEvent.change(screen.getByLabelText('Find a ledger'), { target: { value: 'opening' } });
    expect(screen.getByText('Difference in opening balances')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Find a ledger'), { target: { value: 'rent' } });
    expect(screen.queryByText('Difference in opening balances')).toBeNull();
  });
});
