import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

// Receive Payment opened from bank reconciliation: the amount the bank received stays when an invoice is picked
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ user: { role: 'admin' } }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn(), addToast: vi.fn() }) }));
vi.mock('../components/Common/useCompanies', () => ({ useCompanies: () => ({ companies: ['QA Co'], company: 'QA Co', setCompany: () => {} }), useTallyOnline: () => true }));
vi.mock('../components/Attachments/attachments', async (orig) => ({ ...(await orig<object>()), uploadFiles: vi.fn(), useRefreshAttachments: () => () => {} }));
vi.mock('../services/api', () => {
  const inv = { company: 'QA Co', customer: 'Meena Traders', ref: 'INV-7', date: '2026-11-02', amount: 25100, original_amount: 25100, paid_amount: 0,
    voucher_no: '7', due_date: '2026-12-02', overdue_days: null, days_to_due: 10 };
  const get = (url: string) => Promise.resolve({
    data: url === '/masters' ? { company: 'QA Co', customers: ['Meena Traders'], bank_ledgers: ['Canara Bank', 'Axis Bank'], vendors: [], items: [] }
      : url === '/customers/unpaid' ? { items: [inv] }
        : url === '/customers/receipt-rules' ? { writeoff_limit: 0, cash_limit: 0 } : {},
  });
  const api = { get, post: vi.fn(), put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { ReceivePaymentPage } from '../pages/ReceivePaymentPage';
import { api } from '../services/api';

describe('Receive Payment from a bank line', () => {
  it('keeps the bank amount, bank and UTR when the customer and invoice are picked', async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/receive-payment?company=QA+Co&amount=24600&utr=ICIN4263&bank=Axis+Bank']}><ReceivePaymentPage /></MemoryRouter>
    </QueryClientProvider>);
    const amount = await screen.findByLabelText('Amount received (₹)') as HTMLInputElement;
    expect(amount.value).toBe('24600');
    fireEvent.focus(screen.getByLabelText('Customer'));
    fireEvent.click(await screen.findByText('Meena Traders'));
    const inv = (await screen.findByText('INV-7')).closest('label')!.querySelector('input') as HTMLInputElement;   // Rs. 25,100
    fireEvent.click(inv);
    await waitFor(() => expect(inv.checked).toBe(true));
    expect((screen.getByLabelText('Amount received (₹)') as HTMLInputElement).value).toBe('24600');   // a part payment / fee cut: not replaced
    expect((screen.getByLabelText('Into bank account') as HTMLSelectElement).value).toBe('Axis Bank');
    expect(screen.getByDisplayValue('ICIN4263')).toBeTruthy();
  });
  it('opens on the day the bank received the money and in the way it came (UPI / NEFT / cheque)', async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/receive-payment?company=QA+Co&amount=6000&utr=300498026086&bank=Axis+Bank&date=2026-04-10&mode=Net+Banking+(NEFT)&back=r1']}><ReceivePaymentPage /></MemoryRouter>
    </QueryClientProvider>);
    await screen.findByLabelText('Amount received (₹)');
    expect((screen.getByLabelText('Date received') as HTMLInputElement).value).toBe('2026-04-10');   // not today: older months match by date
    expect(screen.getByRole('radio', { name: 'NEFT / RTGS' }).getAttribute('aria-checked')).toBe('true');
  });
  it('a new bank can be added from "Into bank account": it is created in Tally and picked', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ data: { bank_ledger: 'TMB Bank' } });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/receive-payment']}><ReceivePaymentPage /></MemoryRouter>
    </QueryClientProvider>);
    fireEvent.click(await screen.findByRole('button', { name: '+ Add a new bank' }));
    fireEvent.change(screen.getByLabelText('Bank name'), { target: { value: 'TMB Bank' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create in Tally' }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/accounts', { company: 'QA Co', name: 'TMB Bank', opening: 0 }));
    await waitFor(() => expect((screen.getByLabelText('Into bank account') as HTMLSelectElement).value).toBe('TMB Bank'));
    expect(screen.queryByRole('dialog', { name: 'Add a bank account' })).toBeNull();
  });
});
