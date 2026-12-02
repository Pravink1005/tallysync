import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ selectedCompany: 'PK', setSelectedCompany: () => {}, hasPermission: () => true }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn(), addToast: vi.fn() }) }));
vi.mock('../components/Attachments/attachments', async (orig) => ({ ...(await orig<object>()), uploadFiles: vi.fn(), useRefreshAttachments: () => () => {} }));
vi.mock('../services/api', () => {
  const bills = [
    { company: 'PK', vendor: 'Mehta Office Supplies', ref: 'MOS/26-27/112', date: '20261201', amount: 5310, original_amount: 5310, item: 'Paper', group: 'Indirect Expenses', pending: false, voucher_no: '6' },
    { company: 'PK', vendor: 'Pravin Kumar', ref: 'INV-2026-001', date: '20261201', amount: 1000, original_amount: 1000, item: 'Rent', group: 'Indirect Expenses', pending: false },
  ];
  const get = (url: string) => Promise.resolve({
    data: url === '/companies' ? ['PK'] : url.startsWith('/masters') ? { company: 'PK', vendors: [], items: [], banks: ['Canara Bank'], bank_ledgers: ['Canara Bank'], cash_ledgers: ['Cash'] }
      : url.startsWith('/bills/unpaid') ? { items: bills, total: 2 } : url.startsWith('/payments/next-number') ? { next: '17', expected: true } : {},
  });
  const api = { get, post: vi.fn(), put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { PayBillPage, billRefKey, cleanBillRef } from '../pages/PayBillPage';

const typeBill = async (text: string) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><PayBillPage /></MemoryRouter></QueryClientProvider>);
  const box = await screen.findByPlaceholderText(/bill/i);
  await waitFor(() => expect(screen.queryByText(/Loading/i)).toBeNull());
  fireEvent.change(box, { target: { value: text } });
};

describe('Pay Bill finds the bill when its number is typed or copied', () => {
  it('ignores words put in front of the number, but keeps numbers that really start with letters', () => {
    expect(cleanBillRef('Bill MOS/26-27/112')).toBe('MOS/26-27/112');
    expect(cleanBillRef('Bill No: 4245')).toBe('4245');
    expect(cleanBillRef('bill #4245')).toBe('4245');
    expect(cleanBillRef('#4245')).toBe('4245');
    expect(cleanBillRef('Invoice No. 77')).toBe('77');
    expect(cleanBillRef('INV-2026-001')).toBe('INV-2026-001');
    expect(cleanBillRef('BILL-7')).toBe('BILL-7');
    expect(cleanBillRef('Bill Noida-12')).toBe('Noida-12');
    expect(billRefKey(' MOS / 26-27 / 112 ')).toBe(billRefKey('mos/26-27/112'));
  });

  it.each(['Bill MOS/26-27/112', 'MOS/26-27/112', 'mos/26-27/112', 'Bill #MOS/26-27/112'])('"%s" fills in the supplier and the amount', async (typed) => {
    await typeBill(typed);
    await waitFor(() => expect((screen.getByPlaceholderText('Supplier name') as HTMLInputElement).value).toBe('Mehta Office Supplies'));
    expect((screen.getByPlaceholderText('0.00') as HTMLInputElement).value).toBe('5310');
    expect(screen.getByText(/Matched Unpaid Bill #MOS\/26-27\/112/)).toBeTruthy();
    expect(screen.getByTestId('preview-vch-no').textContent).toContain('Payment 17 (expected)');
  });
});
