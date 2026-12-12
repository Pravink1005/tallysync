import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../components/Common/useCompanies', () => ({ useCompanies: () => ({ companies: ['QA Co'], company: 'QA Co', setCompany: () => {} }) }));
vi.mock('../components/Common/NewCompanyButton', () => ({ NewCompanyButton: () => null }));
vi.mock('../components/Common/CompanyOptions', () => ({ CompanyOptions: () => null }));
vi.mock('../components/Attachments/attachments', async (orig) => ({ ...(await orig<object>()), uploadFiles: vi.fn(), useRefreshAttachments: () => () => {} }));
vi.mock('../services/api', () => {
  const get = vi.fn((url: string) => Promise.resolve({ data: url === '/pending'
    ? [{ id: 'p1', kind: 'invoice', payload: { company: 'QA Co', customer: 'Meena Traders', invoice_no: 'INV/9', invoice_date: '2026-12-01', gst_kind: 'intra',
      lines: [{ ledger: 'Hall Rental', group: 'Indirect Incomes', description: 'Hall', amount: 1000, gst_rate: 18, gst_amount: 180 }] } }]
    : { next_invoice_no: 'INV/1', customers: ['Meena Traders'], customer_groups: ['Sundry Debtors'], income_ledgers: ['Sales'],
      all_groups: ['Sales Accounts', 'Direct Incomes', 'Indirect Incomes', 'Fixed Assets'],
      ledger_groups: { Sales: 'Sales Accounts' }, group_of_customer: { 'Meena Traders': 'Sundry Debtors' }, gst_rates: [5, 12, 18, 28], credit_days: { default: 30, suppliers: {} } } }));
  const post = vi.fn(() => Promise.resolve({ data: { invoice_no: 'INV/1', customer: 'Meena Traders', total: 1180 } }));
  const api = { get, post, put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { AddInvoicePage } from '../pages/AddInvoicePage';
import { api } from '../services/api';

describe('Add Invoice', () => {
  it('GST included: the total stays what was typed, the preview shows ledgers with groups, and the exact GST is sent', async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><AddInvoicePage /></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect((screen.getByLabelText('Sales / income ledger') as HTMLInputElement).value).toBe('Sales'));
    fireEvent.change(screen.getByRole('textbox', { name: 'Customer' }), { target: { value: 'Meena Traders' } });
    fireEvent.change(document.querySelector('input[id^="inv-amount"]')!, { target: { value: '1180' } });
    fireEvent.change(screen.getByLabelText('GST'), { target: { value: '18' } });
    expect(screen.getByTestId('invoice-total').textContent).toContain('1,392.40');       // extra: GST on top
    fireEvent.click(screen.getByRole('radio', { name: 'GST is included' }));
    expect(screen.getByTestId('invoice-total').textContent).toContain('1,180.00');
    const entries = screen.getByTestId('invoice-entries').textContent;
    expect(entries).toContain('Sales Accounts');
    expect(entries).toContain('Sundry Debtors');
    expect(entries).toContain('Duties & Taxes');
    fireEvent.click(screen.getByRole('radio', { name: 'Other state: IGST' }));
    fireEvent.click(screen.getByRole('button', { name: /Save invoice/ }));
    await waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({
      customer: 'Meena Traders', gst_kind: 'inter', attachment_ids: [],
      lines: [{ ledger: 'Sales', group: 'Sales Accounts', amount: 1000, gst_rate: 18, gst_amount: 180 }],
    });
  });

  it('refuses a non-income existing Tally group upfront before calling the server', async () => {
    vi.mocked(api.post).mockClear();
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><AddInvoicePage /></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect((screen.getByLabelText('Sales / income ledger') as HTMLInputElement).value).toBe('Sales'));
    fireEvent.change(screen.getByRole('textbox', { name: 'Customer' }), { target: { value: 'Meena Traders' } });
    fireEvent.change(screen.getByLabelText('Sales / income ledger'), { target: { value: 'New Hardware Sale' } });
    fireEvent.change(screen.getByLabelText('Tally group *'), { target: { value: 'Fixed Assets' } });
    expect(screen.getByText(/exists in Tally as a non-income group/)).toBeTruthy();
    expect(screen.queryByText(/New group: made inside Sales Accounts/)).toBeNull();
    fireEvent.change(document.querySelector('input[id^="inv-amount"]')!, { target: { value: '500' } });
    fireEvent.click(screen.getByRole('button', { name: /Save invoice/ }));
    expect(screen.getByRole('alert').textContent).toContain("'Fixed Assets' is not an income group in Tally");
    expect(api.post).not.toHaveBeenCalled();
  });

  it('editing a Pending invoice keeps its saved Tally group and GST-included total', async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={['/add-invoice?pending=p1&company=QA+Co']}><AddInvoicePage /></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect((screen.getByLabelText('Sales / income ledger') as HTMLInputElement).value).toBe('Hall Rental'));
    expect((screen.getByLabelText('Tally group *') as HTMLInputElement).value).toBe('Indirect Incomes');
    expect((screen.getByRole('radio', { name: 'GST is included' }) as HTMLButtonElement).getAttribute('aria-checked')).toBe('true');
    expect(screen.getByTestId('invoice-total').textContent).toContain('1,180.00');
  });
});
