import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { PendingPostResult, PendingSummary } from '../../types';

/** Whether this user can save bills/payments, and therefore has a Pending list. */
export function useCanUsePending(): boolean {
  const { hasPermission } = useAuth();
  return hasPermission('add_bill') || hasPermission('pay_bill');
}

/** Counts of entries saved while Tally was offline (polled every 10 s). */
export function usePendingSummary() {
  const { user } = useAuth();
  const canUse = useCanUsePending();
  return useQuery<PendingSummary>({
    queryKey: ['pending-summary'],
    queryFn: async () => (await api.get<PendingSummary>('/pending/summary')).data,
    enabled: !!user && !user.must_change_password && canUse,
    refetchInterval: 10000,
    retry: false,
  });
}

/** Refresh everything that changes when entries are saved or posted. */
export function useRefreshPending() {
  const queryClient = useQueryClient();
  return () => {
    queryClient.invalidateQueries({ queryKey: ['pending-summary'] });
    queryClient.invalidateQueries({ queryKey: ['pending'] });
    queryClient.invalidateQueries({ queryKey: ['unpaid_bills'] });
  };
}

/** "Post to Tally" for all waiting entries, or the given ids. Shows the result as a toast. */
export function usePostPending() {
  const refresh = useRefreshPending();
  const { success, error, info } = useToast();
  return useMutation({
    mutationFn: async (ids?: string[]) =>
      (await api.post<PendingPostResult>('/pending/post', { ids: ids && ids.length ? ids : null })).data,
    onSuccess: (r) => {
      refresh();
      const parts: string[] = [];
      if (r.posted) parts.push(`${r.posted} posted`);
      if (r.failed) parts.push(`${r.failed} need attention`);
      if (r.stopped_offline) parts.push('Tally went offline again, the rest will wait');
      const text = parts.join(', ') || 'Nothing to post';
      if (r.failed || r.stopped_offline) error('Posting to Tally', `${text}. See the Pending screen.`);
      else if (r.posted) success('Posted to Tally', text);
      else info('Posting to Tally', text);
    },
    onError: () => refresh(), // message shown by the api interceptor
  });
}
