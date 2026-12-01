import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { pageOf } from '../components/Common/Pager';

const SUPPLIERS = Array.from({ length: 60 }, (_, i) => ({
  vendor: `Supplier ${String(i + 1).padStart(2, '0')}`, bills_count: 1, bills_amount: 1000 + i, paid_on_bills: 0, balance_on_bills: 1000 + i, unpaid_count: 1, late_amount: 0, late_count: 0,
}));
const BILLS = SUPPLIERS.map((s, i) => ({
  vendor: s.vendor, date: '2026-11-01', bill_ref: `B-${i + 1}`, vch_type: 'Journal', vch_no: String(i + 1), item: i === 41 ? 'Laptop stand' : 'Goods', amount: s.bills_amount, paid: 0, balance: s.bills_amount,
  status: 'UNPAID', status_label: 'Not paid', payments: [], due_date: '2026-12-01', overdue_days: null,
}));
const REPORT = {
  company: 'QA Co', date_from: '2026-11-01', date_to: '2026-11-30', as_of: 'now', suppliers: SUPPLIERS, bills: BILLS, advances: [], pending: [],
  totals: { bills_count: 60, bills_amount: 61770, paid_on_bills: 0, balance_on_bills: 61770, unpaid_count: 60, late_amount: 0, late_count: 0, advances: 0 },
};

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ selectedCompany: 'QA Co', setSelectedCompany: () => {} }) }));
vi.mock('../services/api', () => {
  const get = (url: string) => Promise.resolve({ data: url.includes('/reports/bills-payments') ? REPORT : url === '/companies' ? ['QA Co'] : { vendors: SUPPLIERS.map((s) => s.vendor), items: [], banks: [], cash_ledgers: [] } });
  return { api: { get }, default: { get } };
});

import { ReportsPage } from '../pages/ReportsPage';

const mount = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ReportsPage /></MemoryRouter>
  </QueryClientProvider>,
);

describe('pageOf', () => {
  it('cuts a page and keeps the page number inside its range', () => {
    const rows = Array.from({ length: 60 }, (_, i) => i);
    expect(pageOf(rows, 1, 25)).toMatchObject({ page: 1, pages: 3, from: 1, to: 25 });
    expect(pageOf(rows, 3, 25)).toMatchObject({ page: 3, from: 51, to: 60 });
    expect(pageOf(rows, 99, 25).page).toBe(3);
    expect(pageOf([], 1, 25)).toMatchObject({ page: 1, pages: 1, from: 0, to: 0 });
  });
});

describe('Bills & Payments report: long lists', () => {
  it('shows 25 rows at a time with a search box and page buttons for each list', async () => {
    mount();
    const sup = (await screen.findByText(/^By supplier/)).closest('section') as HTMLElement;
    expect(within(sup).getAllByRole('row').length).toBe(1 + 25);                          // header + 25 suppliers
    expect(within(sup).getByText('Showing 1-25 of 60 suppliers')).toBeTruthy();
    fireEvent.click(within(sup).getByRole('button', { name: 'Next page' }));
    expect(within(sup).getByText('Showing 26-50 of 60 suppliers')).toBeTruthy();
    expect(within(sup).getByText('Supplier 26')).toBeTruthy();
    fireEvent.change(within(sup).getByLabelText('Rows per page'), { target: { value: '100' } });
    expect(within(sup).getAllByRole('row').length).toBe(1 + 60);
    const bills = screen.getByText(/^Bills \(/).closest('section') as HTMLElement;
    expect(within(bills).getAllByRole('row').length).toBe(1 + 25);
    expect(within(bills).getByText('Showing 1-25 of 60 bills')).toBeTruthy();
  });

  it('searches suppliers by name and bills by supplier, bill number or item, and goes back to page 1', async () => {
    mount();
    const sup = (await screen.findByText(/^By supplier/)).closest('section') as HTMLElement;
    fireEvent.click(within(sup).getByRole('button', { name: 'Next page' }));
    fireEvent.change(within(sup).getByLabelText('Search suppliers'), { target: { value: 'supplier 07' } });
    expect(within(sup).getAllByRole('row').length).toBe(1 + 1);
    expect(within(sup).getByText(/By supplier \(1 of 60\)/)).toBeTruthy();
    const bills = screen.getByText(/^Bills \(/).closest('section') as HTMLElement;
    fireEvent.change(within(bills).getByLabelText('Search bills'), { target: { value: 'laptop' } });
    await waitFor(() => expect(within(bills).getAllByRole('row').length).toBe(1 + 1));
    expect(within(bills).getByText('B-42')).toBeTruthy();
    fireEvent.change(within(bills).getByLabelText('Search bills'), { target: { value: 'no such thing' } });
    expect(within(bills).getByText('No bill matches "no such thing".')).toBeTruthy();
    // the money totals at the top are for everything, whatever is searched
    expect(screen.getByText('60 bills from 01-11-2026 to 30-11-2026')).toBeTruthy();
  });

  it('sorts by a column header', async () => {
    mount();
    const sup = (await screen.findByText(/^By supplier/)).closest('section') as HTMLElement;
    fireEvent.click(within(sup).getByRole('button', { name: /Still to pay/ }));
    expect(within(sup).getAllByRole('row')[1].textContent).toContain('Supplier 01');          // low to high
    fireEvent.click(within(sup).getByRole('button', { name: /Still to pay/ }));
    expect(within(sup).getAllByRole('row')[1].textContent).toContain('Supplier 60');          // high to low
  });
});
