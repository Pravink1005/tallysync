import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TdsReportPage } from '../pages/TdsReportPage';

const row = (o: Record<string, unknown>) => ({
  id: 'TDS-1', date: '2026-11-01', vch_type: 'Journal', vch_no: '1', supplier: 'Blue Star', pan: 'AAACB1234C', group_key: 'AAACB1234C', invoice_no: 'R-1',
  gross: 118000, gst: 18000, base: 100000, section: 'Contractor (Company / Firm / LLP) - 393(1) Sl. 6(i)(b)', nature: 'Contractors', rate: 2, rate_source: 'master',
  outcome: 'DEDUCTED', outcome_label: 'Deducted', reason: 'TDS 2% on Rs. 1,00,000 = Rs. 2,000. Threshold crossed.', tds: 2000, net: 116000, ytd_before: 0, ytd_after: 100000,
  created_by: 'admin', posted_at: '01-11-2026 10:00', status: 'posted', is_override: false, override_reason: '', incomplete: false, pending: false, ...o,
});
const REPORT = {
  company: 'QA Co', tax_year: '2026-27', years: ['2026-27', '2025-26'], filters: {}, truncated: false, unverified_sections: 2,
  summary: { bills: 3, tds_total: 2300, base_deducted: 115000, with_tds: 2, without_tds: 1, exceptions: 2, by_outcome: { DEDUCTED: 2, BELOW_THRESHOLD: 1, EXEMPT: 0, NOT_APPLICABLE: 0 } },
  rows: [row({}), row({ id: 'TDS-2', invoice_no: 'R-2', tds: 300, net: 19700, outcome_label: 'Deducted', is_override: true, override_reason: 'agreed with the CA' }),
         row({ id: 'TDS-3', supplier: 'Kokila', pan: '', group_key: 'name:kokila', invoice_no: 'R-3', outcome: 'BELOW_THRESHOLD', outcome_label: 'Below threshold', tds: 0, net: 20000, rate: 0, vch_no: '' })],
  pans: [{ key: 'AAACB1234C', pan: 'AAACB1234C', pan_status: 'valid', suppliers: ['Blue Star'], deductee: 'Company / Firm / LLP / Other', bills: 2, with_tds: 2, without_tds: 0, gross: 138000,
           base_paid: 120000, tds: 2300, status: 'Limit crossed: TDS deducted', cert: 'expired', cert_to: '2020-03-31', overrides: 1 },
         { key: 'name:kokila', pan: '', pan_status: 'missing', suppliers: ['Kokila'], deductee: '', bills: 1, with_tds: 0, without_tds: 1, gross: 20000, base_paid: 20000, tds: 0,
           status: 'Below the limit', cert: 'none', cert_to: '', overrides: 0 }],
  sections: [{ section: 'Contractor (Company / Firm / LLP) - 393(1) Sl. 6(i)(b)', month: '2026-11', bills: 1, base: 100000, tds: 2000 }],
  exceptions: [{ issue: 'PAN missing', date: '2026-11-02', vch: '3', supplier: 'Kokila', pan: '', invoice_no: 'R-3', section: 'x', tds: 0, detail: 'No valid PAN for Kokila' },
               { issue: 'Rate overridden', date: '2026-12-01', vch: '2', supplier: 'Blue Star', pan: 'AAACB1234C', invoice_no: 'R-2', section: 'x', tds: 300, detail: '5% used: agreed with the CA' }],
  rules: [{ section: '393(1) Sl. 6(i)(b)', category: 'Contractor (Company / Firm / LLP)', rate_type: 'FIXED', rate: 2, no_pan_rate: 20, threshold_type: 'PER_PAYMENT_OR_ANNUAL',
           threshold_single: 30000, threshold_annual: 100000, ca_verified: false, ledger: 'TDS Payable - X', bills: 3, first: '2026-11-01', last: '2026-12-01', changed_since: true }],
};

const get = vi.fn();
const download = vi.fn(() => Promise.resolve());
let perms = ['reports'];
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: (p: string) => perms.includes(p), selectedCompany: 'QA Co' }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../services/api', () => ({ default: { get: (url: string, cfg: unknown) => get(url, cfg) } }));
vi.mock('../utils/download', () => ({ downloadFile: (...a: unknown[]) => (download as unknown as (...x: unknown[]) => Promise<void>)(...a), downloadError: () => Promise.resolve('x') }));

