import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

const E = (m: string, d: string, dir: string, amt: number, refs: string[] = [], party = 'Ravi Builders') => ({ master_id: m, date: d, type: dir === 'in' ? 'Receipt' : 'Payment', number: m.slice(1), party, direction: dir, amount: amt, refs });
const REVIEW = {
  id: 'r1', company: 'QA Co', bank_ledger: 'Canara Bank', period_from: '2026-11-01', period_to: '2026-11-30', status: 'open', missing_in_tally: [],
  counts: { lines: 4, matched: 1, suggested: 1, bank_only: 2, explained: 0, books_only: 1, entries: 6 },
  statements: [{ id: 's1', file_name: 'canara_nov.xlsx', lines: 4, duplicates: 0, outside: 0, first_date: '2026-11-02', last_date: '2026-11-30', closing: 34750, balance_ok: true }],
  bridge: { books: 30600, issued_not_presented: 12000, deposits_not_credited: 8500, bank_only_in: 1240, bank_only_out: 590, bank_closing: 34750, expected_bank: 34750, unexplained: 0 },
  lines: [
    { id: 1, date: '2026-11-02', narration: 'NEFT CR-MEENA TRADERS', ref: 'ICIN426305123456', out: 0, in: 25100, balance: 270100, status: 'matched', explained: null, kind: null,
      match: { id: 11, how: 'reference', state: 'auto', others: 0, line_ids: [1], entries: [E('R31', '2026-11-01', 'in', 25100, ['ICIN426305123456'], 'Meena Traders')] } },
    { id: 2, date: '2026-11-09', narration: 'UPI/632514785412/SANDHYA', ref: '', out: 0, in: 4720, balance: null, status: 'suggested', explained: null, kind: null,
      match: { id: 12, how: 'amount and name', state: 'suggested', others: 1, line_ids: [2], entries: [E('R33', '2026-11-08', 'in', 4720, [], 'Sandhya Stores')] } },
    { id: 3, date: '2026-11-15', narration: 'CHGS INCL GST - NEFT/SMS CHARGES', ref: '', out: 590, in: 0, balance: null, status: 'bank_only', explained: null, kind: 'charges', match: null },
    { id: 4, date: '2026-11-21', narration: 'IMPS-GLOBAL TRADERS', ref: '', out: 236000, in: 0, balance: null, status: 'bank_only', explained: null, kind: 'payment', match: null },
  ],
  books_only: [E('P58', '2026-11-28', 'out', 12000, ['004530'], 'Kumar & Co')],
};
const BRS = { company: 'QA Co', bank_ledger: 'Canara Bank', period_from: '2026-11-01', period_to: '2026-11-30', status: 'finished', finished_by: 'asha', finished_at: '2026-12-02T10:00:00', note: '',
  books: 30600, bank_closing: 34750, expected_bank: 34750, unexplained: 0, issued_not_presented: [{ ...E('P58', '2026-08-01', 'out', 12000, ['004530'], 'Kumar & Co'), stale: true, age_days: 121 }],
  deposits_not_credited: [], bank_only_in: [{ date: '2026-11-30', narration: 'INT.PD', ref: '', amount: 1240, why: 'quarterly' }], bank_only_out: [],
  totals: { issued_not_presented: 12000, deposits_not_credited: 0, bank_only_in: 1240, bank_only_out: 0 } };
const PREVIEW = { columns: { date: 'Date', out: 'Withdrawal Amt.', in: 'Deposit Amt.' }, mapping: { date: 0, narration: 1, ref: 2, out: 4, in: 5, balance: 6 },
  headers: ['Date', 'Narration', 'Chq./Ref.No.', 'Value Dt', 'Withdrawal Amt.', 'Deposit Amt.', 'Closing Balance'], header_row: 4, count: 4, skipped: 3, repeats: 1,
  opening: 245000, closing: 34750, balance_ok: true, first_date: '2026-11-02', last_date: '2026-11-30', problems: [],
  lines: [{ date: '2026-11-02', narration: 'NEFT CR-MEENA', ref: 'ICIN426305123456', out: 0, in: 25100, balance: 270100 }] };

