import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

// The masters of the company: two real banks in Tally; `banks` still carries an old made-up name to prove it is not used
const state = { bank_ledgers: ['Canara Bank', 'Canara OD'] as string[] };
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ selectedCompany: 'QA Co', setSelectedCompany: () => {}, hasPermission: () => true }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn(), addToast: vi.fn() }) }));
vi.mock('../components/Attachments/attachments', async (orig) => ({ ...(await orig<object>()), uploadFiles: vi.fn(), useRefreshAttachments: () => () => {} }));
vi.mock('../services/api', () => {
  const get = (url: string) => Promise.resolve({
    data: url === '/companies' ? ['QA Co']
      : url.startsWith('/masters') ? { company: 'QA Co', vendors: ['Blue Star'], items: [], banks: ['HDFC Bank', ...state.bank_ledgers], bank_ledgers: state.bank_ledgers, cash_ledgers: ['Cash'],
          bank_balances: Object.fromEntries(state.bank_ledgers.map((n) => [n, 5000])) }
        : url.startsWith('/bills/unpaid') ? { items: [], total: 0 }
          : url.startsWith('/reports/to-pay/tds-month') ? { company: 'QA Co', month: '2026-11', total: 500, lines: [], pending: 0, due_date: '2026-12-07', paid: false }
            : {},
  });
  const api = { get, post: vi.fn(), put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { PayBillPage } from '../pages/PayBillPage';
import { PayTdsModal } from '../components/Tds/PayTdsModal';

const wrap = (ui: React.ReactElement) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>,
);
const optionsOf = (el: HTMLElement) => Array.from((el as HTMLSelectElement).options).map((o) => o.textContent);

describe('Only the banks that exist in Tally are offered', () => {
  it('Pay Bill lists only the company\'s banks and does not pick one by itself when there are several', async () => {
    state.bank_ledgers = ['Canara Bank', 'Canara OD'];
    wrap(<PayBillPage />);
    const sel = await screen.findByLabelText('Pay from (bank)') as HTMLSelectElement;
    await waitFor(() => expect(optionsOf(sel)).toEqual(['Choose the bank', 'Canara Bank', 'Canara OD']));
    expect(sel.value).toBe('');                                                   // no "Canara Bank" chosen for you
    expect(optionsOf(sel)).not.toContain('HDFC Bank');
  });

  it('Pay Bill picks the bank when the company has only one, and says so when it has none', async () => {
    state.bank_ledgers = ['Axis Bank'];
    const first = wrap(<PayBillPage />);
    const sel = await screen.findByLabelText('Pay from (bank)') as HTMLSelectElement;
    await waitFor(() => expect(sel.value).toBe('Axis Bank'));
    expect(screen.getByTestId('bank-balance').textContent).toContain('Balance in Tally: ₹5,000.00');
    first.unmount();
    state.bank_ledgers = [];
    wrap(<PayBillPage />);
    const none = await screen.findByLabelText('Pay from (bank)') as HTMLSelectElement;
    await waitFor(() => expect(optionsOf(none)).toEqual(['No bank ledger in Tally: use Add Bank']));
  });

  it('Pay Bill opened from bank reconciliation picks the bank it was given, among several', async () => {
    state.bank_ledgers = ['Canara Bank', 'Canara OD'];
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/pay-bill?company=QA+Co&amount=236000&utr=NEFT99887766&bank=Canara+OD']}><PayBillPage /></MemoryRouter>
    </QueryClientProvider>);
    const sel = await screen.findByLabelText('Pay from (bank)') as HTMLSelectElement;
    await waitFor(() => expect(sel.value).toBe('Canara OD'));
    expect(screen.getByDisplayValue('NEFT99887766')).toBeTruthy();
  });

  it('Pay TDS offers only the company\'s banks', async () => {
    state.bank_ledgers = ['Canara Bank'];
    wrap(<PayTdsModal company="QA Co" month="2026-11" label="Nov 2026" onClose={() => {}} onDone={() => {}} />);
    const sel = await screen.findByLabelText('Bank');
    await waitFor(() => expect(optionsOf(sel)).toEqual(['Canara Bank']));
  });
});
