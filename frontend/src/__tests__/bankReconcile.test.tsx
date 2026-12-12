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
  const get = vi.fn((url: string, cfg?: { params?: { direction?: string } }) => Promise.resolve({ data: url === '/banking/accounts' ? { accounts: [{ bank_ledger: 'Canara Bank', balance: 30600, reconciled_to: null, open: [] }] }
    : url === '/banking/ledgers' ? {
      all_ledgers: ['Bank Charges', 'Rent', 'Meena Traders'], bank_ledgers: ['Canara Bank', 'Axis Bank'], cash: ['Cash'],
      entry_groups: ['Indirect Expenses', 'Loans (Liability)'],
      groups: ['Bank Accounts', 'Indirect Expenses', 'Loans (Liability)', 'Sundry Debtors'],
      ledger_groups: { 'Bank Charges': 'Indirect Expenses', Rent: 'Indirect Expenses', 'Meena Traders': 'Sundry Debtors' },
    }
    : url.endsWith('/brs') ? BRS
    : url === '/customers/unpaid' ? { items: [
      { customer: 'Bala Dinisha B', ref: 'INV6967', date: '2026-11-02', amount: 6000.01, original_amount: 6000.01 },
      { customer: 'Lavanya', ref: 'INV7231', date: '2026-11-05', amount: 10030, original_amount: 10030 },
      { customer: 'Abdul Kadhar', ref: 'INV1124', date: '2026-11-24', amount: 2999.99, original_amount: 2999.99 }] }
    : url === '/banking/history' ? { reconciliations: [{ id: 'r0', period_from: '2026-10-01', period_to: '2026-10-31', status: 'finished', lines: 9, finished_by: 'asha', finished_at: '2026-11-03T10:00:00', note: '', books: 1000, bank_closing: 1200, unexplained: 0 }] }
    : url.endsWith('/settle-plan') && cfg?.params?.direction === 'out' ? { open_bills: 2, not_bills: 3, ready: [
      { line_id: 8, date: '2026-11-13', amount: 11800, narration: 'UPI/300498026001/KUMAR', ref: '300498026001', mode: 'UPI', vendor: 'Kumar And Co', bill_ref: 'BILL-1', bill_balance: 11800, bill_date: '2026-10-01', how: 'Same amount' }],
      needs_you: [{ line_id: 9, date: '2026-11-14', amount: 2500, narration: 'TR/KUMAR', ref: '', vendor: 'Kumar And Co', why: 'Kumar And Co has no other open bill.' }] }
    : url.endsWith('/settle-plan') ? { open_invoices: 3, ready: [
      { line_id: 5, date: '2026-11-10', amount: 6000, narration: 'UPI/300498026086/BALA', ref: '300498026086', customer: 'Bala Dinisha B', invoice_ref: 'INV6967', invoice_balance: 6000.01, invoice_date: '2026-11-02', writeoff: 0.01, roundoff: 0, how: 'Same amount' },
      { line_id: 6, date: '2026-11-11', amount: 3000, narration: 'UPI/632834396780/ABDUL', ref: '632834396780', customer: 'Abdul Kadhar', invoice_ref: 'INV1124', invoice_balance: 2999.99, invoice_date: '2026-11-24', writeoff: 0, roundoff: 0.01, how: 'Same amount', named: true },
      { line_id: 12, date: '2026-11-17', amount: 1500, narration: 'UPI/77/SOMEBODY', ref: '77', customer: 'Rani Stores', invoice_ref: 'INV-R', invoice_balance: 1500, invoice_date: '2026-11-01', writeoff: 0, roundoff: 0, how: 'The only open invoice of exactly this amount', named: false }],
      part: [{ line_id: 11, date: '2026-11-16', amount: 6000, narration: 'UPI/9/BALA', ref: '', customer: 'Bala Dinisha B', invoice_ref: 'INV-OLD', invoice_balance: 18000, invoice_date: '2026-09-01', writeoff: 0, roundoff: 0, left: 12000, how: 'Part payment' }],
      split: [{ line_id: 13, date: '2026-11-18', amount: 6000, narration: 'UPI/5/RANI', ref: '', customer: 'Rani Stores', named: true, after: [11], how: 'One deposit for 2 invoices, the oldest first',
        allocations: [{ invoice_ref: 'INV-1', invoice_date: '2026-09-01', balance: 2000, amount: 2000, full: true }, { invoice_ref: 'INV-2', invoice_date: '2026-09-15', balance: 5000, amount: 4000, full: false }] }],
      to_ledger: [{ line_id: 14, date: '2026-11-19', amount: 15000, narration: 'UPI/6/LANDLORD', ref: '', ledger: 'Rent', payer: 'LANDLORD', how: 'Remembered' }],
      needs_you: [{ line_id: 7, date: '2026-11-12', amount: 777, narration: 'UPI/1/NEW PERSON', ref: '', customer: 'Lavanya', why: 'Lavanya has no other open invoice.' }] }
    : url === '/banking/remembered' ? { payers: { KUMARJR: { customer: 'Rani Stores', n: 2 } }, ledgers: { 'out|LANDLORD': { ledger: 'Rent', n: 3 } } }
    : url.endsWith('/batches') ? { batches: [{ id: 'b1', at: '2026-12-01T10:00:00', by: 'asha', kind: 'receipts', direction: 'in', undone: false, items: [{ line_id: 5, amount: 6000, party: 'Bala Dinisha B', date: '2026-11-10' }] }] }
    : url.endsWith('/candidates') ? { entries: [E('P51', '2026-11-20', 'out', 100000, ['004512']), E('P52', '2026-11-20', 'out', 136000, ['004512']), E('P53', '2026-11-19', 'out', 590)] } : {} }));
  const api = { get, post: vi.fn(), put: vi.fn(), delete: vi.fn() };
  return { api, default: api };
});

