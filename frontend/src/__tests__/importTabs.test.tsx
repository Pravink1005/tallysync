import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

const doc = (id: number, ref: string, over: Record<string, unknown> = {}) => ({
  id, seq: id, rows: [id + 1], label: 'ready', include: true, accept_new: false, status: 'waiting', postable: true,
  data: { date: '2026-12-14', party: 'Blue Star', ref, gst_kind: 'intra', credit_days: null, lines: [{ row: id + 1, amount: 1000, gst_rate: 18, item: 'Rent' }] },
  messages: [], result: { preview: { base: 1000, gst: 180, total: 1180, party: 'Blue Star' } }, ...over,
});
const batch = (id: string, kind: string, file: string, docs: unknown[], counts: Record<string, number>, over: Record<string, unknown> = {}) => ({
  id, company: 'QA Co', kind, file_name: file, status: 'checked', docs,
  counts: { total: docs.length, lines: docs.length, ready: 0, check: 0, new: 0, problem: 0, posted: 0, pending: 0, failed: 0, to_post: 0, to_retry: 0, ...counts },
  totals: { to_post: { base: 0, gst: 0, total: 0, tds: 0 }, all: { base: 0, gst: 0, total: 0, tds: 0 } }, ...over,
});
const BILLS = batch('bills1', 'bill', 'my_bills.xlsx', [doc(1, 'B-1')], { ready: 1, to_post: 1 });
const INVOICES = batch('inv1', 'invoice', 'my_invoices.xlsx', [doc(1, 'INV-1')], { ready: 1, to_post: 1 });
const FAILED = batch('bills1', 'bill', 'my_bills.xlsx', [doc(1, 'B-1', {
  status: 'failed', result: { message: 'Tally is in Educational mode: it accepts only the 1st, 2nd and 31st.', preview: { base: 1000, gst: 180, total: 1180 } },
})], { failed: 1, to_retry: 1 }, { status: 'done', tally_edu: true });

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../components/Common/useCompanies', () => ({ useCompanies: () => ({ companies: ['QA Co'], company: 'QA Co', setCompany: () => {} }), useTallyOnline: () => true }));
const served: Record<string, unknown> = {};
vi.mock('../services/api', () => {
  const api = {
    get: vi.fn((url: string) => Promise.resolve({ data: url === '/imports' ? { imports: [] } : served[url] ?? {} })),
    post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(),
  };
  return { api, default: api };
});

import { ImportPage } from '../pages/ImportPage';
import { api } from '../services/api';

const mount = (path = '/import') => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><ImportPage /></MemoryRouter>
  </QueryClientProvider>,
);
const checkFile = async (name: string) => {
  fireEvent.change(await screen.findByLabelText('Excel file'), { target: { files: [new File(['x'], name)] } });
  fireEvent.click(screen.getByRole('button', { name: 'Check the file' }));
  await screen.findByText(name);
};

describe('Import from Excel: tabs, failed rows and Educational mode', () => {
  beforeEach(() => { sessionStorage.clear(); vi.mocked(api.post).mockReset(); Object.keys(served).forEach((k) => delete served[k]); });

  it('each tab keeps its own import: switching to invoices and back shows the bills again', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ data: BILLS }).mockResolvedValueOnce({ data: INVOICES });
    mount();
    await checkFile('my_bills.xlsx');
    fireEvent.click(screen.getByRole('tab', { name: 'Sales invoices' }));
    expect(screen.queryByText('my_bills.xlsx')).toBeNull();
    await checkFile('my_invoices.xlsx');
    fireEvent.click(screen.getByRole('tab', { name: 'Supplier bills' }));
    expect(await screen.findByText('my_bills.xlsx')).toBeTruthy();                       // still there
    fireEvent.click(screen.getByRole('tab', { name: 'Sales invoices' }));
    expect(await screen.findByText('my_invoices.xlsx')).toBeTruthy();
  });

  it('a chosen file is kept per tab too', async () => {
    mount();
    fireEvent.change(await screen.findByLabelText('Excel file'), { target: { files: [new File(['x'], 'bills_draft.xlsx')] } });
    expect(screen.getByTestId('chosen-file').textContent).toContain('bills_draft.xlsx');
    fireEvent.click(screen.getByRole('tab', { name: 'Sales invoices' }));
    expect(screen.queryByTestId('chosen-file')).toBeNull();
    fireEvent.click(screen.getByRole('tab', { name: 'Supplier bills' }));
    expect(screen.getByTestId('chosen-file').textContent).toContain('bills_draft.xlsx');
  });

  it('the open import comes back after a page refresh, until it is closed', async () => {
    sessionStorage.setItem('tf_import_open|QA Co|bill', 'bills1');
    served['/imports/bills1'] = BILLS;
    const first = mount();
    expect(await screen.findByText('my_bills.xlsx')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Close/ }));
    expect(sessionStorage.getItem('tf_import_open|QA Co|bill')).toBeNull();
    first.unmount();
    mount();
    await screen.findByRole('button', { name: 'Check the file' });
    expect(screen.queryByText('my_bills.xlsx')).toBeNull();
  });

  it('a row Tally refused shows "Not posted" (not Ready), the reason, a retry button and the Educational-mode warning', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ data: FAILED });
    mount();
    await checkFile('my_bills.xlsx');
    const row = screen.getAllByTestId('import-row')[0];
    expect(within(row).getByText('Not posted')).toBeTruthy();
    expect(within(row).queryByText('Ready')).toBeNull();
    expect(row.textContent).toContain('Educational mode');
    expect(screen.getByTestId('tally-edu').textContent).toContain('only the 1st, 2nd and 31st');
    expect(screen.getByRole('button', { name: 'Try the 1 not posted again' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^Post \d/ })).toBeNull();                  // nothing new to post
  });
});
