import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

const { toastError } = vi.hoisted(() => ({ toastError: vi.fn() }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ selectedCompany: 'QA Co', setSelectedCompany: () => {}, hasPermission: () => true }) }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: toastError, addToast: vi.fn() }) }));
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
import { lineTotals, linesProblem, toPayload } from '../components/Bills/BillLines';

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

  it('GST included: the typed amounts hold the GST and the bill total is exactly what was typed', () => {
    const lines = [{ item: 'Steel', group: 'Purchase Accounts', amount: '1180', rate: '18' }, { item: 'Freight', group: 'Direct Expenses', amount: '100', rate: '18' }];
    expect(lineTotals(lines, true)).toEqual({ base: 1084.75, gst: 195.25, total: 1280 });
    expect(toPayload(lines, true)).toEqual([
      { item: 'Steel', group: 'Purchase Accounts', amount: 1000, gst_rate: 18, gst_amount: 180 },
      { item: 'Freight', group: 'Direct Expenses', amount: 84.75, gst_rate: 18, gst_amount: 15.25 }]);
  });

  it('the lines have GST included / extra, the state choice and a drop-down of Tally groups', async () => {
    mount();
    fireEvent.click(await screen.findByRole('button', { name: '+ Several items or GST rates' }));
    const box = screen.getByTestId('bill-lines');
    fireEvent.change(within(box).getByLabelText('Line 1 amount'), { target: { value: '1180' } });
    fireEvent.change(within(box).getByLabelText('Line 2 amount'), { target: { value: '118' } });
    expect(screen.getByTestId('multi-total').textContent).toBe('1531.64');      // extra: GST on top
    fireEvent.click(within(box).getByRole('radio', { name: 'GST is included' }));
    expect(screen.getByTestId('multi-total').textContent).toBe('1298');
    expect(box.textContent).toContain('Amount with GST');
    fireEvent.click(within(box).getByRole('radio', { name: 'Other state: IGST' }));
    expect(screen.getByTestId('preview-entry-igst').textContent).toContain('198');
    const group = within(box).getByLabelText('Line 1 group') as HTMLInputElement;
    fireEvent.focus(group);                                                    // the whole list opens
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(expect.arrayContaining(['Fixed Assets', 'Indirect Expenses', 'Purchase Accounts', 'Secured Loans']));
    fireEvent.change(group, { target: { value: 'Site Materials' } });          // a new one is just typed
    expect(group.value).toBe('Site Materials');
    expect(screen.getByRole('listbox').textContent).toContain('New: "Site Materials"');
  });

  it('a line can have its own GST %', async () => {
    mount();
    fireEvent.click(await screen.findByRole('button', { name: '+ Several items or GST rates' }));
    const box = screen.getByTestId('bill-lines');
    fireEvent.change(within(box).getByLabelText('Line 1 amount'), { target: { value: '1000' } });
    fireEvent.change(within(box).getByLabelText('Line 1 GST'), { target: { value: '__custom__' } });
    fireEvent.change(within(box).getByLabelText('Line 1 GST'), { target: { value: '3' } });
    expect(screen.getByTestId('multi-total').textContent).toBe('1030');
    fireEvent.click(within(box).getByRole('button', { name: 'Choose preset GST rate line 1' }));
    expect(within(box).getByLabelText('Line 1 GST').tagName).toBe('SELECT');
    const lines = [{ item: 'Gold', group: 'Fixed Assets', amount: '1000', rate: '', customRate: true }, { item: 'Box', group: 'Fixed Assets', amount: '10', rate: '18' }];
    expect(linesProblem(lines)).toBe('Line 1: type the GST % (0 to 100).');
    expect(toPayload([{ ...lines[0], rate: '0.25' }])[0].gst_rate).toBe(0.25);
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
    const dlg = await screen.findByRole('dialog');
    expect(dlg.textContent).toContain('Steel rods, Freight');
    expect(dlg.textContent).toContain('Purchase Accounts');
  });

  it('single-item bill rejects invalid or empty custom GST % cleanly', async () => {
    toastError.mockClear();
    vi.mocked(api.post).mockClear();
    mount();
    fireEvent.change(await screen.findByPlaceholderText(/Type or select supplier/), { target: { value: 'Blue Star' } });
    fireEvent.change(screen.getByPlaceholderText('e.g. INV-2026-001'), { target: { value: 'CST-1' } });
    fireEvent.change(screen.getByPlaceholderText('0.00'), { target: { value: '1000' } });
    fireEvent.change(screen.getByLabelText('GST (%)'), { target: { value: 'custom' } });
    fireEvent.click(screen.getByRole('button', { name: /Save Bill to QA Co/ }));
    expect(toastError).toHaveBeenCalledWith('GST (%)', expect.stringContaining('custom GST rate'));
    expect(api.post).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Custom GST rate'), { target: { value: '150' } });
    fireEvent.click(screen.getByRole('button', { name: /Save Bill to QA Co/ }));
    expect(toastError).toHaveBeenCalledTimes(2);
    expect(api.post).not.toHaveBeenCalled();
  });
});