import { BankReconcilePage } from '../pages/BankReconcilePage';
import { api } from '../services/api';

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><BankReconcilePage /></MemoryRouter></QueryClientProvider>);

const toReview = async (review: object = REVIEW, preview: object = PREVIEW) => {
  vi.mocked(api.post).mockResolvedValueOnce({ data: preview }).mockResolvedValueOnce({ data: { ...review, added: { lines: 4, duplicates: 0 } } });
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
    expect(screen.getByTestId('bridge').textContent).toContain('0.00 difference');
    expect(screen.getByTestId('flow-out').textContent).toContain('2 not in Tally');   // 1 charges + 1 payment = both bank_only lines
    expect(screen.getByTestId('settle-out-open').textContent).toContain('Settle payments (1)');   // only payment lines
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
    fireEvent.click(screen.getByRole('button', { name: 'All lines' }));
    expect(screen.getAllByTestId('bank-row')).toHaveLength(4);
  });

  it('the screen is simple: one sentence, four boxes that filter, four main buttons, the rest in More', async () => {
    const box = await toReview();
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    expect(screen.getByTestId('bridge').textContent).toMatch(/not in Tally yet\./);
    expect(within(screen.getByTestId('toolbar')).getAllByRole('button').map((b) => b.textContent)).toEqual(expect.arrayContaining(['More ▾']));
    expect(screen.queryByTestId('template-download')).toBeNull();                    // closed menu: its items are not on the screen
    expect(screen.queryByRole('button', { name: /^Excel/ })).toBeNull();
    fireEvent.click(screen.getByTestId('box-suggested'));                            // a box filters the list
    expect(screen.getByTestId('box-suggested').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getAllByTestId('bank-row')).toHaveLength(1);
    fireEvent.click(screen.getByTestId('box-suggested'));                            // click it again: back to "to look at"
    expect(screen.getAllByTestId('bank-row')).toHaveLength(3);
    fireEvent.click(screen.getByTestId('more-open'));
    expect(screen.getByRole('menu', { name: 'More' })).toBeTruthy();
    fireEvent.click(screen.getByTestId('more-open'));                                 // the same button closes it again
    expect(screen.queryByRole('menu', { name: 'More' })).toBeNull();
    fireEvent.click(screen.getByTestId('more-open'));
    fireEvent.click(screen.getByRole('menuitem', { name: /Close/ }));               // Close leaves the reconciliation
    expect(screen.queryByTestId('bridge')).toBeNull();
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
    expect(navigate).toHaveBeenLastCalledWith('/pay-bill?company=QA+Co&amount=236000&utr=&bank=Canara+Bank&date=2026-11-21&back=r1');   // the day the bank paid; back here afterwards
    fireEvent.click(within(row).getByRole('button', { name: /Post in Tally/ }));
    const modal = await screen.findByRole('dialog', { name: 'Post in Tally' });
    fireEvent.click(within(modal).getByRole('button', { name: 'Moved to my other bank / cash' }));
    const other = await within(modal).findByLabelText('Other account') as HTMLSelectElement;
    await waitFor(() => expect([...other.options].map((o) => o.value)).toEqual(['', 'Axis Bank', 'Cash']));   // not Canara itself
    expect((within(modal).getByRole('button', { name: 'Post contra' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('a file that runs outside the chosen dates offers its own dates in one click', async () => {
    const box = await toReview(REVIEW, { ...PREVIEW, first_date: '2026-04-06', last_date: '2026-11-25', problems: ['122 line(s) are outside 2026-11-01 to 2026-11-30.'] });
    const bar = within(box).getByTestId('file-dates');
    expect(bar.textContent).toContain('06-04-2026');
    fireEvent.click(within(bar).getByRole('button', { name: "Use the file's dates" }));
    await waitFor(() => expect((screen.getByLabelText('From') as HTMLInputElement).value).toBe('2026-04-06'));
    expect((screen.getByLabelText('To') as HTMLInputElement).value).toBe('2026-11-25');
    expect(screen.queryByTestId('statement-preview')).toBeNull();
  });

  it('a customer deposit is posted as a Receipt against the invoice with the same amount, writing off the paise', async () => {
    const dep = { id: 5, date: '2026-11-10', narration: 'UPI/300498026086/BALA DINISHA B/TMBL/UPI', ref: '', pay_ref: '300498026086', pay_mode: 'UPI', out: 0, in: 6000, balance: null, status: 'bank_only', explained: null, kind: 'receipt', match: null };
    const box = await toReview({ ...REVIEW, lines: [...REVIEW.lines, dep] });
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    const row = screen.getAllByTestId('bank-row').find((r) => r.textContent?.includes('BALA DINISHA'))!;
    fireEvent.click(within(row).getByRole('button', { name: /Post in Tally/ }));
    const modal = await screen.findByRole('dialog', { name: 'Post in Tally' });
    const pick = await within(modal).findByTestId('customer-pick');
    const inv = (await within(pick).findByText(/INV6967/)).closest('label')!;
    expect(inv.textContent).toContain('almost');                                        // Rs 6,000.01 against Rs 6,000.00 received
    fireEvent.click(inv.querySelector('input')!);
    expect(pick.textContent).toContain('Write off the ₹0.01 left on INV6967');
    expect(modal.textContent).toContain('bank reference 300498026086 as UPI');
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, posted: {} } });
    fireEvent.click(within(modal).getByRole('button', { name: 'Post receipt' }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/lines/5/receive',
      { customer: 'Bala Dinisha B', invoice_ref: 'INV6967', date: '2026-11-10', writeoff: 0.01, roundoff: 0 }));
  });

  it('a deposit a few paise over the invoice can be rounded off so the invoice closes', async () => {
    const dep = { id: 6, date: '2026-11-10', narration: 'UPI/632834396780/PARVATHAM S/IOBA/UPI', ref: '', pay_ref: '632834396780', pay_mode: 'UPI', out: 0, in: 3000, balance: null, status: 'bank_only', explained: null, kind: 'receipt', match: null };
    const box = await toReview({ ...REVIEW, lines: [...REVIEW.lines, dep] });
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    const row = screen.getAllByTestId('bank-row').find((r) => r.textContent?.includes('PARVATHAM'))!;
    fireEvent.click(within(row).getByRole('button', { name: /Post in Tally/ }));
    const modal = await screen.findByRole('dialog', { name: 'Post in Tally' });
    const pick = await within(modal).findByTestId('customer-pick');
    fireEvent.change(within(modal).getByLabelText('Find customer or invoice'), { target: { value: 'Abdul' } });
    fireEvent.click(((await within(pick).findByText(/INV1124/)).closest('label')!).querySelector('input')!);   // Rs 2,999.99 due, Rs 3,000 received
    expect(pick.textContent).toContain('take it to Round Off');
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, posted: {} } });
    fireEvent.click(within(modal).getByRole('button', { name: 'Post receipt' }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/lines/6/receive',
      { customer: 'Abdul Kadhar', invoice_ref: 'INV1124', date: '2026-11-10', writeoff: 0, roundoff: 0.01 }));
  });

  it('Settle deposits lists the sure ones, posts the ticked ones together and says why the others are not sure', async () => {
    const dep = (id: number, d: string, amt: number) => ({ id, date: d, narration: 'UPI', ref: '', pay_ref: '', pay_mode: 'UPI', out: 0, in: amt, balance: null, status: 'bank_only', explained: null, kind: 'receipt', match: null });
    const box = await toReview({ ...REVIEW, lines: [...REVIEW.lines, dep(5, '2026-11-10', 6000), dep(6, '2026-11-11', 3000), dep(7, '2026-11-12', 777)] });
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    fireEvent.click(screen.getByTestId('settle-open'));
    const ready = await screen.findByTestId('settle-ready');
    expect(ready.textContent).toContain('INV6967');
    expect(ready.textContent).toContain('written off');
    expect(ready.textContent).toContain('rounded off');
    expect(screen.getByTestId('settle-needs').textContent).toContain('Lavanya has no other open invoice');
    expect((screen.getByLabelText('Receive Rani Stores INV-R') as HTMLInputElement).checked).toBe(false);   // amount only: not ticked for you
    expect(ready.textContent).toContain('Not ticked');
    expect(screen.getByTestId('settle-go').textContent).toContain('Post 2 deposits');
    fireEvent.click(screen.getByLabelText('Receive Abdul Kadhar INV1124'));                         // switch one off
    const go = screen.getByTestId('settle-go');
    expect(go.textContent).toContain('Post 1 deposit');
    expect(screen.getByTestId('settle-part').textContent).toContain('12,000.00 stays due');
    fireEvent.click(screen.getByLabelText('Part payment Bala Dinisha B INV-OLD 2026-11-16'));        // ticked by hand
    expect(screen.getByTestId('settle-go').textContent).toContain('Post 2 deposits');
    fireEvent.click(screen.getByLabelText('Part payment Bala Dinisha B INV-OLD 2026-11-16'));
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, settled: { done: [{ line_id: 5, customer: 'Bala Dinisha B', invoice: 'INV6967', amount: 6000 }], failed: [] } } });
    fireEvent.click(go);
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/settle', { line_ids: [5], direction: 'in' }));
    expect((await screen.findByTestId('settle-result')).textContent).toContain('1 receipt(s) posted');
  });

  it('one deposit for several invoices is ticked by hand, a remembered ledger is posted in one click, and a batch can be undone', async () => {
    const dep = (id: number, d: string, amt: number) => ({ id, date: d, narration: 'UPI', ref: '', pay_ref: '', pay_mode: 'UPI', out: 0, in: amt, balance: null, status: 'bank_only', explained: null, kind: 'receipt', match: null });
    const box = await toReview({ ...REVIEW, lines: [...REVIEW.lines, dep(5, '2026-11-10', 6000), dep(13, '2026-11-18', 6000)] });
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    fireEvent.click(screen.getByTestId('settle-open'));
    const split = await screen.findByTestId('settle-split');
    expect(split.textContent).toMatch(/INV-1: .?2,000\.00/);
    expect(split.textContent).toMatch(/INV-2: .?4,000\.00/);
    expect(split.textContent).toContain('(part)');
    expect(screen.getByTestId('settle-go').textContent).toContain('Post 2 deposits');
    // this split is planned against what the part payment of 16 Nov leaves: ticking it ticks that one too; unticking that one unticks it
    fireEvent.click(screen.getByLabelText('Split Rani Stores 2026-11-18'));
    expect(screen.getByTestId('settle-go').textContent).toContain('Post 4 deposits');
    expect((screen.getByLabelText('Part payment Bala Dinisha B INV-OLD 2026-11-16') as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByLabelText('Part payment Bala Dinisha B INV-OLD 2026-11-16'));
    expect(screen.getByTestId('settle-go').textContent).toContain('Post 2 deposits');
    expect((screen.getByLabelText('Split Rani Stores 2026-11-18') as HTMLInputElement).checked).toBe(false);
    // the remembered ledger: its own button
    expect(screen.getByTestId('settle-ledgers').textContent).toContain('Rent');
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, settled: { done: [{ line_id: 14 }], failed: [], batch: 'b9' } } });
    fireEvent.click(screen.getByTestId('settle-ledgers-go'));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/settle-ledgers', { line_ids: [14], direction: 'in' }));
    expect((await screen.findByTestId('settle-result')).textContent).toContain('1 receipt(s) posted');
    // undo what was just posted
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, undone: { done: [{}], failed: [] } } });
    fireEvent.click(screen.getByTestId('undo-batch'));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/batches/b9/undo'));
    await waitFor(() => expect(screen.queryByTestId('settle-result')).toBeNull());
  });

  it('More offers the invoices and bills as separate Excel files, and no import', async () => {
    const dep = { id: 5, date: '2026-11-10', narration: 'UPI', ref: '', pay_ref: '', pay_mode: 'UPI', out: 0, in: 6000, balance: null, status: 'bank_only', explained: null, kind: 'receipt', match: null };
    const box = await toReview({ ...REVIEW, lines: [...REVIEW.lines, dep] });
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    fireEvent.click(screen.getByTestId('more-open'));
    expect((screen.getByTestId('template-download-in') as HTMLButtonElement).disabled).toBe(false);     // invoices (money in): a deposit is waiting
    expect(screen.getByTestId('template-download-out')).toBeTruthy();                                    // bills (money out): its own file
    expect(screen.getByTestId('template-download')).toBeTruthy();                                        // or both in one
    expect(screen.queryByRole('menuitem', { name: /Import filled template/ })).toBeNull();
  });

  it('long lists are split into numbered pages of 10; search looks through every page', async () => {
    const many = Array.from({ length: 40 }, (_, i) => ({ id: 100 + i, date: '2026-11-10', narration: `UPI PAYER-${String(i + 1).padStart(2, '0')}`, ref: '', pay_ref: '', pay_mode: 'UPI',
      out: 0, in: 100 + i, balance: null, status: 'bank_only', explained: null, kind: 'receipt', match: null }));
    const box = await toReview({ ...REVIEW, lines: many, books_only: [] });
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    const nav = () => screen.getByRole('navigation', { name: 'Line pages' });
    expect(screen.getAllByTestId('bank-row')).toHaveLength(10);
    expect(nav().textContent).toContain('Showing 1-10 of 40 lines');
    // retried: on a busy machine the "back to page 1" of the freshly loaded statement can still be pending
    await waitFor(() => {
      fireEvent.click(within(nav()).getByRole('button', { name: 'Page 3' }));
      expect(nav().textContent).toContain('Showing 21-30 of 40 lines');
    });
    expect(screen.getAllByTestId('bank-row')[0].textContent).toContain('PAYER-21');
    fireEvent.click(within(nav()).getByRole('button', { name: 'Next page' }));
    expect(nav().textContent).toContain('Showing 31-40 of 40 lines');
    expect((within(nav()).getByRole('button', { name: 'Next page' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Search'), { target: { value: 'PAYER-07' } });             // on page 4, finds a line of page 1
    expect(screen.getAllByTestId('bank-row')).toHaveLength(1);
    fireEvent.change(screen.getByLabelText('Search'), { target: { value: '' } });
    expect(nav().textContent).toContain('Showing 1-10 of 40 lines');                                   // back at page 1
    fireEvent.change(screen.getByLabelText('Lines per page'), { target: { value: '50' } });
    expect(screen.getAllByTestId('bank-row')).toHaveLength(40);
  });

  it('Remembered lists what TallyFlow learned and forgets a line; Posted batches undoes a batch', async () => {
    const box = await toReview();
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    fireEvent.click(screen.getByTestId('more-open'));
    fireEvent.click(screen.getByTestId('remembered-open'));
    expect((await screen.findByTestId('remembered-payers')).textContent).toContain('KUMARJR pays for Rani Stores');
    expect(screen.getByTestId('remembered-ledgers').textContent).toContain('Money to LANDLORD goes to Rent');
    vi.mocked(api.delete).mockResolvedValueOnce({ data: {} });
    fireEvent.click(screen.getByLabelText('Forget KUMARJR'));
    await waitFor(() => expect(api.delete).toHaveBeenLastCalledWith('/banking/remembered', { params: { company: 'QA Co', what: 'payer', key: 'KUMARJR' } }));
    fireEvent.click(within(screen.getByRole('dialog')).getAllByRole('button', { name: 'Close' }).at(-1)!);
    fireEvent.click(screen.getByTestId('more-open'));
    fireEvent.click(screen.getByTestId('batches-open'));
    await waitFor(() => expect(screen.getByTestId('batches').textContent).toContain('1 receipts'));
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, undone: { done: [{}], failed: [] } } });
    fireEvent.click(screen.getByTestId('undo-batch-list'));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/batches/b1/undo'));
  });

  it('Money in / Money out show one side of the statement, and Settle payments posts the sure payments against bills', async () => {
    const line = (id: number, d: string, out: number, inn: number) => ({ id, date: d, narration: out ? 'UPI/300498026001/KUMAR' : 'UPI/IN', ref: '', pay_ref: '300498026001', pay_mode: 'UPI', out, in: inn, balance: null, status: 'bank_only', explained: null, kind: out ? 'payment' : 'receipt', match: null });
    const box = await toReview({ ...REVIEW, lines: [line(8, '2026-11-13', 11800, 0), line(9, '2026-11-14', 2500, 0), line(10, '2026-11-15', 0, 777)] });
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    expect(screen.getByTestId('flow-in').textContent).toContain('1 line');
    expect(screen.getByTestId('flow-out').textContent).toContain('2 lines');
    expect(screen.getByTestId('flow-out').textContent).toContain('2 not in Tally');
    fireEvent.click(screen.getByTestId('flow-in'));
    expect(screen.getAllByTestId('bank-row')).toHaveLength(1);
    fireEvent.click(screen.getByTestId('flow-out'));
    expect(screen.getAllByTestId('bank-row')).toHaveLength(2);
    fireEvent.click(screen.getByTestId('settle-out-open'));
    const ready = await screen.findByTestId('settle-ready');
    expect(ready.textContent).toContain('BILL-1');
    expect(screen.getByTestId('settle-needs').textContent).toContain('no other open bill');
    expect(screen.queryByText(/On account from/)).toBeNull();                                        // an advance to a supplier is not allowed
    expect(screen.getByTestId('not-bills').textContent).toContain('3 other payment(s)');
    expect(screen.getByTestId('settle-go').textContent).toContain('Post 1 payment');
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, settled: { done: [{ line_id: 8 }], failed: [] } } });
    fireEvent.click(screen.getByTestId('settle-go'));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/settle', { line_ids: [8], direction: 'out' }));
    expect((await screen.findByTestId('settle-result')).textContent).toContain('1 payment(s) posted');
  });

  it('shows nothing unexplained only once every line is matched, posted or explained', async () => {
    const cleanReview = { ...REVIEW, counts: { ...REVIEW.counts, suggested: 0, bank_only: 0 } };
    const box = await toReview(cleanReview);
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    expect(screen.getByTestId('bridge').textContent).toContain('nothing unexplained');
  });

  it('a company with no bank ledger can add one with its opening balance', async () => {
    vi.mocked(api.get).mockImplementationOnce(() => Promise.resolve({ data: { accounts: [] } }));
    mount();
    fireEvent.click(await screen.findByTestId('add-bank'));
    const dlg = await screen.findByRole('dialog', { name: 'Add a bank account' });
    fireEvent.change(within(dlg).getByLabelText('Bank name'), { target: { value: 'TMB Bank' } });
    fireEvent.change(within(dlg).getByLabelText('Opening balance'), { target: { value: '49882.41' } });
    vi.mocked(api.post).mockResolvedValueOnce({ data: { bank_ledger: 'TMB Bank', opening: 49882.41 } });
    fireEvent.click(within(dlg).getByRole('button', { name: 'Create in Tally' }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/accounts', { company: 'QA Co', name: 'TMB Bank', opening: 49882.41 }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Add a bank account' })).toBeNull());
  });

  it('Add a bank account suggests the opening balance from the statement, and says when the file has none', async () => {
    vi.mocked(api.get).mockImplementationOnce(() => Promise.resolve({ data: { accounts: [] } }));
    mount();
    fireEvent.click(await screen.findByTestId('add-bank'));
    const dlg = await screen.findByRole('dialog', { name: 'Add a bank account' });
    vi.mocked(api.post).mockResolvedValueOnce({ data: { opening: 49882.41, first_date: '2026-04-06', closing: 41925.06, last_date: '2026-11-25', lines: 148 } });
    fireEvent.change(within(dlg).getByLabelText('Statement for the opening balance'), { target: { files: [new File(['x'], 'statement.csv')] } });
    const hint = await within(dlg).findByTestId('opening-suggestion');
    expect(hint.textContent).toContain('06-04-2026');
    expect(hint.textContent).toContain('Right only if your books begin with this statement');
    expect(api.post).toHaveBeenLastCalledWith('/banking/statement-opening', expect.any(FormData), { headers: { 'Content-Type': 'multipart/form-data' } });   // the server reads it as a form
    fireEvent.click(within(hint).getByRole('button', { name: /Use/ }));
    expect((within(dlg).getByLabelText('Opening balance') as HTMLInputElement).value).toBe('49882.41');
    vi.mocked(api.post).mockResolvedValueOnce({ data: { opening: null, first_date: '2026-04-06', closing: null, last_date: null, lines: 3 } });
    fireEvent.change(within(dlg).getByLabelText('Statement for the opening balance'), { target: { files: [new File(['y'], 'nobalance.csv')] } });
    expect((await within(dlg).findByTestId('opening-missing')).textContent).toContain('no balance column');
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
    fireEvent.click(screen.getByTestId('more-open'));
    expect(screen.queryByRole('menuitem', { name: /Match again/ })).toBeNull();                          // a finished month is locked
    fireEvent.click(screen.getByRole('menuitem', { name: /BRS/ }));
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

  it('Post in Tally offers Tally Group + Ledger creation (including new group with parent)', async () => {
    const box = await toReview();
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');
    const row = screen.getAllByTestId('bank-row').find((r) => r.textContent?.includes('IMPS-GLOBAL'))!;
    fireEvent.click(within(row).getByRole('button', { name: /Post in Tally/ }));
    const modal = await screen.findByRole('dialog', { name: 'Post in Tally' });
    fireEvent.click(within(modal).getByRole('button', { name: 'Another ledger' }));

    const groupInp = within(modal).getByLabelText(/^Tally Group/) as HTMLInputElement;
    const ledgerInp = within(modal).getByLabelText(/^Ledger/) as HTMLInputElement;
    fireEvent.change(groupInp, { target: { value: 'Indirect Expenses' } });
    fireEvent.focus(ledgerInp);
    const opts = Array.from(modal.querySelectorAll('[role="option"]')).map((o) => o.textContent);
    fireEvent.blur(ledgerInp);
    expect(opts).toEqual(expect.arrayContaining(['Rent', 'Salaries']));
    expect(opts).not.toContain('Term Loan');

    // Picking a standard ledger auto-fills its Tally Group cleanly
    fireEvent.change(groupInp, { target: { value: '' } });
    fireEvent.change(ledgerInp, { target: { value: 'Vehicle Loan' } });
    expect(groupInp.value).toBe('Loans (Liability)');

    // Blocked group prevents submission with clear alert
    fireEvent.change(ledgerInp, { target: { value: 'Bad Customer Ledger' } });
    fireEvent.change(groupInp, { target: { value: 'Sundry Debtors' } });
    fireEvent.click(within(modal).getByRole('button', { name: 'Post payment' }));
    expect(within(modal).getByRole('alert').textContent).toContain('cannot be used');
    expect(api.post).not.toHaveBeenCalledWith(expect.stringContaining('/lines/4/post'), expect.anything());

    // Brand new group + parent + new ledger posts cleanly
    fireEvent.change(groupInp, { target: { value: 'Site Expenses' } });
    expect((within(modal).getByLabelText('New group goes under') as HTMLSelectElement).value).toBe('Indirect Expenses');
    fireEvent.change(ledgerInp, { target: { value: 'Site Tea' } });
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...REVIEW, posted: { new_ledger: true } } });
    fireEvent.click(within(modal).getByRole('button', { name: 'Post payment' }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/lines/4/post', expect.objectContaining({
      kind: 'other', ledger: 'Site Tea', new_group: 'Site Expenses', new_group_parent: 'Indirect Expenses',
    })));
  });

  it('filtered row checkboxes and Select all let you bulk post Bank only lines and undo the batch', async () => {
    const jebaReview = {
      ...REVIEW,
      counts: { ...REVIEW.counts, bank_only: 4 },
      lines: [
        ...REVIEW.lines,
        { id: 5, date: '2026-04-06', narration: 'NEFT/WILSON JEBA/TMBLH2609', ref: '2394459', out: 5000, in: 0, balance: null, status: 'bank_only', explained: null, kind: 'payment', match: null },
        { id: 6, date: '2026-09-01', narration: 'NEFT/WILLSON JEBA/TMBLH2624', ref: '2394485', out: 5000, in: 0, balance: null, status: 'bank_only', explained: null, kind: 'payment', match: null },
        { id: 7, date: '2026-09-05', narration: 'NEFT CR DEPOSIT', ref: 'UTR123', out: 0, in: 2000, balance: null, status: 'bank_only', explained: null, kind: 'receipt', match: null },
      ],
    };
    const box = await toReview(jebaReview);
    fireEvent.click(within(box).getByRole('button', { name: 'Match with Tally' }));
    await screen.findByTestId('bridge');

    // Suggested row must not have a selection checkbox
    const sugRow = screen.getAllByTestId('bank-row').find((r) => r.textContent?.includes('SANDHYA'))!;
    expect(within(sugRow).queryByRole('checkbox')).toBeNull();

    // Mixed Out + In selection shows direction warning instead of Post button
    fireEvent.click(screen.getByLabelText(/Select NEFT\/WILSON JEBA/));
    fireEvent.click(screen.getByLabelText(/Select NEFT CR DEPOSIT/));
    expect(screen.getByTestId('bulk-bar').textContent).toContain('Mixed Out (1) and In (1)');
    expect(screen.queryByTestId('bulk-post-open')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }));

    // Filtering by 'jeba' then clicking Select all picks both WILSON & WILLSON lines
    fireEvent.change(screen.getByLabelText('Search'), { target: { value: 'jeba' } });
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select all' }));
    expect(screen.getByTestId('bulk-bar').textContent).toContain('2 selected');
    expect(screen.getByTestId('bulk-bar').textContent).toContain('10,000');

    fireEvent.click(screen.getByTestId('bulk-post-open'));
    const modal = await screen.findByRole('dialog', { name: 'Post in Tally' });
    expect(modal.textContent).toContain('Post 2 lines in Tally');
    fireEvent.change(within(modal).getByLabelText(/^Tally Group/), { target: { value: 'Indirect Expenses' } });
    fireEvent.change(within(modal).getByLabelText(/^Ledger/), { target: { value: 'Site Allowance' } });
    vi.mocked(api.post).mockResolvedValueOnce({
      data: {
        ...jebaReview,
        lines: jebaReview.lines.map((l) => (l.id === 5 || l.id === 6 ? { ...l, status: 'matched' } : l)),
        bulk: { done: [{ line_id: 5 }, { line_id: 6 }], failed: [], batch: 'b77', ledger: 'Site Allowance' },
      },
    });
    fireEvent.click(within(modal).getByRole('button', { name: 'Post 2 payments' }));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/post-bulk', {
      line_ids: [5, 6], kind: 'other', ledger: 'Site Allowance', gst_rate: 0, gst_kind: 'intra', new_group: 'Indirect Expenses',
    }));

    // Result banner offers 1-click Undo this batch
    const banner = await screen.findByTestId('bulk-result');
    expect(banner.textContent).toContain('2 entry(ies) posted in Tally (Site Allowance)');
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    vi.mocked(api.post).mockResolvedValueOnce({ data: { ...jebaReview, undone: { done: [{}, {}], failed: [] } } });
    fireEvent.click(screen.getByTestId('undo-bulk-batch'));
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/banking/reconciliations/r1/batches/b77/undo'));
  });
});
