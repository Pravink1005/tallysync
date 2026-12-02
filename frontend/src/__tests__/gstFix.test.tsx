import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const PREVIEW = {
  done: null, gst: 5714.29, gst_kind: 'intra', taxable: 114285.71, rate: 5, gst_paid_for_month: false, date: '2026-12-01',
  bill: { supplier: 'Pravin Kumar', ref: '4245', date: '2026-12-01', voucher_no: '4', type: 'Journal', total: 117714, item_ledger: 'Goods/Services', item_amount: 120000, paid: 117714 },
};
const DONE = { done: { voucher_no: '41', date: '2026-12-01', gst: 5714.29, gst_kind: 'intra', lines: [['Input CGST', 2857.14], ['Input SGST', 2857.15]], item_ledger: 'Goods/Services', at: '', by: 'admin' }, gst: 5714.29 };
const served: { data: unknown } = { data: PREVIEW };
vi.mock('../services/api', () => {
  const api = { get: vi.fn(() => Promise.resolve({ data: served.data })), post: vi.fn(() => Promise.resolve({ data: { message: 'GST moved (Journal 41).' } })),
                delete: vi.fn(() => Promise.resolve({ data: { message: 'GST correction of bill 4245 deleted from Tally.' } })), put: vi.fn() };
  return { api, default: api };
});

import { GstFixModal } from '../components/Gst/GstFixModal';
import { gstInside, splitGst } from '../utils/gst';
import { api } from '../services/api';

const mount = (onDone = vi.fn()) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <GstFixModal company="PK" supplier="Pravin Kumar" billRef="4245" onClose={() => {}} onDone={onDone} />
  </QueryClientProvider>);
  return onDone;
};

describe('GST correction for a bill with the GST inside its item amount', () => {
  beforeEach(() => { vi.mocked(api.post).mockClear(); vi.mocked(api.delete).mockClear(); served.data = PREVIEW; });

  it('splits GST like the server (odd paisa to CGST) and finds the GST inside an amount', () => {
    expect(splitGst(5714.29)).toEqual([2857.15, 2857.14]);
    expect(splitGst(571.43)).toEqual([285.72, 285.71]);
    expect(splitGst(18305.08)).toEqual([9152.54, 9152.54]);
    expect(gstInside(120000, 18)).toBe(18305.08);
    expect(gstInside(120000, 5)).toBe(5714.29);
  });

  it('starts at the rate the bill was entered with, works out the GST for another rate, and posts it', async () => {
    const onDone = mount();
    const bill = await screen.findByTestId('gst-fix-bill');
    expect(bill.textContent).toContain('Journal 4');
    expect(bill.textContent).toContain('the bill and its payment are not changed');
    const five = await screen.findByRole('radio', { name: /^5%/ });
    await waitFor(() => expect(five.getAttribute('aria-checked')).toBe('true'));
    expect(five.textContent).toContain('as recorded');
    expect(screen.getByTestId('gst-fix-amount').textContent).toContain('5,714.29');
    let entry = screen.getByTestId('gst-fix-entry');
    expect(entry.textContent).toMatch(/Dr Input CGST₹2,857\.15/);                      // exactly what the server posts
    expect(entry.textContent).toMatch(/Dr Input SGST₹2,857\.14/);
    fireEvent.click(screen.getByRole('radio', { name: '18%' }));
    expect(screen.getByTestId('gst-fix-amount').textContent).toContain('18,305.08');
    entry = screen.getByTestId('gst-fix-entry');
    expect(entry.textContent).toContain('9,152.54');
    expect(screen.getByText(/That is 18% GST on/)).toBeTruthy();
    expect(screen.getByText(/The bill was entered with 5%/)).toBeTruthy();                // TDS may need a look
    fireEvent.click(screen.getByRole('radio', { name: 'Other amount' }));
    expect((screen.getByLabelText('GST amount') as HTMLInputElement).value).toBe('5714.29');
    fireEvent.change(screen.getByLabelText('GST amount'), { target: { value: '18305.10' } });
    fireEvent.click(screen.getByRole('radio', { name: 'Other state: IGST' }));
    expect(within(screen.getByTestId('gst-fix-entry')).getByText('Dr Input IGST')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Post correction of/ }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/reports/gst-correction',
      { company: 'PK', supplier: 'Pravin Kumar', ref: '4245', gst_kind: 'inter', gst: 18305.1, date: '2026-12-01' }));
    await waitFor(() => expect(onDone).toHaveBeenCalledWith('GST moved (Journal 41).'));
  });

  it('a corrected bill shows what was done and can be undone after confirming', async () => {
    served.data = DONE;
    mount();
    expect((await screen.findByTestId('gst-fix-done')).textContent).toContain('Journal 41');
    expect(screen.queryByRole('button', { name: /Post correction/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Undo this correction' }));
    expect(api.delete).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Yes, delete the Journal from Tally' }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/reports/gst-correction',
      { data: { company: 'PK', supplier: 'Pravin Kumar', ref: '4245', reason: 'Undone from the GST page' } }));
  });
});
