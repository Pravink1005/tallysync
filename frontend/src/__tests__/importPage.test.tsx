import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

const doc = (id: number, ref: string, label: string, over: Record<string, unknown> = {}) => ({
  id, seq: id, rows: [id + 1], label, include: true, accept_new: false, status: 'waiting', postable: label === 'ready' || label === 'check',
  data: { date: '2026-12-0' + id, party: 'Blue Star', ref, gst_kind: 'intra', credit_days: null, lines: [{ row: id + 1, amount: 1000, gst_rate: 18, item: 'Rent', group: 'Indirect Expenses' }],
    tds: { mode: null, section: '', rate: null, reason: '' } },
  messages: label === 'problem' ? [{ level: 'problem', text: "Supplier 'Blue Str' is not in Tally. Did you mean: Blue Star?" }]
    : label === 'new' ? [{ level: 'new', text: "New customer 'Delhi Tech' will be created in Tally." }] : [],
  result: { preview: { base: 1000, gst: 180, total: 1180, party: 'Blue Star' } }, ...over,
});
const batch = (status: string, docs: unknown[], counts: Record<string, number>) => ({
  id: 'b1', company: 'QA Co', kind: 'bill', file_name: 'bills.xlsx', status, docs,
  counts: { total: 3, lines: 3, ready: 0, check: 0, new: 0, problem: 0, posted: 0, pending: 0, failed: 0, to_post: 0, ...counts },
  totals: { to_post: { base: 2000, gst: 360, total: 2360, tds: 0 }, all: { base: 3000, gst: 540, total: 3540, tds: 0 } },
});
const CHECKED = batch('checked', [doc(1, 'B-1', 'ready'), doc(2, 'B-2', 'check'), doc(3, 'B-3', 'problem')], { ready: 1, check: 1, problem: 1, to_post: 2 });
const HALF = batch('posting', [doc(1, 'B-1', 'ready', { status: 'posted', result: { voucher_no: '41' } }), doc(2, 'B-2', 'check'), doc(3, 'B-3', 'problem')], { posted: 1, problem: 1, to_post: 1 });
const DONE = batch('done', [doc(1, 'B-1', 'ready', { status: 'posted' }), doc(2, 'B-2', 'check', { status: 'posted' }), doc(3, 'B-3', 'problem')], { posted: 2, problem: 1 });

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ hasPermission: () => true }) }));
const toast = { success: vi.fn(), error: vi.fn() };
vi.mock('../context/ToastContext', () => ({ useToast: () => toast }));
vi.mock('../components/Common/useCompanies', () => ({ useCompanies: () => ({ companies: ['QA Co'], company: 'QA Co', setCompany: () => {} }), useTallyOnline: () => true }));
vi.mock('../services/api', () => {
  const api = {
    get: vi.fn((url: string) => Promise.resolve({ data: url === '/imports' ? { imports: [] } : { vendors: ['Blue Star'] } })),
    post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(),
  };
  return { api, default: api };
});

import { ImportPage } from '../pages/ImportPage';
import { api } from '../services/api';

const mount = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ImportPage /></MemoryRouter>
  </QueryClientProvider>,
);

const checkFile = async () => {
  mount();
  fireEvent.change(await screen.findByLabelText('Excel file'), { target: { files: [new File(['x'], 'bills.xlsx')] } });
  fireEvent.click(screen.getByRole('button', { name: 'Check the file' }));
  await screen.findByText(/bills\.xlsx/);
};

