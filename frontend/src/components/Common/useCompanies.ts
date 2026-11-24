import { useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../services/api';

/** Companies open in Tally, and the one chosen on every tab (kept in AuthContext). */
export function useCompanies() {
  const { selectedCompany, setSelectedCompany } = useAuth();
  const { data: companies = [] } = useQuery<string[]>({
    queryKey: ['companies'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/companies');
        if (Array.isArray(res.data)) return res.data;
        if (res.data && Array.isArray(res.data.companies)) return res.data.companies;
        return [];
      } catch {
        return [];
      }
    },
    staleTime: 60000,
  });
  useEffect(() => {
    if (companies.length && !companies.includes(selectedCompany)) setSelectedCompany(companies[0]);
  }, [companies, selectedCompany, setSelectedCompany]);
  return { companies, company: selectedCompany, setCompany: setSelectedCompany };
}
