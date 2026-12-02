import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ selectedCompany: 'QA Co', setSelectedCompany: () => {}, hasPermission: () => true }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn(), addToast: vi.fn() }) }));
vi.mock('../components/Attachments/attachments', async (orig) => ({ ...(await orig<object>()), uploadFiles: vi.fn(), useRefreshAttachments: () => () => {} }));
vi.mock('../components/Tds/useTds', () => ({ useTdsSettings: () => ({ data: { enabled: false } }) }));
vi.mock('../services/api', () => {
  const get = (url: string) => Promise.resolve({
    data: url === '/companies' ? ['QA Co'] : url.startsWith('/masters') ? { vendors: ['Blue Star'], items: ['Steel rods'], groups: ['Purchase Accounts'] }
      : url.startsWith('/bills/unpaid') ? { items: [], total: 0 } : url.startsWith('/settings/credit-days') ? { default: 30, suppliers: {} } : {},
  });
  const post = vi.fn(() => Promise.resolve({ data: { success: true, voucher_no: '9' } }));
  const api = { get, post, put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { AddBillPage } from '../pages/AddBillPage';
import api from '../services/api';
import { lineTotals, linesProblem } from '../components/Bills/BillLines';

const mount = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><AddBillPage /></MemoryRouter>
  </QueryClientProvider>,
);

describe('Add Bill: a bill of several lines', () => {
  it('works out the total and GST of the lines', () => {
    const lines = [{ item: 'Steel', group: 'Purchase Accounts', amount: '60000', rate: '18' }, { item: 'Freight', group: 'Direct Expenses', amount: '20000', rate: '5' }];
    expect(lineTotals(lines)).toEqual({ base: 80000, gst: 11800, total: 91800 });
    expect(linesProblem(lines)).toBe('');
    expect(linesProblem([lines[0], { ...lines[1], amount: '' }])).toBe('Line 2: type the amount before GST.');
    expect(linesProblem([lines[0]])).toContain('at least two lines');
  });

  it('switches to lines, shows each line in the Tally preview and posts the lines', async () => {
    mount();
    fireEvent.click(await screen.findByRole('button', { name: '+ Several items or GST rates' }));
    const box = screen.getByTestId('bill-lines');
    fireEvent.change(within(box).getByLabelText('Line 1 item'), { target: { value: 'Steel rods' } });
    fireEvent.change(within(box).getByLabelText('Line 1 group'), { target: { value: 'Purchase Accounts' } });
    fireEvent.change(within(box).getByLabelText('Line 1 amount'), { target: { value: '60000' } });
    fireEvent.change(within(box).getByLabelText('Line 2 item'), { target: { value: 'Freight' } });
    fireEvent.change(within(box).getByLabelText('Line 2 group'), { target: { value: 'Direct Expenses' } });
    fireEvent.change(within(box).getByLabelText('Line 2 amount'), { target: { value: '20000' } });
    fireEvent.change(within(box).getByLabelText('Line 2 GST'), { target: { value: '5' } });
    expect(screen.getByTestId('multi-total').textContent).toBe('91800');
    expect(screen.getAllByTestId('preview-entry-item').map((e) => e.textContent)).toEqual([
      expect.stringContaining('Steel rods'), expect.stringContaining('Freight')]);
    expect(screen.getByTestId('preview-entry-cgst').textContent).toContain('5,900');
    fireEvent.change(screen.getByPlaceholderText(/Type or select supplier/), { target: { value: 'Blue Star' } });
    fireEvent.change(screen.getByPlaceholderText('e.g. INV-2026-001'), { target: { value: 'ML-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Save Bill to QA Co/ }));
    await waitFor(() => expect(api.post).toHaveBeenCalled());
    const body = vi.mocked(api.post).mock.calls[0][1] as Record<string, unknown>;
    expect(body).toMatchObject({
      vendor: 'Blue Star', ref: 'ML-1', amount: 91800, gst_amount: 11800, gst_kind: 'intra', item: 'Steel rods', group: 'Purchase Accounts',
      lines: [{ item: 'Steel rods', group: 'Purchase Accounts', amount: 60000, gst_rate: 18 }, { item: 'Freight', group: 'Direct Expenses', amount: 20000, gst_rate: 5 }],
    });
  });
});
