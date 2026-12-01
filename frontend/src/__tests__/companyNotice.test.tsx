import React from 'react';
import '@testing-library/jest-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const state = { online: true as boolean | undefined, companies: ['Alpha', 'Beta'], company: 'Alpha' };
const refresh = vi.fn(() => Promise.resolve(state.companies));
vi.mock('../components/Common/useCompanies', () => ({
  useTallyOnline: () => state.online,
  useCompanies: () => ({ companies: state.companies, company: state.company, setCompany: () => {}, refresh }),
  refreshCompanies: (...a: unknown[]) => refresh(...(a as [])),
}));

import { CompanyOptions } from '../components/Common/CompanyOptions';
import { CompanyNotice } from '../components/Tally/CompanyNotice';

const wrap = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

describe('company list and notices', () => {
  beforeEach(() => { state.online = true; state.companies = ['Alpha', 'Beta']; state.company = 'Alpha'; refresh.mockClear(); });

  it('marks the names as last known while Tally is offline', () => {
    state.online = false;
    wrap(<select><CompanyOptions companies={['Alpha']} /></select>);
    expect(screen.getByRole('option').textContent).toBe('Alpha (last known, Tally offline)');
  });

  it('shows plain names while Tally answers', () => {
    wrap(<select><CompanyOptions companies={['Alpha']} /></select>);
    expect(screen.getByRole('option').textContent).toBe('Alpha');
  });

  it('says nothing while the chosen company is open', () => {
    wrap(<CompanyNotice />);
    expect(screen.queryByTestId('company-notice')).toBeNull();
  });

  it('says so when no company is open in Tally', () => {
    state.companies = [];
    wrap(<CompanyNotice />);
    expect(screen.getByTestId('company-notice').textContent).toContain('No company is open in Tally Prime');
    fireEvent.click(screen.getByRole('button', { name: /Refresh/ }));
    expect(refresh).toHaveBeenCalled();
  });

  it('tells which company was closed and which one TallyFlow moved to', () => {
    const view = wrap(<CompanyNotice />);
    state.companies = ['Beta']; state.company = 'Beta';                  // Alpha is closed in Tally; the app moves to Beta
    view.rerender(<QueryClientProvider client={new QueryClient()}><CompanyNotice /></QueryClientProvider>);
    const text = screen.getByTestId('company-notice').textContent || '';
    expect(text).toContain('"Alpha" is closed in Tally');
    expect(text).toContain('moved to "Beta"');
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByTestId('company-notice')).toBeNull();
  });

  it('keeps quiet while Tally is offline (the Launch button and the offline notices handle that)', () => {
    state.online = false; state.companies = [];
    wrap(<CompanyNotice />);
    expect(screen.queryByTestId('company-notice')).toBeNull();
  });
});
