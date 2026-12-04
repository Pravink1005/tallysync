import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../components/Common/useCompanies', () => ({ useCompanies: () => ({ companies: ['QA Co'], company: 'QA Co', setCompany: () => {} }), useTallyOnline: () => true }));
const { inv } = vi.hoisted(() => ({ inv: (ref: string, customer: string, date: string, due: string, original: number, paid: number, over: Record<string, unknown> = {}) => ({
  company: 'QA Co', customer, ref, date, due_date: due, original_amount: original, paid_amount: paid, amount: original - paid, voucher_no: ref,
  overdue_days: null, days_to_due: 20, ...over,
}) }));
vi.mock('../services/api', () => {
  const items = [
    inv('A-1', 'Meena Traders', '2026-10-05', '2026-11-04', 10000, 4000, { overdue_days: 30, days_to_due: null }),
    inv('A-2', 'Meena Traders', '2026-11-10', '2026-12-10', 5000, 0),
    inv('A-3', 'Asha Stores', '2026-11-20', '2026-12-05', 2000, 0, { days_to_due: 2 }),
  ];
  const api = { get: vi.fn(() => Promise.resolve({ data: { items, count: 3, total: 13000, late_total: 6000, late_count: 1 } })), post: vi.fn(), put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { UnpaidInvoicesPage } from '../pages/UnpaidInvoicesPage';

const card = (label: string) => within(screen.getByTestId('kpis')).getByText(label).closest('.rounded-xl') as HTMLElement;

describe('What to Collect', () => {
  it('shows total invoiced, received and to collect, and the calendar narrows them', async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><UnpaidInvoicesPage /></MemoryRouter></QueryClientProvider>);
    await screen.findByTestId('kpis');
    expect(card('Total invoiced').textContent).toContain('₹17,000.00');
    expect(card('Total invoiced').textContent).toContain('3 invoices · 2 customers');
    expect(card('Received so far').textContent).toContain('₹4,000.00');
    expect(card('To collect').textContent).toContain('₹13,000.00');
    expect(card('Late').textContent).toContain('₹6,000.00');
    expect(card('Due this week').textContent).toContain('₹2,000.00');

    // one calendar: open it, go to November 2026, click the 1st and then the 30th
    fireEvent.click(screen.getByRole('button', { name: /^Dates:/ }));
    const cal = screen.getByRole('dialog', { name: 'Choose the dates' });
    const names = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
    for (let i = 0; i < 60 && !within(cal).queryByText('November 2026'); i++) {
      const [mn, yr] = within(cal).getByText(/^[A-Z][a-z]+ \d{4}$/).textContent!.split(' ');
      const later = +yr * 12 + names.indexOf(mn) > 2026 * 12 + 10;
      fireEvent.click(within(cal).getByRole('button', { name: later ? 'Previous month' : 'Next month' }));
    }
    fireEvent.click(within(cal).getByRole('button', { name: '01-11-2026' }));
    expect(within(cal).getByText(/now click the last day/)).toBeTruthy();
    fireEvent.click(within(cal).getByRole('button', { name: '30-11-2026' }));          // November invoices only
    expect(screen.queryByRole('dialog', { name: 'Choose the dates' })).toBeNull();
    expect(screen.getByRole('button', { name: /^Dates:/ }).textContent).toContain('01-11-2026 to 30-11-2026');
    await waitFor(() => expect(card('Total invoiced').textContent).toContain('₹7,000.00'));
    expect(card('To collect').textContent).toContain('2 invoices still open');
    expect(screen.queryByText('A-1')).toBeNull();

    fireEvent.change(screen.getByLabelText('Date of'), { target: { value: 'due_date' } });        // due in November: A-1
    await waitFor(() => expect(card('To collect').textContent).toContain('₹6,000.00'));
    expect(screen.getByText('A-1')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Clear the dates' }));
    await waitFor(() => expect(card('To collect').textContent).toContain('₹13,000.00'));

    // a quick period inside the same calendar
    fireEvent.click(screen.getByRole('button', { name: /^Dates:/ }));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'This tax year' }));
    expect(screen.getByRole('button', { name: /^Dates:/ }).textContent).toMatch(/01-04-\d{4} to 31-03-\d{4}/);
  });
});
