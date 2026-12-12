import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ user: { role: 'admin' } }) }));
vi.mock('../services/api', () => {
  const get = () => Promise.resolve({ data: { company: 'QA Co', customers: ['Meena Traders'], vendors: ['Kumar And Co'], bank_ledgers: ['Canara Bank'],
    all_ledgers: ['Canara Bank', 'Cash', 'Kumar And Co', 'Loan from HDFC', 'Meena Traders', 'Rent'], ledger_groups: { Rent: 'Indirect Expenses' }, items: [], banks: [], cash_ledgers: [] } });
  const api = { get, post: vi.fn(), put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { DirectEntryForm, NoBillTick } from '../components/Entry/DirectEntryForm';
import { TypeOrPick } from '../components/Common/TypeOrPick';
import { api } from '../services/api';

const show = (direction: 'in' | 'out') => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <DirectEntryForm company="QA Co" direction={direction} /></QueryClientProvider>);
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const ready = () => waitFor(() => expect((screen.getByLabelText('Into bank account') as HTMLSelectElement).value).toBe('Canara Bank'));

describe('Money with no invoice / bill', () => {
  beforeEach(() => { vi.mocked(api.post).mockReset(); vi.restoreAllMocks(); });

  it('warns that there is no invoice, asks again, and posts to the chosen ledger', async () => {
    const ask = vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { message: 'Receipt of Rs. 500,000.00 saved in Tally: Loan from HDFC' } });
    show('in');
    expect(screen.getByTestId('no-doc-alert').textContent).toContain('There is no invoice for this entry');
    await ready();
    type('Received from (ledger)', 'Loan from HDFC');
    type('UTR / reference number', '612345678901');
    type('Amount (₹)', '500000');
    fireEvent.click(screen.getByRole('button', { name: 'Save receipt without invoice' }));
    expect(ask.mock.calls[0][0]).toContain('There is NO INVOICE');
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/banking/direct-entry', expect.objectContaining(
      { company: 'QA Co', direction: 'in', ledger: 'Loan from HDFC', amount: 500000, mode: 'UPI', bank_account: 'Canara Bank', reference: '612345678901', new_group: '' })));
    expect((await screen.findByRole('status')).textContent).toContain('saved in Tally');
  });

  it('saying No to the warning posts nothing; a new ledger needs its group; a customer is refused', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    show('in');
    await ready();
    type('Received from (ledger)', 'Meena Traders');
    type('UTR / reference number', '612345678901');
    type('Amount (₹)', '100');
    fireEvent.click(screen.getByRole('button', { name: 'Save receipt without invoice' }));
    expect(screen.getAllByRole('alert').at(-1)!.textContent).toContain('Against an invoice');
    type('Received from (ledger)', 'Loan from SBI');
    fireEvent.click(screen.getByRole('button', { name: 'Save receipt without invoice' }));
    expect(screen.getAllByRole('alert').at(-1)!.textContent).toContain('choose the Tally group');
    type('Tally group *', 'Loans (Liability)');
    fireEvent.click(screen.getByRole('button', { name: 'Save receipt without invoice' }));
    expect(window.confirm).toHaveBeenCalled();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('on Pay a Bill it is one box: the tick under "what is it for", the voucher preview beside it', async () => {
    const untick = vi.fn();
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <DirectEntryForm company="QA Co" direction="out" tick={<NoBillTick checked onChange={untick} />} /></QueryClientProvider>);
    await waitFor(() => expect(screen.getByTestId('direct-preview').textContent).toContain('Canara Bank'));
    type('What is it for? (ledger)', 'Rent');
    expect((screen.getByLabelText('Tally group *') as HTMLInputElement).value).toBe('Indirect Expenses');     // read from Tally
    type('Amount (₹)', '5000');
    expect(screen.getByTestId('direct-preview').textContent).toContain('Rent');
    expect(screen.getByTestId('direct-preview').textContent).toContain('5,000');
    expect(screen.getAllByTestId('group-tag').map((e) => e.textContent)).toEqual(['Indirect Expenses', 'Bank Accounts']);   // ledger and bank, each with its group
    fireEvent.click(screen.getByRole('checkbox', { name: /I have no bill/ }));
    expect(untick).toHaveBeenCalledWith(false);
  });

  it('choosing the Tally group offers its ledgers; a name from the list brings its group; a new name can be typed', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { message: 'Payment saved in Tally' } });
    show('out');
    await waitFor(() => expect(screen.getByLabelText('From bank account')).toBeTruthy());
    const offered = () => {
      const box = screen.getByLabelText('Paid for (ledger)');
      fireEvent.focus(box);
      const names = Array.from(box.parentElement!.querySelectorAll('[role="option"]')).map((o) => o.textContent);
      fireEvent.blur(box);
      return names;
    };
    const groupBox = () => (screen.getByLabelText('Tally group *') as HTMLInputElement).value;
    type('Tally group *', 'Indirect Expenses');
    expect(offered()).toEqual(expect.arrayContaining(['Rent', 'Salaries', 'Bank Charges']));
    expect(offered()).not.toContain('Term Loan');
    type('Tally group *', '');
    type('Paid for (ledger)', 'Vehicle Loan');                 // from the list, not yet in Tally
    expect(groupBox()).toBe('Loans (Liability)');
    fireEvent.click(screen.getByRole('radio', { name: 'Cash' }));
    type('Amount (₹)', '900');
    fireEvent.click(screen.getByRole('button', { name: 'Save payment without bill' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/banking/direct-entry', expect.objectContaining({ ledger: 'Vehicle Loan', new_group: 'Loans (Liability)' })));
  });

  it('a new Tally group is just typed; it goes under Indirect Expenses unless changed', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { message: 'Payment saved in Tally' } });
    show('out');
    await waitFor(() => expect(screen.getByLabelText('From bank account')).toBeTruthy());
    type('Tally group *', 'Site Expenses');
    type('Paid for (ledger)', 'Site Tea');
    expect((screen.getByLabelText('New group goes under') as HTMLSelectElement).value).toBe('Indirect Expenses');
    fireEvent.click(screen.getByRole('radio', { name: 'Cash' }));
    type('Amount (₹)', '200');
    fireEvent.click(screen.getByRole('button', { name: 'Save payment without bill' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/banking/direct-entry', expect.objectContaining({ ledger: 'Site Tea', new_group: 'Site Expenses', new_group_parent: 'Indirect Expenses' })));
  });

  it('a cash payment with no bill needs no bank or reference', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { message: 'Payment saved in Tally' } });
    show('out');
    expect(screen.getByTestId('no-doc-alert').textContent).toContain('There is no bill for this entry');
    await waitFor(() => expect(screen.getByLabelText('From bank account')).toBeTruthy());
    fireEvent.click(screen.getByRole('radio', { name: 'Cash' }));
    type('Paid for (ledger)', 'Rent');
    type('Amount (₹)', '5000');
    fireEvent.click(screen.getByRole('button', { name: 'Save payment without bill' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/banking/direct-entry', expect.objectContaining({ direction: 'out', ledger: 'Rent', mode: 'Cash', bank_account: '', reference: '' })));
  });

  it('keeps group clear when emptied, keeps ledger when editing group text, and blocks party/bank groups upfront', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    show('out');
    await waitFor(() => expect(screen.getByLabelText('From bank account')).toBeTruthy());
    type('Paid for (ledger)', 'Vehicle Loan');
    expect((screen.getByLabelText('Tally group *') as HTMLInputElement).value).toBe('Loans (Liability)');
    type('Tally group *', '');
    expect((screen.getByLabelText('Tally group *') as HTMLInputElement).value).toBe('');           // does not snap back
    type('Paid for (ledger)', 'Rent');
    expect((screen.getByLabelText('Tally group *') as HTMLInputElement).value).toBe('Indirect Expenses');
    type('Tally group *', 'Indirect Expense');
    expect((screen.getByLabelText('Paid for (ledger)') as HTMLInputElement).value).toBe('Rent');   // 1-char edit keeps ledger
    type('Paid for (ledger)', 'New Excluded Ledger');
    type('Tally group *', 'Sundry Debtors');
    expect(screen.queryByLabelText('New group goes under')).toBeNull();
    fireEvent.click(screen.getByRole('radio', { name: 'Cash' }));
    type('Amount (₹)', '500');
    fireEvent.click(screen.getByRole('button', { name: 'Save payment without bill' }));
    expect(screen.getAllByRole('alert').at(-1)!.textContent).toContain('cannot be used on this screen');
    expect(window.confirm).not.toHaveBeenCalled();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('TypeOrPick keeps its dropdown within a narrow mobile viewport', () => {
    const prevW = window.innerWidth;
    Object.defineProperty(window, 'innerWidth', { value: 390, configurable: true });
    try {
      render(<TypeOrPick aria-label="Group" value="" onChange={() => {}} options={['Fixed Assets', 'Indirect Expenses']} />);
      const box = screen.getByRole('combobox', { name: 'Group' }) as HTMLInputElement;
      box.getBoundingClientRect = () => ({ left: 200, right: 370, top: 100, bottom: 132, width: 170, height: 32, x: 200, y: 100, toJSON: () => ({}) });
      fireEvent.focus(box);
      const lb = screen.getByRole('listbox');
      expect(parseFloat(lb.style.left)).toBe(142);
      expect(parseFloat(lb.style.width)).toBe(240);
    } finally {
      Object.defineProperty(window, 'innerWidth', { value: prevW, configurable: true });
    }
  });
});
