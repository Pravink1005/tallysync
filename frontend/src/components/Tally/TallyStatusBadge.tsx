import React from 'react';
import { useQuery } from '@tanstack/react-query';
import api from '../../services/api';
import { HealthStatus } from '../../types';

/** Live Tally Prime status (shares the header's 'health' query, no extra polling). */
export const TallyStatusBadge: React.FC = () => {
  const { data } = useQuery<HealthStatus>({
    queryKey: ['health'],
    queryFn: async () => (await api.get<HealthStatus>('/health')).data,
    refetchInterval: 10000,
  });
  const online = data?.tally_online ?? false;
  const port = data?.tally_port ?? 9000;

  return (
    <div
      className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-semibold shadow-xs ${
        online ? 'bg-surface border-border text-text' : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
      }`}
      title={online ? `Connected to Tally Prime on port ${port}` : `Tally Prime on port ${port} is not reachable`}
    >
      <span className={`w-2 h-2 rounded-full ${online ? 'bg-success animate-pulse' : 'bg-rose-500'}`} />
      <span>{data ? (online ? `Tally Prime connected (port ${port})` : 'Tally Prime offline') : 'Checking Tally...'}</span>
    </div>
  );
};
