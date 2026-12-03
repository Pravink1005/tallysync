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
const PLAN = {
  company: 'QA Co', month: '2026-11', label: 'Nov 2026', due_date: '2026-12-20',
  heads: [
    { head: 'IGST', output: 0, input: 1800, opening: 0, credit: 1800, paid_by_credit: 0, credit_used: 1800, cash: 0, carry: 0 },
    { head: 'CGST', output: 2700, input: 0, opening: 0, credit: 0, paid_by_credit: 1800, credit_used: 0, cash: 900, carry: 0 },
    { head: 'SGST', output: 2700, input: 0, opening: 0, credit: 0, paid_by_credit: 0, credit_used: 0, cash: 2700, carry: 0 }],
  setoff: [{ credit: 'IGST', tax: 'CGST', amount: 1800 }],
  totals: { output: 5400, credit: 1800, credit_used: 1800, cash: 3600, carry: 0 },
  opening: { IGST: 0, CGST: 0, SGST: 0 }, opening_from: null,
  journal: { dr: [['Output CGST', 1800]], cr: [['Input IGST', 1800]] }, payment: { dr: [['Output CGST', 900], ['Output SGST', 2700]] },
  problems: [], paid: null as any,
};
const RETURN = {
  company: 'QA Co', fy: '2026-27', quarter: 3, label: 'Q3 (Oct-Dec) 2026-27', date_from: '2026-10-01', date_to: '2026-12-31', due_date: '2027-01-31',
  rows: [
    { supplier: 'Blue Star', pan: 'AAACB1234C', pan_ok: true, section: '393(1) Sl. 2(ii)(a)', nature: 'Rent', bill_no: 'B-1', date: '2026-10-03', amount: 10000, tds_on: 10000, rate: 2, tds: 200, tds_due: '2026-11-07', challan_no: 'CIN-OCT-01', challan_date: '2026-11-06', bank: 'Canara Bank', paid: true, problems: [] },
    { supplier: 'Kokila', pan: '', pan_ok: false, section: '393(1) Sl. 2(ii)(a)', nature: 'Rent', bill_no: 'K-1', date: '2026-11-03', amount: 10000, tds_on: 10000, rate: 20, tds: 2000, tds_due: '2026-12-07', challan_no: null, challan_date: null, bank: null, paid: false, problems: ['No PAN', 'TDS not paid'] }],
  challans: [{ challan_no: 'CIN-OCT-01', date: '2026-11-06', bank: 'Canara Bank', tds: 200, bills: 1, sections: ['393(1) Sl. 2(ii)(a)'], suppliers: ['Blue Star'] }],
  suppliers: [{ supplier: 'Kokila', pan: '', bills: 1, amount: 10000, tds: 2000, paid: 0, challans: [], sections: ['393(1) Sl. 2(ii)(a)'] },
    { supplier: 'Blue Star', pan: 'AAACB1234C', bills: 1, amount: 10000, tds: 200, paid: 200, challans: ['CIN-OCT-01'], sections: ['393(1) Sl. 2(ii)(a)'] }],
  checks: [{ kind: 'pan', text: 'Kokila has no PAN: the return will show the higher no-PAN rate.' }, { kind: 'unpaid', text: 'TDS of Rs. 2,000.00 on 1 bill(s) is not paid yet (2026-11).' }],
  pending: 0, totals: { bills: 2, suppliers: 2, amount: 20000, tds: 2200, paid: 200, unpaid: 2000, challans: 1 }, ready: false,
};
const deleted: Array<{ url: string; params: any }> = [];
vi.mock('../services/api', () => {
  const get = (url: string, opts?: { params?: any }) => {
    asked.push({ url, params: opts?.params });
    if (url === '/reports/gst-summary') return Promise.resolve({ data: REPORT });
    if (url === '/reports/to-pay/tds-month') return Promise.resolve({ data: MONTH });
    if (url === '/reports/gst-pay') return Promise.resolve({ data: opts?.params?.opening_igst !== undefined ? { ...PLAN, opening: { IGST: opts.params.opening_igst, CGST: 0, SGST: 0 }, opening_from: 'typed', totals: { ...PLAN.totals, cash: 0 } } : PLAN });
    if (url === '/reports/gst-payments') return Promise.resolve({ data: { months: [] } });
    if (url === '/reports/tds-return') return Promise.resolve({ data: RETURN });
    if (url.startsWith('/masters')) return Promise.resolve({ data: { banks: ['Canara Bank', 'HDFC Bank'] } });
    return Promise.resolve({ data: {} });
  };
  const post = (url: string, body: any) => { posted.push({ url, body }); return Promise.resolve({ data: { message: 'TDS of Nov 2026 posted.' } }); };
  const del = (url: string, opts?: { params?: any }) => { deleted.push({ url, params: opts?.params }); return Promise.resolve({ data: { message: 'Removed.' } }); };
  return { api: { get, post, delete: del }, default: { get, post, delete: del } };
});

