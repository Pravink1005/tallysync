import React from 'react';
import '@testing-library/jest-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, within, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const posted: Array<{ url: string; body: any }> = [];
const asked: Array<{ url: string; params: any }> = [];
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true, isAdmin: () => true, selectedCompany: 'QA Co' }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../components/Common/useCompanies', () => ({ useCompanies: () => ({ companies: ['QA Co'], company: 'QA Co', setCompany: () => {} }), useTallyOnline: () => true }));
const REPORT = {
  company: 'QA Co', date_from: '2026-11-01', date_to: '2026-11-30',
  totals: { output: 180, input: 1800, net: -1620, vouchers: 2, output_heads: { CGST: 90, SGST: 90, IGST: 0 }, input_heads: { CGST: 0, SGST: 0, IGST: 1800 } },
  months: [{ month: '2026-11', output: { CGST: 90, SGST: 90, IGST: 0 }, input: { CGST: 0, SGST: 0, IGST: 1800 }, output_total: 180, input_total: 1800, net: -1620 }],
  by_rate: [{ side: 'output', rate: 18, taxable: 1000, CGST: 90, SGST: 90, IGST: 0, gst: 180, count: 1 }, { side: 'input', rate: 18, taxable: 10000, CGST: 0, SGST: 0, IGST: 1800, gst: 1800, count: 1 }],
  vouchers: [
    { date: '2026-11-05', type: 'Sales', number: '1', ref: 'INV/1', party: 'Asha Stores', side: 'output', return: false, taxable: 1000, CGST: 90, SGST: 90, IGST: 0, gst: 180, rate: 18 },
    { date: '2026-11-10', type: 'Journal', number: '7', ref: 'B-1', party: 'Blue Star', side: 'input', return: false, taxable: 10000, CGST: 0, SGST: 0, IGST: 1800, gst: 1800, rate: 18 },
  ],
  checks: [{ kind: 'inside', text: 'Bill OLD-1 of Zed (2026-11-02): GST Rs. 18.00 is inside the item amount in Tally, so it is not claimed as input.' }],
};
const MONTH = { month: '2026-11', due_date: '2026-12-07', total: 1500, pending: 0, paid: false,
  lines: [{ ledger: 'TDS Payable - Contractor', section: 'Contractor', amount: 1000, bills: 1, suppliers: ['Blue Star'] }, { ledger: 'TDS Payable - Rent', section: 'Rent', amount: 500, bills: 2, suppliers: ['Blue Star', 'Kokila'] }] };
vi.mock('../services/api', () => {
  const get = (url: string, opts?: { params?: any }) => {
    asked.push({ url, params: opts?.params });
    if (url === '/reports/gst-summary') return Promise.resolve({ data: REPORT });
    if (url === '/reports/to-pay/tds-month') return Promise.resolve({ data: MONTH });
    if (url.startsWith('/masters')) return Promise.resolve({ data: { banks: ['Canara Bank', 'HDFC Bank'] } });
    return Promise.resolve({ data: {} });
  };
  const post = (url: string, body: any) => { posted.push({ url, body }); return Promise.resolve({ data: { message: 'TDS of Nov 2026 posted.' } }); };
  return { api: { get, post }, default: { get, post } };
});

import { GstPage, period } from '../pages/GstPage';
import { PayTdsModal } from '../components/Tds/PayTdsModal';

const wrap = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);

describe('GST summary', () => {
  beforeEach(() => { asked.length = 0; });

  it('period presets cover a month, the quarter and the tax year (April to March)', () => {
    const d = new Date(2026, 11, 2);   // 2 December 2026
    expect(period('this', d)).toEqual(['2026-12-01', '2026-12-31']);
    expect(period('last', d)).toEqual(['2026-11-01', '2026-11-30']);
    expect(period('quarter', d)).toEqual(['2026-10-01', '2026-12-31']);
    expect(period('year', d)).toEqual(['2026-04-01', '2027-03-31']);
    expect(period('quarter', new Date(2027, 1, 10))).toEqual(['2027-01-01', '2027-03-31']);
    expect(period('year', new Date(2027, 1, 10))).toEqual(['2026-04-01', '2027-03-31']);
  });

  it('shows output, input and net, by month, by rate, every voucher, and what to check', async () => {
    wrap(<GstPage />);
    expect(await screen.findByText('Output GST (on sales)')).toBeTruthy();
    expect(screen.getByText('₹180.00', { selector: 'div' })).toBeTruthy();
    expect(screen.getByText('More input than output')).toBeTruthy();
    expect(screen.getByText('₹1,620.00', { selector: 'div' })).toBeTruthy();
    expect(screen.getByText('1 thing to check')).toBeTruthy();
    const v = within(screen.getByLabelText('Vouchers'));
    expect(v.getByText('Asha Stores')).toBeTruthy();
    expect(v.getByText('Blue Star')).toBeTruthy();
    fireEvent.click(v.getByRole('button', { name: 'Purchases' }));
    expect(v.queryByText('Asha Stores')).toBeNull();
    expect(asked.find((a) => a.url === '/reports/gst-summary')?.params).toMatchObject({ company: 'QA Co' });
  });
});

describe('Pay TDS', () => {
  beforeEach(() => { posted.length = 0; });

  it('shows the month by TDS Payable ledger and posts the challan', async () => {
    const done = vi.fn();
    wrap(<PayTdsModal company="QA Co" month="2026-11" label="Nov 2026" onClose={() => {}} onDone={done} />);
    expect(await screen.findByText('TDS Payable - Contractor')).toBeTruthy();
    expect(screen.getByText('TDS Payable - Rent')).toBeTruthy();
    expect(screen.getByText('Blue Star, Kokila')).toBeTruthy();
    await waitFor(() => expect((screen.getByLabelText('Bank') as HTMLSelectElement).value).toBe('Canara Bank'));
    fireEvent.click(screen.getByRole('button', { name: /Pay ₹1,500.00 and post to Tally/ }));
    expect(await screen.findByRole('alert')).toBeTruthy();                                  // no challan number yet
    expect(posted).toHaveLength(0);
    fireEvent.change(screen.getByLabelText('Challan number'), { target: { value: '0510308 05122026 12345' } });
    fireEvent.change(screen.getByLabelText('Bank'), { target: { value: 'HDFC Bank' } });
    fireEvent.click(screen.getByRole('button', { name: /Pay ₹1,500.00 and post to Tally/ }));
    await waitFor(() => expect(done).toHaveBeenCalledWith('TDS of Nov 2026 posted.'));
    expect(posted[0]).toMatchObject({ url: '/reports/to-pay/tds-pay', body: { company: 'QA Co', month: '2026-11', bank_account: 'HDFC Bank', challan_no: '0510308 05122026 12345' } });
  });
});
