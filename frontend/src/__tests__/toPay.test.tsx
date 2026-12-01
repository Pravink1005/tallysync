import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

const bill = (i: number, over: Record<string, unknown> = {}) => ({
  id: `bill|S${i}|B-${i}`, kind: 'bill', party: `Supplier ${String(i).padStart(2, '0')}`, what: `Bill B-${i}`, ref: `B-${i}`, date: '2026-11-01',
  due_date: `2026-12-${String((i % 27) + 1).padStart(2, '0')}`, days_to_due: i, overdue_days: null, status: 'later', amount: 1000 + i * 10, pending: false,
  bill: { company: 'QA Co', vendor: `Supplier ${String(i).padStart(2, '0')}`, ref: `B-${i}`, date: '20261101', amount: 1000 + i * 10, original_amount: 1000 + i * 10, item: i === 7 ? 'Laptop stand' : 'Goods/Services', group: 'Fixed Assets', pending: false },
  ...over,
});
const ITEMS = [
  ...Array.from({ length: 30 }, (_, i) => bill(i + 1)),
  bill(31, { pending: true, bill: { ...bill(31).bill, pending: true } }),
  { id: 'tds|2026-10', kind: 'tds', party: 'Government', what: 'TDS deducted in Oct 2026', ref: '2026-10', date: '2026-10-01', due_date: '2026-11-07', days_to_due: -23, overdue_days: 23, status: 'late', amount: 150, pending: false, paid: false },
];
const REPORT = { company: 'QA Co', today: '2026-11-30', as_of: null, items: ITEMS, totals: { total: 40000, late: 150, week: 0, later: 39850, suppliers: 39850, government: 150, count: 32, late_count: 1 } };

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../components/Common/useCompanies', () => ({ useCompanies: () => ({ companies: ['QA Co'], company: 'QA Co', setCompany: () => {} }), useTallyOnline: () => true }));
vi.mock('../components/Attachments/BillAttachments', () => ({ BillAttachments: () => null }));
const asked: Array<Record<string, unknown>> = [];
vi.mock('../services/api', () => {
  const get = (_url: string, opts?: { params?: Record<string, unknown> }) => { asked.push(opts?.params ?? {}); return Promise.resolve({ data: REPORT }); };
  return { api: { get, put: vi.fn() }, default: { get, put: vi.fn(), delete: vi.fn() } };
});

import { ToPayPage } from '../pages/ToPayPage';

const mount = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToPayPage /></MemoryRouter>
  </QueryClientProvider>,
);

describe('What to Pay (it replaces Unpaid Bills)', () => {
  beforeEach(() => { try { localStorage.clear(); } catch { /* ok */ } });   // the chosen sort is remembered
  it('lists 25 at a time and each bill has Pay now, Edit and Delete; TDS rows have neither', async () => {
    mount();
    await screen.findByText('Supplier 01');
    expect(screen.getAllByRole('row').length).toBe(1 + 25 + 1);                     // header + 25 rows + total row
    expect(screen.getByText('Showing 1-25 of 32 items')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Edit bill B-1' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Delete bill B-1' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }));
    const pendingRow = screen.getByText('Supplier 31').closest('tr') as HTMLElement;
    expect(within(pendingRow).queryByRole('button', { name: /Edit bill/ })).toBeNull();     // saved offline: change it in Pending
    expect(within(pendingRow).getByText('Edit in Pending')).toBeTruthy();
    const tdsRow = screen.getByText('Government').closest('tr') as HTMLElement;
    expect(within(tdsRow).getByRole('button', { name: 'Mark as paid' })).toBeTruthy();
    expect(within(tdsRow).queryByRole('button', { name: /Edit bill|Delete bill|Pay now/ })).toBeNull();
  });

  it('has two views, Unpaid bills and Government TDS, and no mixed "Everything" list', async () => {
    mount();
    await screen.findByText('Supplier 01');
    expect(screen.queryByRole('button', { name: 'Everything' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Unpaid bills' }).getAttribute('aria-pressed')).toBe('true');        // opens on the unpaid bills
    expect(asked[0]).toMatchObject({ kind: 'suppliers' });
    expect(screen.getByText('Unpaid to suppliers')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Government TDS' }));
    await screen.findByText('TDS to pay the government');
    expect(asked[asked.length - 1]).toMatchObject({ kind: 'government' });
    expect(screen.getByText('Total TDS to pay')).toBeTruthy();
  });

  it('searches by supplier, bill number or item and sorts', async () => {
    mount();
    await screen.findByText('Supplier 01');
    fireEvent.change(screen.getByLabelText('Search'), { target: { value: 'laptop' } });
    expect(screen.getAllByRole('row').length).toBe(1 + 1 + 1);                      // header, the one bill, total
    expect(screen.getByText('Supplier 07')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Search'), { target: { value: 'nothing like this' } });
    expect(screen.getByText('Nothing matches "nothing like this".')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Search'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Sort'), { target: { value: 'amount_high' } });
    expect(screen.getAllByRole('row')[1].textContent).toContain('Supplier 31');     // the biggest amount first
  });

  it('Delete asks first, with a reason', async () => {
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Delete bill B-2' }));
    expect(screen.getByText('Permanently Delete Bill?')).toBeTruthy();
    expect(screen.getByText(/Bill #B-2/)).toBeTruthy();
    expect(screen.getByDisplayValue('Incorrect voucher entry')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByText('Permanently Delete Bill?')).toBeNull();
  });

  it('Edit opens the bill with its invoice number locked', async () => {
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit bill B-3' }));
    expect(screen.getByText('Edit Unpaid Bill #B-3')).toBeTruthy();
    expect((screen.getByDisplayValue('B-3') as HTMLInputElement).disabled).toBe(true);
    expect(screen.getByDisplayValue('1030')).toBeTruthy();
  });
});
