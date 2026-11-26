import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../../context/AuthContext';
import api from '../../services/api';
import type { TdsSettings } from '../../types';

/** TDS switch of the chosen company (off unless an administrator turned it on). */
export function useTdsSettings(company?: string) {
  const { user } = useAuth();
  return useQuery<TdsSettings>({
    queryKey: ['tds-settings', company],
    queryFn: async () => (await api.get<TdsSettings>('/tds/settings', { params: { company } })).data,
    enabled: !!user && !!company,
    staleTime: 30000,
    retry: false,
  });
}

export const TDS_THRESHOLD_LABEL: Record<string, string> = {
  PER_PAYMENT: 'One payment above the limit',
  ANNUAL: 'Year total above the limit',
  PER_PAYMENT_OR_ANNUAL: 'One payment OR year total above the limits',
  PER_MONTH: 'Per month',
  EXCESS_ONLY: 'Only the part above the limit',
  NIL: 'No threshold',
};
