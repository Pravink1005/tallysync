import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('../context/ToastContext', () => ({ useToast: () => ({ addToast: vi.fn(), success: vi.fn(), error: vi.fn() }) }));
vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ user: { role: 'admin', username: 'admin' } }),
}));

vi.mock('../services/api', () => {
  const get = vi.fn(async (url: string, cfg?: { params?: Record<string, any> }) => {
    if (url === '/companies') return { data: ['QA Co'] };
    if (url === '/users') return { data: [{ username: 'admin' }] };
    if (url === '/audit/actions') {
      return { data: { actions: ['BANK_RECON_FINISHED', 'BILL_CREATE', 'JOURNAL_CREATED', 'JOURNAL_DELETED'] } };
    }
    if (url === '/audit/logs') {
      const action = cfg?.params?.action;
      const items = [
        {
          log_id: 'l-1',
          timestamp: '2026-12-17 10:00:00',
          username: 'admin',
          role: 'admin',
          action: 'JOURNAL_CREATED',
          company: 'QA Co',
          target_ref: 'JV-01',
          diff_summary: 'Journal Rs. 15,000.00',
          status: 'SUCCESS',
        },
        {
          log_id: 'l-2',
          timestamp: '2026-12-17 10:05:00',
          username: 'admin',
          role: 'admin',
          action: 'JOURNAL_DELETED',
          company: 'QA Co',
          target_ref: 'JV-01',
          diff_summary: 'Deleted Journal',
          status: 'SUCCESS',
        },
      ].filter((x) => !action || x.action === action);
      return { data: { items, total: items.length, page: 1, pages: 1, page_size: 15 } };
    }
    return { data: {} };
  });
  const api = { get, post: vi.fn() };
  return { api, default: api };
});

import { AuditLogsPage } from '../pages/AuditLogsPage';
import { api } from '../services/api';

describe('AuditLogsPage dynamic action filters and badges', () => {
  beforeEach(() => {
    vi.mocked(api.get).mockClear();
  });

  it('loads all backend actions into Action Type dropdown and filters by JOURNAL_CREATED', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AuditLogsPage />
      </QueryClientProvider>,
    );

    const select = (await screen.findByLabelText('Action Type')) as HTMLSelectElement;
    await waitFor(() =>
      expect(Array.from(select.options).map((o) => o.value)).toContain('BANK_RECON_FINISHED'),
    );
    expect(Array.from(select.options).map((o) => o.value)).toContain('JOURNAL_CREATED');

    fireEvent.change(select, { target: { value: 'JOURNAL_CREATED' } });
    await waitFor(() =>
      expect(api.get).toHaveBeenCalledWith(
        '/audit/logs',
        expect.objectContaining({ params: expect.objectContaining({ action: 'JOURNAL_CREATED' }) }),
      ),
    );
  });
});