const mount = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TdsReportPage />
    </QueryClientProvider>,
  );
const reportCalls = () => get.mock.calls.filter((c) => c[0] === '/tds/report');
const lastParams = () => (reportCalls()[reportCalls().length - 1][1] as { params: Record<string, unknown> }).params;

beforeEach(() => {
  perms = ['reports'];
  get.mockReset();
  download.mockClear();
  get.mockImplementation((url: string) => {
    if (url === '/tds/report') return Promise.resolve({ data: REPORT });
    if (url === '/tds/sections') return Promise.resolve({ data: { schedules: [], threshold_types: [], sections: [
      { id: 7, schedule: '393(1)', category: 'Contractor (Company / Firm / LLP)', serial: 'Sl. 6(i)(b)' }, { id: 30, schedule: 'EXEMPT', category: 'x', serial: '393(4) Sl. 9' }] } });
    return Promise.resolve({ data: {} });
  });
});

describe('TDS report page', () => {
  it('shows the summary, the rows, and the unverified-rules warning', async () => {
    mount();
    expect(await screen.findByText('R-1')).toBeTruthy();
    expect(screen.getByText('₹2,300.00')).toBeTruthy();
    expect(screen.getByText(/on a base of ₹1,15,000\.00/)).toBeTruthy();
    expect(screen.getByText('2 with TDS, 1 without')).toBeTruthy();
    expect(screen.getByText(/2 rules used in this report have not been confirmed by a CA/)).toBeTruthy();
    expect(screen.getAllByText('Journal 1').length).toBe(2);
    expect(within(screen.getByRole('table')).getByText('Below threshold')).toBeTruthy();                        // (also an option in the filter)
    expect(screen.getByText('override')).toBeTruthy();
    expect(screen.getAllByText('none').length).toBeGreaterThan(0);                                           // the supplier without a PAN
    expect(lastParams()).toEqual({ company: 'QA Co' });
  });

  it('opens the reason and the details of a bill when its row is clicked', async () => {
    mount();
    fireEvent.click((await screen.findByText('R-2')).closest('tr')!);
    const detail = await screen.findByTestId('reason-row');
    expect(detail.textContent).toContain('Why: TDS 2% on Rs. 1,00,000');
    expect(detail.textContent).toContain('GST ₹18,000.00');
    expect(detail.textContent).toContain('entered by admin on 01-11-2026 10:00');
    expect(detail.textContent).toContain('Rate changed: agreed with the CA');
    fireEvent.click(screen.getByText('R-2').closest('tr')!);
    expect(screen.queryByTestId('reason-row')).toBeNull();
  });

  it('shows the PAN summary, and clicking a PAN filters the register to it', async () => {
    mount();
    await screen.findByText('R-1');
    fireEvent.click(screen.getByRole('tab', { name: 'By PAN' }));
    expect(screen.getByText('Limit crossed: TDS deducted')).toBeTruthy();
    expect(screen.getByText('Expired to 31-03-2020')).toBeTruthy();
    fireEvent.click(screen.getByText('Blue Star').closest('tr')!);
    await waitFor(() => expect(lastParams()).toEqual({ company: 'QA Co', pan: 'AAACB1234C' }));
    expect(screen.getByRole('tab', { name: 'Register', selected: true })).toBeTruthy();
    expect(screen.getByTestId('pan-chip').textContent).toContain('PAN AAACB1234C');
    fireEvent.click(screen.getByLabelText('Remove PAN filter'));
    await waitFor(() => expect(lastParams()).toEqual({ company: 'QA Co' }));
    expect(screen.queryByTestId('pan-chip')).toBeNull();
  });

  it('a supplier without a PAN is drilled into by name', async () => {
    mount();
    await screen.findByText('R-1');
    fireEvent.click(screen.getByRole('tab', { name: 'By PAN' }));
    fireEvent.click(screen.getByText('Kokila').closest('tr')!);
    await waitFor(() => expect(lastParams()).toEqual({ company: 'QA Co', pan: 'name:kokila' }));
    expect(screen.getByTestId('pan-chip').textContent).toContain('(no PAN) kokila');
  });

  it('sends every filter to the server and can clear them', async () => {
    mount();
    await screen.findByText('R-1');
    fireEvent.change(screen.getByLabelText('Tax year'), { target: { value: '2025-26' } });
    fireEvent.change(screen.getByLabelText('Search supplier, PAN or invoice'), { target: { value: ' blue ' } });
    fireEvent.change(await screen.findByLabelText('Section'), { target: { value: '7' } });
    fireEvent.change(screen.getByLabelText('Outcome'), { target: { value: 'DEDUCTED' } });
    fireEvent.change(screen.getByLabelText('From date'), { target: { value: '2026-04-01' } });
    fireEvent.change(screen.getByLabelText('To date'), { target: { value: '2026-12-31' } });
    await waitFor(() => expect(lastParams()).toEqual({ company: 'QA Co', tax_year: '2025-26', supplier: 'blue', section_id: 7, outcome: 'DEDUCTED', date_from: '2026-04-01', date_to: '2026-12-31' }));
    expect(within(screen.getByLabelText('Section')).queryByText(/393\(4\)/)).toBeNull();                         // exemptions are not a section to filter by
    fireEvent.click(screen.getByText('Clear filters'));
    await waitFor(() => expect(lastParams()).toEqual({ company: 'QA Co', tax_year: '2025-26' }));
  });

  it('downloads the Excel with the same filters', async () => {
    mount();
    await screen.findByText('R-1');
    fireEvent.change(screen.getByLabelText('Outcome'), { target: { value: 'EXEMPT' } });
    await waitFor(() => expect(lastParams()).toMatchObject({ outcome: 'EXEMPT' }));
    fireEvent.click(screen.getByRole('button', { name: /Download Excel/ }));
    await waitFor(() => expect(download).toHaveBeenCalledTimes(1));
    const [path, params, name] = download.mock.calls[0] as unknown as [string, Record<string, unknown>, string];
    expect(path).toBe('/tds/report.xlsx');
    expect(params).toEqual({ company: 'QA Co', outcome: 'EXEMPT' });
    expect(name).toBe('TDS_Register_QA Co_2026-27.xlsx');
  });

  it('lists the exceptions, the section summary and the rules used', async () => {
    mount();
    await screen.findByText('R-1');
    fireEvent.click(screen.getByRole('tab', { name: /Exceptions \(2\)/ }));
    expect(screen.getByText('PAN missing')).toBeTruthy();
    expect(screen.getByText('No valid PAN for Kokila')).toBeTruthy();
    expect(screen.getByText('5% used: agreed with the CA')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Section x month' }));
    expect(screen.getByText('2026-11')).toBeTruthy();
    expect(screen.getByText('TDS to deposit')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Rules used' }));
    expect(screen.getByText('2% (20% no PAN)')).toBeTruthy();
    expect(screen.getByText('single/monthly ₹30,000.00, yearly ₹1,00,000.00')).toBeTruthy();
    expect(screen.getByText('The master has changed since these bills')).toBeTruthy();
  });

  it('shows friendly empty states', async () => {
    get.mockImplementation((url: string) => Promise.resolve({ data: url === '/tds/report' ? { ...REPORT, rows: [], pans: [], sections: [], exceptions: [], rules: [],
      unverified_sections: 0, summary: { ...REPORT.summary, bills: 0, exceptions: 0 } } : { schedules: [], threshold_types: [], sections: [] } }));
    mount();
    expect(await screen.findByText('No TDS records for these filters.')).toBeTruthy();
    expect(screen.queryByText(/not been confirmed by a CA/)).toBeNull();
    fireEvent.click(screen.getByRole('tab', { name: /Exceptions/ }));
    expect(screen.getByText('Nothing to review.')).toBeTruthy();
  });

  it('needs the reports permission', async () => {
    perms = [];
    mount();
    expect(await screen.findByText('Access Restricted')).toBeTruthy();
    expect(reportCalls().length).toBe(0);
  });
});