const auth = { role: 'admin' };
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ user: auth }) }));
const navigate = vi.fn();
vi.mock('react-router-dom', async (orig) => ({ ...(await orig<typeof import('react-router-dom')>()), useNavigate: () => navigate }));
vi.mock('../context/ToastContext', () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn() }) }));
vi.mock('../components/Common/useCompanies', () => ({ useCompanies: () => ({ companies: ['QA Co'], company: 'QA Co', setCompany: () => {} }), useTallyOnline: () => true }));
vi.mock('../services/api', () => {
  const get = vi.fn((url: string) => Promise.resolve({ data: url === '/banking/accounts' ? { accounts: [{ bank_ledger: 'Canara Bank', balance: 30600, reconciled_to: null, open: [] }] }
    : url === '/banking/ledgers' ? { all_ledgers: ['Bank Charges', 'Rent', 'Meena Traders'], bank_ledgers: ['Canara Bank', 'Axis Bank'], cash: ['Cash'] }
    : url.endsWith('/brs') ? BRS
    : url === '/banking/history' ? { reconciliations: [{ id: 'r0', period_from: '2026-10-01', period_to: '2026-10-31', status: 'finished', lines: 9, finished_by: 'asha', finished_at: '2026-11-03T10:00:00', note: '', books: 1000, bank_closing: 1200, unexplained: 0 }] }
    : url.endsWith('/candidates') ? { entries: [E('P51', '2026-11-20', 'out', 100000, ['004512']), E('P52', '2026-11-20', 'out', 136000, ['004512']), E('P53', '2026-11-19', 'out', 590)] } : {} }));
  const api = { get, post: vi.fn(), put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { BankReconcilePage } from '../pages/BankReconcilePage';
import { api } from '../services/api';

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><BankReconcilePage /></MemoryRouter></QueryClientProvider>);

const toReview = async () => {
  vi.mocked(api.post).mockResolvedValueOnce({ data: PREVIEW }).mockResolvedValueOnce({ data: { ...REVIEW, added: { lines: 4, duplicates: 0 } } });
  mount();
  await waitFor(() => expect((screen.getByLabelText('Bank') as HTMLSelectElement).value).toBe('Canara Bank'));   // the only bank is chosen
  fireEvent.change(screen.getByLabelText('Statement file'), { target: { files: [new File(['x'], 'canara_nov.xlsx')] } });
  fireEvent.click(screen.getByRole('button', { name: 'Read the statement' }));
  const box = await screen.findByTestId('statement-preview');
  return box;
};

describe('Bank reconciliation', () => {
  beforeEach(() => { vi.mocked(api.post).mockReset(); vi.mocked(api.put).mockReset(); vi.mocked(api.delete).mockReset(); });

  it('reads the statement, shows the columns it found and the checks, then matches with Tally', async () => {
    const box = await toReview();
    expect((within(box).getByLabelText('Column for Money out (debit)') as HTMLSelectElement).value).toBe('4');
    expect(box.textContent).toContain('running balance adds up');
    expect(box.textContent).toContain('1 line(s) were uploaded before');
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    expect(await screen.findByTestId('bridge')).toBeTruthy();
    const form = vi.mocked(api.post).mock.calls[1][1] as FormData;
    expect([form.get('bank_ledger'), JSON.parse(form.get('mapping') as string).out]).toEqual(['Canara Bank', 4]);
    expect(screen.getByTestId('bridge').textContent).toContain('nothing unexplained');
  });

  it('"To look at" shows suggestions, bank-only and books-only lines; a suggestion is accepted with one click', async () => {
    const box = await toReview();
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    expect(screen.getAllByTestId('bank-row')).toHaveLength(3);                                   // the matched line is not "to look at"
    expect(screen.getAllByTestId('books-row')[0].textContent).toContain('issued, not presented yet');
    expect(screen.getByText(/bank charges\?/)).toBeTruthy();
    expect(screen.getByText('1 other entry could be it')).toBeTruthy();
    vi.mocked(api.post).mockResolvedValueOnce({ data: REVIEW });
    fireEvent.click(screen.getByRole('button', { name: 'Accept' }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/accept', { match_ids: [12] }));
    fireEvent.click(screen.getByRole('button', { name: 'All' }));
    expect(screen.getAllByTestId('bank-row')).toHaveLength(4);
  });

  it('linking by hand needs the ticked entries to add up to the bank line', async () => {
    const box = await toReview();
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    const row = screen.getAllByTestId('bank-row').find((r) => r.textContent?.includes('IMPS-GLOBAL'))!;
    fireEvent.click(within(row).getByRole('button', { name: /Link/ }));
    const modal = await screen.findByRole('dialog', { name: 'Link bank line' });
    const link = () => within(modal).getByRole('button', { name: /^Link \d/ }) as HTMLButtonElement;
    fireEvent.click(await within(modal).findByLabelText('Payment 51'));
    expect(link().disabled).toBe(true);
    fireEvent.click(within(modal).getByLabelText('Payment 52'));
    expect(within(modal).getByTestId('link-sum').textContent).toContain('✓');
    vi.mocked(api.post).mockResolvedValueOnce({ data: REVIEW });
    fireEvent.click(link());
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/link', { line_ids: [4], master_ids: ['P51', 'P52'] }));
  });

  it('a bank-only charge is posted in Tally with its GST split out', async () => {
    const box = await toReview();
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    const row = screen.getAllByTestId('bank-row').find((r) => r.textContent?.includes('CHGS INCL GST'))!;
    fireEvent.click(within(row).getByRole('button', { name: /Post in Tally/ }));
    const modal = await screen.findByRole('dialog', { name: 'Post in Tally' });
    expect(within(modal).getByRole('button', { name: 'Bank charges' }).getAttribute('aria-pressed')).toBe('true');
    expect(within(modal).queryByRole('button', { name: 'Interest received' })).toBeNull();          // money out: not interest
    expect(within(modal).getByTestId('gst-split').textContent).toContain('90');                       // 590 = 500 + 90 at 18%
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, counts: { ...REVIEW.counts, bank_only: 1 } } });
    fireEvent.click(within(modal).getByRole('button', { name: 'Post payment' }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/lines/3/post',
      { kind: 'charges', ledger: '', gst_rate: 18, gst_kind: 'intra', date: '2026-11-15', narration: 'CHGS INCL GST - NEFT/SMS CHARGES' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Post in Tally' })).toBeNull());
  });

  it('a supplier payment not in Tally opens Pay Bill with the amount and UTR; a transfer is a contra to my other account', async () => {
    const box = await toReview();
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    const row = screen.getAllByTestId('bank-row').find((r) => r.textContent?.includes('IMPS-GLOBAL'))!;
    fireEvent.click(within(row).getByRole('button', { name: 'Pay Bill' }));
    expect(navigate).toHaveBeenLastCalledWith('/pay-bill?company=QA+Co&amount=236000&utr=&bank=Canara+Bank');
    fireEvent.click(within(row).getByRole('button', { name: /Post in Tally/ }));
    const modal = await screen.findByRole('dialog', { name: 'Post in Tally' });
    fireEvent.click(within(modal).getByRole('button', { name: 'Moved to my other bank / cash' }));
    const other = await within(modal).findByLabelText('Other account') as HTMLSelectElement;
    await waitFor(() => expect([...other.options].map((o) => o.value)).toEqual(['', 'Axis Bank', 'Cash']));   // not Canara itself
    expect((within(modal).getByRole('button', { name: 'Post contra' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('finish: the dialog lists what is left; a finished month is locked, shows its BRS and an admin can undo it', async () => {
    const box = await toReview();
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    fireEvent.click(screen.getByRole('button', { name: /Finish month/ }));
    const modal = await screen.findByRole('dialog', { name: 'Finish month' });
    expect(modal.textContent).toContain('1 suggestion(s) to accept or unlink');
    expect(modal.textContent).toContain('2 bank line(s) to post, link or explain');
    const done = { ...REVIEW, status: 'finished', finished_by: 'asha', finished_at: '2026-12-02T10:00:00', note: 'ok' };
    vi.mocked(api.post).mockResolvedValueOnce({ data: done });
    fireEvent.change(within(modal).getByLabelText('Note'), { target: { value: 'ok' } });
    fireEvent.click(within(modal).getByRole('button', { name: /Finish and lock/ }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/finish', { note: 'ok', bank_closing: null }));
    expect((await screen.findByTestId('finished-banner')).textContent).toContain('Finished by asha on 02-12-2026');
    expect(screen.queryByRole('button', { name: /Post in Tally/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /Match again/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /BRS/ }));
    const brs = await screen.findByTestId('brs');
    expect(brs.textContent).toContain('Kumar & Co');
    expect(brs.textContent).toContain('stale');
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Bank reconciliation statement' })).getByRole('button', { name: 'Close' }));
    vi.mocked(api.delete).mockResolvedValueOnce({ data: REVIEW });
    fireEvent.click(screen.getByRole('button', { name: /Undo finish/ }));
    await waitFor(() => expect(api.delete).toHaveBeenLastCalledWith('/banking/reconciliations/r1/finish'));
  });

  it('a bounced cheque says which receipt the bank took back and posts it back to the party', async () => {
    const bounced = { ...REVIEW, lines: [...REVIEW.lines.slice(0, 2), { id: 9, date: '2026-11-14', narration: 'CHQ RTN 118822 INSUFF FUNDS', ref: '118822', out: 8500, in: 0, balance: null,
      status: 'bank_only', explained: null, kind: 'reversal', match: null, reverses: { line_id: 1, date: '2026-11-10', master_id: 'R40', type: 'Receipt', number: '40', party: 'Meena Traders' } }],
      books_only: [{ ...E('P58', '2026-08-01', 'out', 12000, ['004530'], 'Kumar & Co'), stale: true, age_days: 121 }] };
    vi.mocked(api.post).mockResolvedValueOnce({ data: PREVIEW }).mockResolvedValueOnce({ data: { ...bounced, added: { lines: 3, duplicates: 0 } } });
    mount();
    await waitFor(() => expect((screen.getByLabelText('Bank') as HTMLSelectElement).value).toBe('Canara Bank'));
    fireEvent.change(screen.getByLabelText('Statement file'), { target: { files: [new File(['x'], 'c.xlsx')] } });
    fireEvent.click(screen.getByRole('button', { name: 'Read the statement' }));
    fireEvent.click(within(await screen.findByTestId('statement-preview')).getByRole('button', { name: 'Match with Tally' }));
    expect((await screen.findByTestId('reverses')).textContent).toContain('Receipt 40');
    expect(screen.getByTestId('stale').textContent).toContain('over 90 days');
    const row = screen.getAllByTestId('bank-row').find((r) => r.textContent?.includes('CHQ RTN'))!;
    expect(within(row).queryByRole('button', { name: 'Pay Bill' })).toBeNull();
    fireEvent.click(within(row).getByRole('button', { name: /Post in Tally/ }));
    const modal = await screen.findByRole('dialog', { name: 'Post in Tally' });
    expect((within(modal).getByLabelText('Ledger') as HTMLInputElement).value).toBe('Meena Traders');
  });

  it('history of a bank lists its months', async () => {
    mount();
    const acct = await screen.findByTestId('bank-account');
    fireEvent.click(within(acct).getByRole('button', { name: /History/ }));
    const row = await screen.findByTestId('history-row');
    expect(row.textContent).toContain('Finished by asha on 03-11-2026');
  });

  it('"Upload statement" on a bank picks it and opens the file picker; clearing the bank is not undone', async () => {
    mount();
    const bank = screen.getByLabelText('Bank') as HTMLSelectElement;
    await waitFor(() => expect(bank.value).toBe('Canara Bank'));                   // the only bank, picked once
    fireEvent.change(bank, { target: { value: '' } });
    await new Promise((r) => setTimeout(r, 20));
    expect(bank.value).toBe('');                                                    // stays cleared
    const picker = vi.spyOn(screen.getByLabelText('Statement file') as HTMLInputElement, 'click');
    fireEvent.click(within(screen.getByTestId('bank-account')).getByRole('button', { name: /Upload statement/ }));
    expect(bank.value).toBe('Canara Bank');
    expect(picker).toHaveBeenCalled();
  });
});
