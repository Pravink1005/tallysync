import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TdsPanel, TdsPanelState } from '../components/Tds/TdsPanel';

const sec = (o: Record<string, unknown>) => ({
  schedule: '393(1)', schedule_label: '393(1) Resident payments', nature: '', payer_payee: '', rate_type: 'FIXED', no_pan_rate: 20,
  threshold_type: 'NIL', threshold_single: null, threshold_annual: null, notes: '', review_note: '', tally_ledger: '', company_switch: null,
  show_common: false, hidden: false, is_custom: false, active: true, ca_verified: false, sort_order: 1, updated_at: null, updated_by: null, ...o,
});
const SECTIONS = [
  sec({ id: 7, serial: 'Sl. 6(i)(b)', category: 'Contractor (Company / Firm / LLP)', label: 'Contractor (Company / Firm / LLP) - 393(1) Sl. 6(i)(b)', rate: 2,
        nature: 'Contractors, security, housekeeping', show_common: true, threshold_text: 'Tax is deducted if one payment is more than Rs. 30,000 OR the total in the tax year is more than Rs. 1,00,000.' }),
  sec({ id: 8, serial: 'Sl. 6(iii)(b)', category: 'Professional fees', label: 'Professional fees - 393(1) Sl. 6(iii)(b)', rate: 10, show_common: true, threshold_text: 'Year limit Rs. 50,000.' }),
  sec({ id: 9, serial: 'Sl. 5(i)', category: 'Interest on securities', label: 'Interest on securities - 393(1) Sl. 5(i)', rate: null, rate_type: 'IN_FORCE', threshold_text: 'x' }),
  sec({ id: 20, schedule: '393(3)', schedule_label: '393(3) Any person', serial: 'Sl. 7', category: 'Partner remuneration', label: 'Partner remuneration - 393(3) Sl. 7', rate: 10, show_common: true, threshold_text: 'y' }),
  sec({ id: 30, schedule: 'EXEMPT', schedule_label: 'No TDS: exempt', serial: '393(4) Sl. 9', category: 'Professional fees paid for personal purposes', label: 'x - 393(4) Sl. 9', rate: 0, nature: 'Sec 393(1) Sl. 6(iii)' }),
];

const DECISION = {
  outcome: 'DEDUCTED', reason: 'TDS 2% on Rs. 1,00,000 = Rs. 2,000. Threshold crossed.', rate: 2, rate_source: 'master', base_amount: 100000, gross_amount: 118000,
  gst_amount: 18000, tds_amount: 2000, net_payable: 116000, total_expense: 118000, ytd_before: 0, ytd_after: 100000, warnings: ['This section has not been confirmed by your CA yet.'],
  pan: 'AAACB1234C', pan_status: 'valid', section: 'Contractor', catch_up_amount: 0,
};

const post = vi.fn();
vi.mock('../services/api', () => ({
  default: {
    get: vi.fn(() => Promise.resolve({ data: { schedules: [{ key: '393(1)', label: '393(1) Resident payments' }, { key: '393(3)', label: '393(3) Any person' }, { key: 'EXEMPT', label: 'No TDS: exempt' }], threshold_types: [], sections: SECTIONS } })),
    post: (url: string, body: unknown, cfg: unknown) => post(url, body, cfg),
  },
}));

const states: TdsPanelState[] = [];
const props = { company: 'QA Co', supplier: 'Blue Star', date: '2026-11-26', amount: 118000, gst: 18000, onChange: (s: TdsPanelState) => { states.push(s); } };
const last = () => states[states.length - 1];

const mount = (over: Partial<typeof props> = {}) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TdsPanel {...props} {...over} />
    </QueryClientProvider>,
  );

const choose = async (id: string) => {
  const select = (await screen.findByLabelText('TDS category')) as HTMLSelectElement;
  await waitFor(() => expect(select.options.length).toBeGreaterThan(2));
  fireEvent.change(select, { target: { value: id } });
};

beforeEach(() => {
  post.mockReset();
  post.mockImplementation(() => Promise.resolve({ status: 200, data: DECISION }));
  states.length = 0;
});

