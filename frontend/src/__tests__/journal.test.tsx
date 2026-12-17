import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

const authState = {
  role: 'admin' as 'admin' | 'customer',
  username: 'admin',
  perms: new Set<string>(['journal']),
  company: 'QA Co',
};

const toastState = {
  success: vi.fn(),
  error: vi.fn(),
};

let healthOnline = true;
let journalsList: any[] = [];

vi.mock('../context/ToastContext', () => ({ useToast: () => toastState }));
vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    user: { role: authState.role, username: authState.username },
    isAdmin: () => authState.role === 'admin',
    selectedCompany: authState.company,
    setSelectedCompany: (c: string) => {
      authState.company = c;
    },
    hasPermission: (p: string) => authState.perms.has(p),
  }),
}));

vi.mock('../services/api', () => {
  const get = vi.fn(async (url: string) => {
    if (url === '/companies') return { data: ['QA Co'] };
    if (url === '/health') return { data: { tally_online: healthOnline, tally_host: 'localhost', tally_port: 9000 } };
    if (url === '/masters') {
      return {
        data: {
          company: 'QA Co',
          vendors: ['Kumar Supplies'],
          customers: ['Meena Traders'],
          bank_ledgers: ['Canara Bank'],
          cash_ledgers: ['Cash'],
          all_ledgers: [
            'Depreciation',
            'Furniture & Fixtures',
            'Canara Bank',
            'Cash',
            'Kumar Supplies',
            'Meena Traders',
            'Salaries',
            'Salary Payable',
          ],
          ledger_groups: {
            Depreciation: 'Indirect Expenses',
            'Furniture & Fixtures': 'Fixed Assets',
            'Canara Bank': 'Bank Accounts',
            Cash: 'Cash-in-Hand',
            'Kumar Supplies': 'Sundry Creditors',
            'Meena Traders': 'Sundry Debtors',
            Salaries: 'Indirect Expenses',
            'Salary Payable': 'Current Liabilities',
          },
          entry_groups: ['Indirect Expenses', 'Fixed Assets', 'Current Liabilities'],
          groups: ['Indirect Expenses', 'Fixed Assets', 'Current Liabilities', 'Bank Accounts', 'Cash-in-Hand'],
          fixed_assets: ['Furniture & Fixtures'],
        },
      };
    }
    if (url === '/journals') return { data: { items: journalsList } };
    return { data: {} };
  });
  const api = { get, post: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { JournalPage } from '../pages/JournalPage';
import { api } from '../services/api';

const renderPage = () =>
  render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <JournalPage />
      </QueryClientProvider>
    </MemoryRouter>,
  );

describe('Journal (F7) page', () => {
  beforeEach(() => {
    authState.role = 'admin';
    authState.username = 'admin';
    authState.perms = new Set(['journal']);
    healthOnline = true;
    journalsList = [];
    vi.mocked(api.post).mockReset();
    vi.mocked(api.delete).mockReset();
    toastState.success.mockReset();
    toastState.error.mockReset();
  });

  it('blocks users without the journal permission', () => {
    authState.perms = new Set(['add_bill']);
    renderPage();
    expect(screen.getByRole('alert').textContent).toContain('do not have permission');
  });

  it('applies Depreciation preset, auto-balances Cr, and submits balanced entry', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({
      data: {
        id: 'j1',
        company: 'QA Co',
        master_id: '701',
        date: '2026-11-25',
        reference: 'JV-01',
        narration: 'Monthly dep',
        total: 15000,
        dr: [{ side: 'Dr', ledger: 'Depreciation', amount: 15000 }],
        cr: [{ side: 'Cr', ledger: 'Furniture & Fixtures', amount: 15000 }],
        attachments: [],
        created_by: 'admin',
        created_at: '2026-11-25',
        undone: false,
      },
    });

    renderPage();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Depreciation' })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: 'Depreciation' }));

    expect((screen.getByLabelText('Line 1 ledger') as HTMLInputElement).value).toBe('Depreciation');
    expect((screen.getByLabelText('Line 2 ledger') as HTMLInputElement).value).toBe('Furniture & Fixtures');

    const submitBtn = () => screen.getByRole('button', { name: /Post Journal to Tally/i }) as HTMLButtonElement;
    expect(submitBtn().disabled).toBe(true);

    // Fill Dr 15000 -> one-click auto-balance button fills Cr 15000.00
    fireEvent.change(screen.getByLabelText('Line 1 amount'), { target: { value: '15000' } });
    expect(submitBtn().disabled).toBe(true);
    fireEvent.click(screen.getByTestId('fill-balance-1'));
    expect((screen.getByLabelText('Line 2 amount') as HTMLInputElement).value).toBe('15000.00');
    expect(screen.getByTestId('balance-status').textContent).toContain('Balanced');
    await waitFor(() => expect(submitBtn().disabled).toBe(false));

    fireEvent.change(screen.getByLabelText('Reference'), { target: { value: 'JV-01' } });
    fireEvent.click(submitBtn());

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        '/journals',
        expect.objectContaining({
          company: 'QA Co',
          reference: 'JV-01',
          lines: [
            { side: 'Dr', ledger: 'Depreciation', amount: 15000 },
            { side: 'Cr', ledger: 'Furniture & Fixtures', amount: 15000 },
          ],
        }),
      ),
    );
    expect((await screen.findByTestId('journal-saved-banner')).textContent).toContain('MasterID 701');
  });

  it('shows warning and keeps submit disabled for Bank/Cash/Party ledgers and offline Tally', async () => {
    healthOnline = false;
    renderPage();

    expect((await screen.findByRole('status')).textContent).toContain('Tally Prime is offline');

    fireEvent.change(screen.getByLabelText('Line 1 ledger'), { target: { value: 'Canara Bank' } });
    fireEvent.change(screen.getByLabelText('Line 2 ledger'), { target: { value: 'Salaries' } });
    fireEvent.change(screen.getByLabelText('Line 1 amount'), { target: { value: '500' } });
    fireEvent.change(screen.getByLabelText('Line 2 amount'), { target: { value: '500' } });
    fireEvent.change(screen.getByLabelText('Narration'), { target: { value: 'Test' } });

    expect(screen.getByRole('alert').textContent).toContain('Bank Accounts');
    expect((screen.getByRole('button', { name: /Post Journal to Tally/i }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('opens Recent Journals drawer and deletes via ConfirmDeleteModal', async () => {
    journalsList = [
      {
        id: 'j-undo-1',
        company: 'QA Co',
        master_id: '888',
        date: '2026-11-25',
        reference: 'JV-88',
        narration: 'Audit fee accrual',
        total: 5000,
        dr: [{ side: 'Dr', ledger: 'Audit Fees', amount: 5000 }],
        cr: [{ side: 'Cr', ledger: 'Audit Fee Payable', amount: 5000 }],
        attachments: ['att-1'],
        created_by: 'admin',
        created_at: '2026-11-25',
        undone: false,
      },
    ];
    vi.mocked(api.delete).mockResolvedValueOnce({ data: { message: 'Removed from Tally' } });

    renderPage();
    await waitFor(() => expect(screen.getByTestId('open-recent-journals')).toBeTruthy());
    fireEvent.click(screen.getByTestId('open-recent-journals'));

    expect(await screen.findByTestId('recent-journal-j-undo-1')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Undo journal j-undo-1' }));

    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Wrong amount' } });
    fireEvent.click(screen.getByRole('button', { name: 'Delete from Tally' }));

    await waitFor(() =>
      expect(api.delete).toHaveBeenCalledWith('/journals/j-undo-1', {
        data: { company: 'QA Co', reason: 'Wrong amount' },
      }),
    );
  });

  it('requires 2+ chars in narration and disables Undo for another clerk', async () => {
    journalsList = [
      {
        id: 'j-admin-1',
        company: 'QA Co',
        master_id: '900',
        date: '2026-11-25',
        reference: 'JV-90',
        narration: 'Admin entry',
        total: 1000,
        dr: [{ side: 'Dr', ledger: 'Audit Fees', amount: 1000 }],
        cr: [{ side: 'Cr', ledger: 'Audit Fee Payable', amount: 1000 }],
        attachments: [],
        created_by: 'admin',
        created_at: '2026-11-25',
        undone: false,
      },
    ];
    authState.role = 'customer';
    authState.username = 'clerk_b';
    renderPage();

    fireEvent.change(screen.getByLabelText('Line 1 ledger'), { target: { value: 'Depreciation' } });
    fireEvent.change(screen.getByLabelText('Line 2 ledger'), { target: { value: 'Furniture & Fixtures' } });
    fireEvent.change(screen.getByLabelText('Line 1 amount'), { target: { value: '1000' } });
    fireEvent.change(screen.getByLabelText('Line 2 amount'), { target: { value: '1000' } });
    fireEvent.change(screen.getByLabelText('Narration'), { target: { value: 'x' } });

    await waitFor(() => expect(screen.getByTestId('missing-hint').textContent).toContain('at least 2 characters'));
    expect((screen.getByRole('button', { name: /Post Journal to Tally/i }) as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByTestId('open-recent-journals'));
    const undoBtn = (await screen.findByRole('button', { name: 'Undo journal j-admin-1' })) as HTMLButtonElement;
    expect(undoBtn.disabled).toBe(true);
  });

  it('copies a posted Journal into the form from Recent Journals', async () => {
    journalsList = [
      {
        id: 'j-copy-1',
        company: 'QA Co',
        master_id: '777',
        date: '2026-11-25',
        reference: 'JV-DEP-NOV',
        narration: 'Monthly depreciation batch',
        total: 15000,
        dr: [{ side: 'Dr', ledger: 'Depreciation', amount: 15000 }],
        cr: [{ side: 'Cr', ledger: 'Furniture & Fixtures', amount: 15000 }],
        attachments: [],
        created_by: 'admin',
        created_at: '2026-11-25',
        undone: false,
      },
    ];
    renderPage();

    await waitFor(() => expect(screen.getByTestId('open-recent-journals')).toBeTruthy());
    fireEvent.click(screen.getByTestId('open-recent-journals'));
    fireEvent.click(await screen.findByRole('button', { name: 'Copy journal j-copy-1 to form' }));

    await waitFor(() => expect((screen.getByLabelText('Reference') as HTMLInputElement).value).toBe('JV-DEP-NOV'));
    expect((screen.getByLabelText('Line 1 ledger') as HTMLInputElement).value).toBe('Depreciation');
    expect((screen.getByLabelText('Line 1 amount') as HTMLInputElement).value).toBe('15000');
    expect((screen.getByLabelText('Line 2 ledger') as HTMLInputElement).value).toBe('Furniture & Fixtures');
    expect((screen.getByLabelText('Line 2 amount') as HTMLInputElement).value).toBe('15000');
    expect((screen.getByLabelText('Narration') as HTMLTextAreaElement).value).toBe('Monthly depreciation batch');
    expect(screen.getByTestId('balance-status').textContent).toContain('Balanced');
  });
});
