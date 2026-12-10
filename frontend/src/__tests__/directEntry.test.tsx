import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ user: { role: 'admin' } }) }));
vi.mock('../services/api', () => {
  const get = () => Promise.resolve({ data: { company: 'QA Co', customers: ['Meena Traders'], vendors: ['Kumar And Co'], bank_ledgers: ['Canara Bank'],
    all_ledgers: ['Canara Bank', 'Cash', 'Kumar And Co', 'Loan from HDFC', 'Meena Traders', 'Rent'], items: [], banks: [], cash_ledgers: [] } });
  const api = { get, post: vi.fn(), put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { DirectEntryForm } from '../components/Entry/DirectEntryForm';
import { api } from '../services/api';

const show = (direction: 'in' | 'out') => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <DirectEntryForm company="QA Co" direction={direction} /></QueryClientProvider>);
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const ready = () => waitFor(() => expect((screen.getByLabelText('Into bank account') as HTMLSelectElement).value).toBe('Canara Bank'));

describe('Money with no invoice / bill', () => {
  beforeEach(() => { vi.mocked(api.post).mockReset(); vi.restoreAllMocks(); });

  it('warns that there is no invoice, asks again, and posts to the chosen ledger', async () => {
    const ask = vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { message: 'Receipt of Rs. 500,000.00 saved in Tally: Loan from HDFC' } });
    show('in');
    expect(screen.getByTestId('no-doc-alert').textContent).toContain('There is no invoice for this entry');
    await ready();
    type('Received from (ledger)', 'Loan from HDFC');
    type('UTR / reference number', '612345678901');
    type('Amount (₹)', '500000');
    fireEvent.click(screen.getByRole('button', { name: 'Save receipt without invoice' }));
    expect(ask.mock.calls[0][0]).toContain('There is NO INVOICE');
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/banking/direct-entry', expect.objectContaining(
      { company: 'QA Co', direction: 'in', ledger: 'Loan from HDFC', amount: 500000, mode: 'UPI', bank_account: 'Canara Bank', reference: '612345678901', new_group: '' })));
    expect((await screen.findByRole('status')).textContent).toContain('saved in Tally');
  });

  it('saying No to the warning posts nothing; a new ledger needs its group; a customer is refused', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    show('in');
    await ready();
    type('Received from (ledger)', 'Meena Traders');
    type('UTR / reference number', '612345678901');
    type('Amount (₹)', '100');
    fireEvent.click(screen.getByRole('button', { name: 'Save receipt without invoice' }));
    expect(screen.getAllByRole('alert').at(-1)!.textContent).toContain('Against an invoice');
    type('Received from (ledger)', 'Loan from SBI');
    fireEvent.click(screen.getByRole('button', { name: 'Save receipt without invoice' }));
    expect(screen.getAllByRole('alert').at(-1)!.textContent).toContain('choose the group');
    type('New ledger: put it under', 'Loans (Liability)');
    fireEvent.click(screen.getByRole('button', { name: 'Save receipt without invoice' }));
    expect(window.confirm).toHaveBeenCalled();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('a cash payment with no bill needs no bank or reference', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { message: 'Payment saved in Tally' } });
    show('out');
    expect(screen.getByTestId('no-doc-alert').textContent).toContain('There is no bill for this entry');
    await waitFor(() => expect(screen.getByLabelText('From bank account')).toBeTruthy());
    fireEvent.click(screen.getByRole('radio', { name: 'Cash' }));
    type('Paid for (ledger)', 'Rent');
    type('Amount (₹)', '5000');
    fireEvent.click(screen.getByRole('button', { name: 'Save payment without bill' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/banking/direct-entry', expect.objectContaining({ direction: 'out', ledger: 'Rent', mode: 'Cash', bank_account: '', reference: '' })));
  });
});