describe('Import from Excel', () => {
  beforeEach(() => { vi.mocked(api.post).mockReset(); vi.mocked(api.patch).mockReset(); vi.mocked(api.put).mockReset(); vi.mocked(api.delete).mockReset(); });

  it('uploads the file, shows each bill with its label, and a Problem cannot be ticked', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ data: CHECKED });
    await checkFile();
    const form = vi.mocked(api.post).mock.calls[0][1] as FormData;
    expect([form.get('kind'), form.get('company')]).toEqual(['bill', 'QA Co']);
    const rows = screen.getAllByTestId('import-row');
    expect(rows.map((r) => within(r).getAllByText(/Ready|Check|Problem/)[0].textContent)).toEqual(['Ready', 'Check', 'Problem']);
    expect(rows[2].textContent).toContain('Did you mean: Blue Star');
    expect(within(rows[2]).queryByRole('checkbox')).toBeNull();
    expect(screen.getByTestId('to-post').textContent).toContain('2 bill(s) to post');
  });

  it('Edit saves the fix and the bill is checked again', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ data: CHECKED });
    vi.mocked(api.patch).mockResolvedValueOnce({ data: { ...CHECKED, docs: [CHECKED.docs[0], CHECKED.docs[1], doc(3, 'B-3', 'ready')] } });
    await checkFile();
    fireEvent.click(screen.getByRole('button', { name: 'Edit B-3' }));
    const box = screen.getByRole('dialog', { name: 'Edit bill' });
    fireEvent.change(within(box).getByLabelText('Supplier'), { target: { value: 'Blue Star' } });
    fireEvent.click(within(box).getByRole('button', { name: 'Save and check again' }));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/imports/b1/docs/3', expect.objectContaining({ data: expect.objectContaining({ party: 'Blue Star', ref: 'B-3' }) })));
    await waitFor(() => expect(screen.getAllByTestId('import-row')[2].textContent).toContain('Ready'));
  });

  it('posts a few at a time until done, then offers the result file and Undo', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({ data: CHECKED }).mockResolvedValueOnce({ data: HALF }).mockResolvedValueOnce({ data: DONE });
    await checkFile();
    fireEvent.click(screen.getByRole('button', { name: 'Post 2 to Tally' }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('Import finished', expect.stringContaining('2 bill(s) posted')));
    expect(vi.mocked(api.post).mock.calls.slice(1).map((c) => c[0])).toEqual(['/imports/b1/post', '/imports/b1/post']);
    expect(screen.getByRole('button', { name: /Result file/ })).toBeTruthy();
    vi.mocked(api.delete).mockResolvedValueOnce({ data: { ...DONE, status: 'undone', undo: { deleted: 2, kept: [] } } });
    fireEvent.click(screen.getByRole('button', { name: /Undo this import/ }));
    const box = screen.getByRole('dialog', { name: 'Undo this import?' });
    expect(box.textContent).toContain('Every bill this file posted (2)');
    fireEvent.click(within(box).getByRole('button', { name: 'Yes, delete 2 from Tally' }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/imports/b1', { data: { reason: '' } }));
    expect(await screen.findByText('This import was undone.')).toBeTruthy();
  });

  it('a new supplier is decided once in New names: use a similar name, or create it with group and PAN', async () => {
    const nn = { key: 'party|ravi steels', kind: 'party', name: 'Ravi Steels', similar: ['Ravi Steel Traders'], lookalike: '', docs: 2 };
    const NEW = { ...batch('checked', [doc(1, 'RS-1', 'new'), doc(2, 'RS-2', 'new')], { new: 2 }), new_names: [nn], party_groups: ['Sundry Creditors', 'Local Suppliers'] };
    vi.mocked(api.post).mockResolvedValueOnce({ data: NEW });
    vi.mocked(api.put).mockResolvedValue({ data: NEW });
    await checkFile();
    const row = screen.getByTestId('new-name');
    expect(row.textContent).toContain('in 2 bills');
    fireEvent.click(within(row).getByRole('button', { name: 'Use “Ravi Steel Traders”' }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/imports/b1/names', { kind: 'party', name: 'Ravi Steels', action: 'use', use: 'Ravi Steel Traders' }));
    fireEvent.change(within(row).getByLabelText('Group for Ravi Steels'), { target: { value: 'Local Suppliers' } });
    fireEvent.change(within(row).getByLabelText('PAN of Ravi Steels'), { target: { value: 'aaacr1234c' } });
    fireEvent.click(within(row).getByRole('button', { name: 'Create “Ravi Steels” in Tally' }));
    await waitFor(() => expect(api.put).toHaveBeenLastCalledWith('/imports/b1/names',
      { kind: 'party', name: 'Ravi Steels', action: 'create', group: 'Local Suppliers', pan: 'AAACR1234C', confirm_similar: false }));
  });

  it('a look-alike name can be created only after confirming it is different', async () => {
    const nn = { key: 'party|sharma stationer', kind: 'party', name: 'Sharma Stationer', similar: ['Sharma Stationers'], lookalike: 'Sharma Stationers', docs: 1 };
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...batch('checked', [doc(1, 'S-1', 'new')], { new: 1 }), new_names: [nn], party_groups: ['Sundry Creditors'] } });
    await checkFile();
    const row = screen.getByTestId('new-name');
    const create = within(row).getByRole('button', { name: 'Create “Sharma Stationer” in Tally' }) as HTMLButtonElement;
    expect(create.disabled).toBe(true);
    fireEvent.click(within(row).getByLabelText(/Yes, this is a different supplier/));
    expect(create.disabled).toBe(false);
  });
  it('Create all makes every name with nothing like it in one click, after a confirm; two spellings are joined first', async () => {
    const p = (name: string, over: Record<string, unknown> = {}) => ({ key: `party|${name.toLowerCase()}`, kind: 'party', name, similar: [], lookalike: '', docs: 1, twins: [], ...over });
    const nn = [p('Kaveri Agencies'), p('Zenith Plastics'), p('AADHITH.M', { twins: ['Aadhith M'] }), p('Aadhith M', { twins: ['AADHITH.M'] }),
      p('Ravi Steels', { similar: ['Ravi Steel Traders'] })];
    const NEW = { ...batch('checked', [doc(1, 'K-1', 'new')], { new: 5 }), new_names: nn, party_groups: ['Sundry Creditors', 'Local Suppliers'] };
    vi.mocked(api.post).mockResolvedValueOnce({ data: NEW });
    vi.mocked(api.put).mockResolvedValue({ data: { ...NEW, created_names: 2 } });
    await checkFile();
    const bar = screen.getByTestId('create-all');
    expect(bar.textContent).toContain('2 new suppliers have no similar name');
    expect(bar.textContent).toContain('3 other names look like a name in Tally or in this file');
    fireEvent.change(within(bar).getByLabelText('Group for all'), { target: { value: 'Local Suppliers' } });
    fireEvent.click(within(bar).getByRole('button', { name: 'Create all 2 in Tally' }));
    const ask = within(bar).getByRole('dialog');
    expect(ask.textContent).toContain('Create 2 suppliers under Local Suppliers?');
    expect(ask.textContent).toContain('Kaveri Agencies, Zenith Plastics');
    expect(api.put).not.toHaveBeenCalled();                                       // nothing before the confirm
    fireEvent.click(within(ask).getByRole('button', { name: 'Yes, create 2' }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/imports/b1/names/all', { group: 'Local Suppliers' }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('2 new names will be created in Tally', expect.any(String)));
    const twin = screen.getAllByTestId('twins')[0];
    fireEvent.click(within(twin).getByRole('button', { name: 'Write it as “Aadhith M”' }));
    await waitFor(() => expect(api.put).toHaveBeenLastCalledWith('/imports/b1/names', { kind: 'party', name: 'AADHITH.M', action: 'merge', use: 'Aadhith M' }));
  });

  it('allows skipping a Problem duplicate row and restoring it again', async () => {
    const SKIPPED = batch('checked', [doc(1, 'B-1', 'ready'), doc(2, 'B-2', 'check'), doc(3, 'B-3', 'problem', { status: 'skipped', postable: false, include: false })], { ready: 1, check: 1, problem: 0, skipped: 1, to_post: 2 });
    vi.mocked(api.post).mockResolvedValueOnce({ data: CHECKED });
    vi.mocked(api.patch).mockResolvedValueOnce({ data: SKIPPED }).mockResolvedValueOnce({ data: CHECKED });
    await checkFile();

    fireEvent.click(screen.getByRole('button', { name: 'Skip B-3' }));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/imports/b1/docs/3', { skip: true }));
    expect(await screen.findByText('Skipped')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Restore B-3' }));
    await waitFor(() => expect(api.patch).toHaveBeenLastCalledWith('/imports/b1/docs/3', { skip: false }));
  });
});