import { GstPage, period } from '../pages/GstPage';
import { PayTdsModal } from '../components/Tds/PayTdsModal';
import { PayGstModal } from '../components/Gst/PayGstModal';
import { TdsReturnPage, quarterOf } from '../pages/TdsReturnPage';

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
    await waitFor(() => expect((screen.getByLabelText('Bank') as HTMLSelectElement).value).toBe(''));   // two banks: none picked for you
    expect(screen.getByRole('option', { name: 'Choose the bank' })).toBeTruthy();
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

describe('Pay GST', () => {
  beforeEach(() => { posted.length = 0; deleted.length = 0; asked.length = 0; });

  it('shows the credit used and the cash by tax, then posts with the challan', async () => {
    const done = vi.fn();
    wrap(<PayGstModal company="QA Co" month="2026-11" onClose={() => {}} onDone={done} />);
    const cgst = await screen.findByTestId('gst-head-CGST');
    expect(cgst.textContent).toContain('₹2,700.00');
    expect(cgst.textContent).toContain('₹900.00');
    expect(screen.getByText('• IGST credit ₹1,800.00 pays CGST')).toBeTruthy();
    expect(screen.getAllByText('Dr Output CGST')).toHaveLength(2);                // set-off journal and the payment
    expect(screen.getByText('Cr Input IGST')).toBeTruthy();
    await waitFor(() => expect((screen.getByLabelText('Bank') as HTMLSelectElement).value).toBe(''));   // two banks: none picked for you
    fireEvent.click(screen.getByRole('button', { name: /Pay ₹3,600.00 and post to Tally/ }));
    expect(await screen.findByRole('alert')).toBeTruthy();                         // no bank, no challan number yet
    expect(posted).toHaveLength(0);
    fireEvent.change(screen.getByLabelText('Challan number'), { target: { value: '26112600012345' } });
    fireEvent.change(screen.getByLabelText('Bank'), { target: { value: 'Canara Bank' } });
    fireEvent.click(screen.getByRole('button', { name: /Pay ₹3,600.00 and post to Tally/ }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(posted[0]).toMatchObject({ url: '/reports/gst-pay', body: { company: 'QA Co', month: '2026-11', bank_account: 'Canara Bank', challan_no: '26112600012345' } });
    expect(posted[0].body.opening).toBeUndefined();                                // credit brought forward comes from the last payment
  });

  it('the credit brought forward can be typed', async () => {
    wrap(<PayGstModal company="QA Co" month="2026-11" onClose={() => {}} onDone={() => {}} />);
    await screen.findByTestId('gst-head-CGST');
    fireEvent.click(screen.getByRole('button', { name: 'Change' }));
    fireEvent.change(screen.getByLabelText('IGST credit brought forward'), { target: { value: '5000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Use these' }));
    expect(await screen.findByRole('button', { name: 'Post the set-off to Tally' })).toBeTruthy();   // nothing left to pay in cash
    expect(asked[asked.length - 1].params).toMatchObject({ opening_igst: 5000, opening_cgst: 0, opening_sgst: 0 });
    fireEvent.click(screen.getByRole('button', { name: 'Post the set-off to Tally' }));
    await waitFor(() => expect(posted[0]?.body.opening).toEqual({ IGST: 5000, CGST: 0, SGST: 0 }));
  });

  it('a paid month can be undone after a second click', async () => {
    PLAN.paid = { challan_no: '26112600012345', bank_account: 'Canara Bank', paid_on: '2026-12-18', cash: 3600, journal_id: '1', payment_id: '2', later_paid: false };
    const done = vi.fn();
    wrap(<PayGstModal company="QA Co" month="2026-11" onClose={() => {}} onDone={done} />);
    expect(await screen.findByText(/Paid on 18-12-2026 · challan 26112600012345/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Undo this payment' }));
    expect(deleted).toHaveLength(0);
    fireEvent.click(screen.getByRole('button', { name: 'Yes, delete it from Tally' }));
    await waitFor(() => expect(done).toHaveBeenCalledWith('Removed.'));
    expect(deleted[0]).toMatchObject({ url: '/reports/gst-pay', params: { company: 'QA Co', month: '2026-11' } });
    PLAN.paid = null;
  });
});

describe('Quarterly TDS return', () => {
  it('works out the tax year and quarter (April to March)', () => {
    expect(quarterOf(new Date(2026, 11, 2))).toEqual({ fy: '2026-27', q: 3 });
    expect(quarterOf(new Date(2027, 1, 10))).toEqual({ fy: '2026-27', q: 4 });
    expect(quarterOf(new Date(2026, 3, 1))).toEqual({ fy: '2026-27', q: 1 });
  });

  it('shows the totals, what to fix, each supplier and each bill with its challan', async () => {
    wrap(<TdsReturnPage />);
    expect(await screen.findByText('Fix before filing (2)')).toBeTruthy();
    expect(screen.getByText(/Kokila has no PAN/)).toBeTruthy();
    const rows = screen.getAllByTestId('tds-return-row');
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).toContain('CIN-OCT-01');
    expect(within(rows[1]).getByText('No PAN')).toBeTruthy();
    expect(within(rows[1]).getByText('TDS not paid')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Q2 Jul-Sep' }));
    await waitFor(() => expect(asked[asked.length - 1]).toMatchObject({ url: '/reports/tds-return', params: { company: 'QA Co', quarter: 2 } }));
  });
});
