import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { SupplierTaxPage } from '../pages/SupplierTaxPage';

const put = vi.fn((_url: string, body: unknown) => Promise.resolve({ data: { ...(body as object), tally_note: '' } }));

vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ hasPermission: (p: string) => p === 'all_suppliers', selectedCompany: 'QA Co' }),
}));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
const many = vi.hoisted(() => ({ rows: [] as unknown[] }));   // extra suppliers for the paging test
vi.mock('../services/api', () => ({
  default: {
    put: (url: string, body: unknown) => put(url, body),
    get: vi.fn((url: string) => {
      if (url === '/tds/suppliers') {
        return Promise.resolve({
          data: {
            company: 'QA Co', enabled: false, as_of: null, tally_known: true, missing_pan: 1,
            suppliers: [
              { supplier: 'Blue Star', pan: 'AAACB1234C', pan_status: 'valid', pan_message: '', pan_holder: 'Company', deductee_type: 'COMPANY_FIRM_OTHER',
                deductee_label: 'Company / Firm / LLP / Other', default_section_id: 7, cert_no: null, cert_rate: null, cert_from: null, cert_to: null,
                declaration_type: null, declaration_valid_to: null, same_pan_as: ['Blue Star (Old)'], updated_at: null, updated_by: null, has_profile: true, in_tally: true },
              { supplier: 'Kokila', pan: '', pan_status: 'missing', pan_message: '', pan_holder: '', deductee_type: null, deductee_label: '',
                default_section_id: null, cert_no: null, cert_rate: null, cert_from: null, cert_to: null, declaration_type: null, declaration_valid_to: null,
                same_pan_as: [], updated_at: null, updated_by: null, has_profile: false, in_tally: true },
              ...many.rows,
            ],
          },
        });
      }
      if (url === '/tds/sections') {
        return Promise.resolve({
          data: { schedules: [], threshold_types: [], sections: [
            { id: 7, schedule: '393(1)', serial: 'Sl. 6(i)(b)', category: 'Contractor (Company / Firm / LLP)', label: 'Contractor (Company / Firm / LLP) - 393(1) Sl. 6(i)(b)' },
          ] },
        });
      }
      return Promise.resolve({ data: {} });
    }),
  },
}));

const renderPage = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SupplierTaxPage />
    </QueryClientProvider>,
  );

describe('Supplier PAN screen', () => {
  beforeEach(() => put.mockClear());

  it('lists suppliers with PAN status and linked names, and says TDS is off', async () => {
    renderPage();
    expect(await screen.findByText('Blue Star')).toBeTruthy();
    expect(screen.getByText('Kokila')).toBeTruthy();
    expect(screen.getAllByText('PAN OK').length).toBe(2); // the filter button and Blue Star's badge
    expect(screen.getByText('No PAN')).toBeTruthy();
    expect(screen.getByText(/Blue Star \(Old\)/)).toBeTruthy();
    expect(screen.getByText(/switched off/i)).toBeTruthy();
  });

  it('filters to suppliers with a missing PAN and searches by name', async () => {
    renderPage();
    await screen.findByText('Blue Star');
    fireEvent.click(screen.getByRole('button', { name: /Missing or invalid PAN \(1\)/ }));
    expect(screen.queryByText('Blue Star')).toBeNull();
    expect(screen.getByText('Kokila')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'All' }));
    fireEvent.change(screen.getByLabelText('Search suppliers'), { target: { value: 'blue' } });
    expect(screen.getByText('Blue Star')).toBeTruthy();
    expect(screen.queryByText('Kokila')).toBeNull();
  });

  it('checks the PAN as you type, fills the supplier type, blocks an invalid PAN and saves a valid one', async () => {
    renderPage();
    await screen.findByText('Kokila');
    fireEvent.click(screen.getByRole('button', { name: 'Add PAN' }));
    const pan = screen.getByPlaceholderText('AAAAA9999A');
    const save = screen.getByRole('button', { name: 'Save' });

    fireEvent.change(pan, { target: { value: 'abcxe1234f' } });
    expect(screen.getByText(/4th character 'X'/)).toBeTruthy();
    expect((save as HTMLButtonElement).disabled).toBe(true);

    fireEvent.change(pan, { target: { value: ' abcpe1234f ' } });
    expect(screen.getByText(/Format is valid\. 4th letter 'P': Individual/)).toBeTruthy();
    expect((save as HTMLButtonElement).disabled).toBe(false);
    expect((screen.getByDisplayValue('Individual / HUF') as HTMLSelectElement)).toBeTruthy();

    fireEvent.click(save);
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    const [url, body] = put.mock.calls[0] as [string, Record<string, unknown>];
    expect(url).toBe('/tds/suppliers');
    expect(body).toMatchObject({ company: 'QA Co', supplier: 'Kokila', pan: 'ABCPE1234F', deductee_type: 'INDIVIDUAL_HUF', save_in_tally: false });
  });

  it('offers to write the PAN into Tally only for a valid PAN, and never by default', async () => {
    renderPage();
    await screen.findByText('Kokila');
    fireEvent.click(screen.getByRole('button', { name: 'Add PAN' }));
    const box = screen.getByLabelText(/Also write the PAN into this supplier's ledger in Tally/) as HTMLInputElement;
    expect(box.disabled).toBe(true);
    expect(box.checked).toBe(false);
    fireEvent.change(screen.getByPlaceholderText('AAAAA9999A'), { target: { value: 'AAACA1234B' } });
    expect(box.disabled).toBe(false);
    expect(box.checked).toBe(false);
  });

  it('shows 25 suppliers a page with page buttons; a search starts again at page 1', async () => {
    many.rows = Array.from({ length: 60 }, (_, i) => ({
      supplier: `Supplier ${String(i + 1).padStart(2, '0')}`, pan: '', pan_status: 'missing', pan_message: '', pan_holder: '', deductee_type: null,
      deductee_label: '', default_section_id: null, cert_no: null, cert_rate: null, cert_from: null, cert_to: null, declaration_type: null,
      declaration_valid_to: null, same_pan_as: [], updated_at: null, updated_by: null, has_profile: false, in_tally: true }));
    try {
      renderPage();
      await screen.findByText('Supplier 01');
      expect(screen.getAllByTestId('supplier-pan-row')).toHaveLength(25);
      expect(screen.getByText('Showing 1-25 of 62 suppliers')).toBeTruthy();
      fireEvent.click(screen.getByRole('button', { name: 'Next page' }));
      expect(screen.getByText('Showing 26-50 of 62 suppliers')).toBeTruthy();
      expect(screen.queryByText('Supplier 01')).toBeNull();
      fireEvent.change(screen.getByLabelText('Search suppliers'), { target: { value: 'Supplier 0' } });
      expect(screen.getAllByTestId('supplier-pan-row')).toHaveLength(9);                 // Supplier 01-09, back on page 1
      expect(screen.queryByRole('navigation', { name: 'suppliers pages' })).toBeNull();   // one page: no page buttons
    } finally { many.rows = []; }
  });
});
