import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, within, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

const pay = (over: Record<string, unknown> = {}) => ({
  voucher_no: '14', date: '20261005', amount: 400, instrument: 'Bank/Transfer', bank_account: 'Canara Bank', reference: 'UPI123456789',
  narration: 'Payment to Blue Star (UPI)', voucher_type: 'Payment', is_note: false, master_id: 'P1', can_delete: true, can_edit: true,
  edit: { account: 'Canara Bank', mode: 'UPI', instrument_ref: 'UPI123456789', instrument_date: '2026-10-05', against: 'B-1' }, ...over,
});
const STATEMENT = {
  company: 'QA Co', vendor: 'Blue Star', total_paid: 2200, total_bills: 3000, closing_balance: 800, total_notes: 0, billwise_off: false, vouchers: [],
  invoices: [
    { bill_id: 'b-0', voucher_no: '1', voucher_type: 'Journal', bill_date: '20261001', bill_ref: 'B-1', item_description: 'Rent', bill_amount: 1000,
      paid_amount: 400, balance_amount: 600, status: 'PARTIALLY_PAID', payments: [pay()] },
    { bill_id: 'b-1', voucher_no: '2', voucher_type: 'Journal', bill_date: '20261020', bill_ref: 'B-3', item_description: 'Works', bill_amount: 2000,
      paid_amount: 2000, balance_amount: 0, status: 'SETTLED', payments: [pay({ voucher_no: '15', master_id: 'P3', amount: 1800, can_edit: false, edit: null })] },
  ],
  unlinked_payments: [],
};

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ selectedCompany: 'QA Co', setSelectedCompany: () => {}, hasPermission: () => true }) }));
const toast = vi.fn();
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ addToast: toast, success: vi.fn(), error: vi.fn() }) }));
vi.mock('../components/Attachments/BillAttachments', () => ({ BillAttachments: () => null }));
vi.mock('../services/api', () => {
  const get = (url: string) => Promise.resolve({
    data: url === '/companies' ? ['QA Co'] : url === '/masters' ? { vendors: ['Blue Star'], bank_ledgers: ['Canara Bank', 'HDFC Bank'] } : STATEMENT,
  });
  const put = vi.fn(() => Promise.resolve({ data: { message: 'Payment changed.' } }));
  const del = vi.fn(() => Promise.resolve({ data: { message: 'Payment deleted.' } }));
  return { api: { get, put, delete: del }, default: { get, put, delete: del } };
});

import { SupplierStatementsPage } from '../pages/SupplierStatementsPage';
import { api } from '../services/api';

const mount = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><SupplierStatementsPage /></MemoryRouter>
  </QueryClientProvider>,
);

describe('Supplier Statements: change or delete a payment', () => {
  beforeEach(() => { vi.mocked(api.put).mockClear(); vi.mocked(api.delete).mockClear(); });

  it('a plain payment has Edit and Delete; one with TDS has only Delete', async () => {
    mount();
    expect(await screen.findByRole('button', { name: 'Edit payment 14' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Delete payment 14' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Delete payment 15' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Edit payment 15' })).toBeNull();
  });

  it('Edit opens the payment with its values and saves the change', async () => {
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit payment 14' }));
    const box = await screen.findByRole('dialog', { name: 'Edit payment 14' });
    expect(box.textContent).toContain('against bill B-1');
    expect((within(box).getByLabelText('Date paid') as HTMLInputElement).value).toBe('2026-10-05');
    expect((within(box).getByLabelText('Reference') as HTMLInputElement).value).toBe('UPI123456789');
    fireEvent.change(within(box).getByLabelText('Amount paid'), { target: { value: '600' } });
    fireEvent.click(within(box).getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/payments', {
      company: 'QA Co', vendor: 'Blue Star', master_id: 'P1', payment_mode: 'UPI', payment_date: '2026-10-05', amount: 600,
      bank_account: 'Canara Bank', instrument_ref: 'UPI123456789', instrument_date: null,
    }));
  });

  it('Delete asks first, says the bill is unpaid again, and sends the MasterID', async () => {
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Delete payment 14' }));
    const box = await screen.findByRole('dialog', { name: 'Delete payment 14?' });
    expect(box.textContent).toContain('bill B-1 is unpaid again');
    expect(api.delete).not.toHaveBeenCalled();
    fireEvent.click(within(box).getByRole('button', { name: 'Delete payment' }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/payments', { data: { company: 'QA Co', vendor: 'Blue Star', master_id: 'P1', reason: '' } }));
  });
});