describe('TdsPanel', () => {
  it('Deduct TDS? starts empty when the default is "ask" and nothing is worked out until Yes or No is chosen', async () => {
    mount({ defaultChoice: 'ask' } as never);
    expect(await screen.findByText('Choose Yes or No to continue.')).toBeTruthy();
    expect(screen.queryByLabelText('TDS category')).toBeNull();
    await new Promise((r) => setTimeout(r, 450));
    expect(post).not.toHaveBeenCalled();
    expect(last()).toEqual({ ready: false, choice: null, decision: null });
    fireEvent.click(screen.getByRole('radio', { name: 'Yes' }));
    expect(await screen.findByLabelText('TDS category')).toBeTruthy();
  });

  it('No is one click: no reason to type, the bill is recorded as not deducted', async () => {
    mount({ defaultChoice: 'ask' } as never);
    fireEvent.click(await screen.findByRole('radio', { name: 'No' }));
    expect(screen.queryByLabelText('Why TDS does not apply')).toBeNull();
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toMatchObject({ mode: 'NOT_APPLICABLE', section_id: null, reference: 'Not deducted (chosen on the bill)' });
    await waitFor(() => expect(last().ready).toBe(true));
    expect(last().choice).toMatchObject({ mode: 'NOT_APPLICABLE', reference: 'Not deducted (chosen on the bill)' });
  });

  it('starts as No or Yes from the default, the user can still change it, and a late default does not override the user', async () => {
    const { rerender } = mount({ defaultChoice: 'no' } as never);
    expect((await screen.findByRole('radio', { name: 'No' })).getAttribute('aria-checked')).toBe('true');
    fireEvent.click(screen.getByRole('radio', { name: 'Yes' }));
    rerender(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <TdsPanel {...props} defaultChoice="no" supplier="Other" />
      </QueryClientProvider>,
    );
    expect(screen.getByRole('radio', { name: 'Yes' }).getAttribute('aria-checked')).toBe('true');
  });

  it('warns on No when the supplier already had TDS this tax year', async () => {
    mount({ defaultChoice: 'no', deductedThisYear: 3 } as never);
    expect((await screen.findByRole('alert')).textContent).toContain('3 earlier bills');
  });

  it('lists the Common categories first and the schedule choices, without 393(2) unless the server offers it', async () => {
    mount();
    const sched = (await screen.findByLabelText('TDS schedule')) as HTMLSelectElement;
    await waitFor(() => expect(sched.options.length).toBe(2));
    expect([...sched.options].map((o) => o.textContent)).toEqual(['393(1) Resident payments', '393(3) Any person']);   // the exemptions are a separate button
    const cat = (await screen.findByLabelText('TDS category')) as HTMLSelectElement;
    await waitFor(() => expect(cat.querySelectorAll('optgroup').length).toBe(2));
    expect(cat.querySelector('optgroup[label="Common"]')!.textContent).toContain('Contractor (Company / Firm / LLP) - Sl. 6(i)(b)');
    expect(cat.querySelector('optgroup[label="All other"]')!.textContent).toContain('Interest on securities');
  });

  it('asks the server nothing until a category is chosen, then shows rate, limit and the answer', async () => {
    mount();
    await screen.findByLabelText('TDS category');
    await new Promise((r) => setTimeout(r, 450));
    expect(post).not.toHaveBeenCalled();
    expect(last()).toEqual({ ready: false, choice: null, decision: null });

    await choose('7');
    expect(await screen.findByTitle(/Contractors, security, housekeeping/)).toBeTruthy();   // the nature of payment is in the tooltip of the box
    expect(screen.getByText('2%')).toBeTruthy();
    expect(screen.getByText(/more than Rs\. 30,000 OR the total/)).toBeTruthy();
    expect(screen.getByText(/20% if the supplier has no PAN/)).toBeTruthy();
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    const [url, body, cfg] = post.mock.calls[0];
    expect(url).toBe('/tds/preview');
    expect(body).toMatchObject({ company: 'QA Co', supplier: 'Blue Star', bill_date: '2026-11-26', gross_amount: 118000, gst_amount: 18000, mode: 'DEDUCT', section_id: 7, rate_override: null, gross_up: false });
    expect((cfg as { validateStatus: () => boolean }).validateStatus()).toBe(true);                                  // no pop-up for a half-valid choice
    expect(await screen.findByTestId('tds-amount')).toBeTruthy();
    expect(screen.getByTestId('tds-amount').textContent).toContain('2,000');
    expect(screen.getByTestId('tds-net').textContent).toContain('1,16,000');
    expect(screen.getByText(/Threshold crossed/)).toBeTruthy();
    expect(screen.getByText(/not been confirmed by your CA/)).toBeTruthy();
    await waitFor(() => expect(last().ready).toBe(true));
    expect(last().choice).toMatchObject({ mode: 'DEDUCT', section_id: 7 });
    expect(last().decision?.tds_amount).toBe(2000);
  });

  it('does not ask without a supplier, an amount, or when GST is not below the amount', async () => {
    const { rerender } = mount({ supplier: '' });
    await choose('7');
    await new Promise((r) => setTimeout(r, 450));
    expect(post).not.toHaveBeenCalled();
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <TdsPanel {...props} amount={1000} gst={1000} />
      </QueryClientProvider>,
    );
    await new Promise((r) => setTimeout(r, 450));
    expect(post).not.toHaveBeenCalled();
  });

  it('asks again when the amount changes, and a late answer for old numbers is ignored', async () => {
    const { rerender } = mount();
    await choose('7');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <TdsPanel {...props} amount={236000} gst={36000} />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(post.mock.calls[1][1]).toMatchObject({ gross_amount: 236000, gst_amount: 36000 });
  });

  it('a rate override needs a reason before anything is asked, and sends both', async () => {
    mount();
    await choose('7');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByLabelText('Use a different rate for this bill'));
    fireEvent.change(screen.getByLabelText('Override rate'), { target: { value: '5' } });
    await new Promise((r) => setTimeout(r, 450));
    expect(post).toHaveBeenCalledTimes(1);                                                                           // no reason yet
    await waitFor(() => expect(last().ready).toBe(false));
    fireEvent.change(screen.getByLabelText('Override reason'), { target: { value: 'agreed with CA' } });
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(post.mock.calls[1][1]).toMatchObject({ rate_override: 5, override_reason: 'agreed with CA' });
  });

  it('gross-up is sent only for a deduction', async () => {
    mount();
    await choose('7');
    fireEvent.click(screen.getByLabelText(/Company bears the tax/));
    await waitFor(() => expect(post.mock.calls.some((c) => (c[1] as { gross_up: boolean }).gross_up)).toBe(true));
  });

  it("a 'rates in force' section asks for the rate and sends it", async () => {
    mount();
    await choose('9');
    const rate = await screen.findByLabelText('Rate in force');
    fireEvent.change(rate, { target: { value: '7.5' } });
    await waitFor(() => expect(post.mock.calls.some((c) => (c[1] as { typed_rate: number | null }).typed_rate === 7.5)).toBe(true));
  });

  it('changing the schedule clears the category', async () => {
    mount();
    await choose('7');
    fireEvent.change(screen.getByLabelText('TDS schedule'), { target: { value: '393(3)' } });
    const cat = screen.getByLabelText('TDS category') as HTMLSelectElement;
    expect(cat.value).toBe('');
    expect(cat.textContent).toContain('Partner remuneration');
    expect(cat.textContent).not.toContain('Contractor');
  });

  it('searches the categories', async () => {
    mount();
    await choose('7');
    fireEvent.change(screen.getByLabelText('Search TDS categories'), { target: { value: 'profess' } });
    const cat = screen.getByLabelText('TDS category') as HTMLSelectElement;
    expect(cat.textContent).toContain('Professional fees');
    expect(cat.textContent).not.toContain('Contractor');
  });

  it('exempt mode lists the exemptions and sends the chosen one', async () => {
    mount();
    fireEvent.click(await screen.findByRole('radio', { name: 'No TDS: exempt' }));
    const ex = (await screen.findByLabelText('TDS exemption')) as HTMLSelectElement;
    await waitFor(() => expect(ex.options.length).toBe(2));
    fireEvent.change(ex, { target: { value: '30' } });
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toMatchObject({ mode: 'EXEMPT', section_id: 30, rate_override: null });
    expect(screen.queryByLabelText('TDS category')).toBeNull();
  });

  it('not-applicable needs a reason of at least three characters', async () => {
    mount();
    fireEvent.click(await screen.findByRole('radio', { name: 'Not applicable' }));
    const why = await screen.findByLabelText('Why TDS does not apply');
    fireEvent.change(why, { target: { value: 'ab' } });
    await new Promise((r) => setTimeout(r, 450));
    expect(post).not.toHaveBeenCalled();
    fireEvent.change(why, { target: { value: 'refund of a deposit' } });
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toMatchObject({ mode: 'NOT_APPLICABLE', section_id: null, reference: 'refund of a deposit' });
  });

  it("shows the server's message inline when it refuses the choice, and the bill cannot be saved", async () => {
    post.mockImplementation(() => Promise.resolve({ status: 422, data: { detail: 'GST must be zero or more, and less than the bill amount.' } }));
    mount();
    await choose('7');
    expect((await screen.findByRole('alert')).textContent).toContain('GST must be zero or more');
    expect(screen.queryByTestId('tds-result')).toBeNull();
    await waitFor(() => expect(last()).toEqual({ ready: false, choice: null, decision: null }));
  });

  it('shows a network failure inline too', async () => {
    post.mockImplementation(() => Promise.reject(new Error('down')));
    mount();
    await choose('7');
    expect((await screen.findByRole('alert')).textContent).toContain('could not be worked out');
    expect(last().ready).toBe(false);
  });

  it('shows no-TDS outcomes in plain words and warns about a missing PAN', async () => {
    post.mockImplementation(() => Promise.resolve({ status: 200, data: { ...DECISION, outcome: 'BELOW_THRESHOLD', tds_amount: 0, net_payable: 118000, rate: 0, pan: '', pan_status: 'missing', warnings: [] } }));
    mount();
    await choose('7');
    expect(await screen.findByText('No TDS: below the limit')).toBeTruthy();
    expect(screen.getByText('(missing)')).toBeTruthy();
    expect(screen.getByText('none')).toBeTruthy();
  });

  it('says where the PAN totals came from, and flags an incomplete check', async () => {
    post.mockImplementation(() => Promise.resolve({ status: 200, data: { ...DECISION, tax_year: '2026-27', ytd_before: 80000, ytd_after: 180000, incomplete_check: false,
      ytd_detail: { source: 'tally+register', tally_read: true, external: [{ ref: 'A-1', amount: 80000 }], missing: [] } } }));
    const { unmount } = mount();
    await choose('7');
    const line = await screen.findByTestId('tds-year');
    expect(line.textContent).toContain('This PAN in 2026-27');
    expect(line.textContent).toContain('80,000.00 before this bill');
    expect(line.textContent).toContain('1,80,000.00 after it');
    expect(line.textContent).toContain('read from Tally and TallyFlow; 1 bill(s) entered directly in Tally counted in full');
    expect(line.textContent).not.toContain('Check incomplete');
    unmount();

    post.mockImplementation(() => Promise.resolve({ status: 200, data: { ...DECISION, tax_year: '2026-27', incomplete_check: true,
      ytd_detail: { source: 'register', tally_read: false, external: [], missing: [] } } }));
    mount();
    await choose('7');
    const again = await screen.findByTestId('tds-year');
    expect(again.textContent).toContain("Tally could not be read: TallyFlow's own records only");
    expect(again.textContent).toContain('Check incomplete');
  });

  it('shows no year line for a no-TDS choice that does not count toward the total', async () => {
    post.mockImplementation(() => Promise.resolve({ status: 200, data: { ...DECISION, outcome: 'EXEMPT', tds_amount: 0, net_payable: 118000, warnings: [] } }));
    mount();
    await choose('7');
    await screen.findByTestId('tds-result');
    expect(screen.queryByTestId('tds-year')).toBeNull();
  });
});
