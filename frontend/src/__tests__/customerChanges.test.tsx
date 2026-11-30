import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ConfirmDeleteModal } from '../components/Customers/ConfirmDeleteModal';
import { ReceiptEditModal } from '../components/Customers/ReceiptEditModal';
import { apiError, editInvoiceUrl } from '../utils/customerChanges';

const sent = vi.fn();
vi.mock('../services/api', () => ({
  api: { get: vi.fn(() => Promise.resolve({ data: { bank_ledgers: ['Canara Bank', 'HDFC Bank'] } })), put: (...a: unknown[]) => sent('put', ...a), delete: (...a: unknown[]) => sent('delete', ...a) },
  default: { get: vi.fn(() => Promise.resolve({ data: { bank_ledgers: ['Canara Bank', 'HDFC Bank'] } })) },
}));

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

beforeEach(() => sent.mockReset());

describe('ConfirmDeleteModal', () => {
  it('says what will happen and sends the optional reason only when confirmed', () => {
    const onConfirm = vi.fn();
    const onClose = vi.fn();
    render(<ConfirmDeleteModal title="Delete invoice INV-1?" confirmLabel="Delete invoice" onConfirm={onConfirm} onClose={onClose}>₹1,000 will be removed from Tally.</ConfirmDeleteModal>);
    expect(screen.getByText(/will be removed from Tally/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: '  duplicate  ' } });
    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Delete invoice' }));
    expect(onConfirm).toHaveBeenCalledWith('duplicate');
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(onClose).toHaveBeenCalled();
  });

  it('shows the server\'s reason and disables the button while working', () => {
    render(<ConfirmDeleteModal title="Delete?" busy error="1 receipt is against invoice 'INV-3'." onConfirm={() => {}} onClose={() => {}}>x</ConfirmDeleteModal>);
    expect(screen.getByRole('alert').textContent).toContain("1 receipt is against invoice 'INV-3'.");
    expect((screen.getByRole('button', { name: 'Working...' }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe('ReceiptEditModal', () => {
  const initial = { amount: '300', receipt_date: '2026-11-11', receipt_mode: 'UPI', bank_account: 'Canara Bank', instrument_ref: 'UPI123456789' };

  it('starts with the receipt as it is, keeps the customer and invoice fixed, and submits the changes', async () => {
    const onSubmit = vi.fn();
    wrap(<ReceiptEditModal title="Edit receipt 1" company="QA Co" customer="Asha Traders" against="INV-3" initial={initial} onSubmit={onSubmit} onClose={() => {}} />);
    expect((screen.getByLabelText('Amount received') as HTMLInputElement).value).toBe('300');
    expect(screen.getByText(/against invoice/).textContent).toContain('INV-3');
    expect(screen.getByText(/The customer and the invoice stay/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Amount received'), { target: { value: '500' } });
    await screen.findByRole('option', { name: 'HDFC Bank' });   // the bank list is read from Tally
    fireEvent.change(screen.getByLabelText('Into bank account'), { target: { value: 'HDFC Bank' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(onSubmit).toHaveBeenCalledWith({ amount: '500', receipt_date: '2026-11-11', receipt_mode: 'UPI', bank_account: 'HDFC Bank', instrument_ref: 'UPI123456789' });
  });

  it('hides the bank and reference for cash and says "advance" when there is no invoice', () => {
    wrap(<ReceiptEditModal title="Edit" company="QA Co" customer="Asha" against="" initial={{ ...initial, receipt_mode: 'Cash' }} onSubmit={() => {}} onClose={() => {}} />);
    expect(screen.queryByLabelText('Into bank account')).toBeNull();
    expect(screen.queryByLabelText('Reference')).toBeNull();
    expect(screen.getByText(/advance \(no invoice\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole('radio', { name: 'Cheque' }));
    expect(screen.getByLabelText('Reference')).toBeTruthy();
  });
});

describe('helpers', () => {
  it('writes the edit link for an invoice whose number has slashes', () => {
    expect(editInvoiceUrl('TF QA Co', 'Asha Traders', 'INV/2026-27/003')).toBe('/add-invoice?edit=INV%2F2026-27%2F003&customer=Asha%20Traders&company=TF%20QA%20Co');
  });
  it('turns the server\'s answer into plain text', () => {
    expect(apiError({ response: { data: { detail: 'Delete it first.' } } }, 'x')).toBe('Delete it first.');
    expect(apiError({ response: { data: { detail: [{ msg: 'Too big' }, { msg: 'Bad date' }] } } }, 'x')).toBe('Too big Bad date');
    expect(apiError({ response: { data: { detail: { message: 'Cash limit' } } } }, 'x')).toBe('Cash limit');
    expect(apiError({}, 'Could not.')).toBe('Could not.');
  });
});
