import { useEffect } from 'react';
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../services/api';
import type { HealthStatus } from '../../types';

/** The companies list as the server returns it (a plain list, or { companies: [...] }). */
export const companyList = (data: any): string[] =>
  Array.isArray(data) ? data : data && Array.isArray(data.companies) ? data.companies : [];

/** Ask Tally for the open companies right now (not the copy kept for a few seconds) and update every company list. */
export async function refreshCompanies(qc: QueryClient): Promise<string[]> {
  const res = await api.get<any>('/companies', { params: { refresh: true } });
  const list = companyList(res.data);
  qc.setQueryData(['companies'], list);
  await qc.invalidateQueries({ queryKey: ['health'] });
  return list;
}

/** Is Tally Prime answering? (the same status the header shows, checked every 10 s) */
export function useTallyOnline(): boolean | undefined {
  const { data } = useQuery<HealthStatus>({
    queryKey: ['health'],
    queryFn: async () => (await api.get<HealthStatus>('/health')).data,
    refetchInterval: 10000,
  });
  return data?.tally_online;
}

/** Companies open in Tally Prime, and the one chosen on every tab (kept in AuthContext). */
export function useCompanies() {
  const { selectedCompany, setSelectedCompany } = useAuth();
  const qc = useQueryClient();
  const { data: companies = [] } = useQuery<string[]>({
    queryKey: ['companies'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/companies');
        return companyList(res.data);
      } catch {
        return [];
      }
    },
    staleTime: 4000,
    refetchInterval: 6000,   // a company opened or closed in Tally shows within a few seconds
  });
  useEffect(() => {
    if (companies.length && !companies.includes(selectedCompany)) setSelectedCompany(companies[0]);
  }, [companies, selectedCompany, setSelectedCompany]);
  return { companies, company: selectedCompany, setCompany: setSelectedCompany, refresh: () => refreshCompanies(qc) };
}
