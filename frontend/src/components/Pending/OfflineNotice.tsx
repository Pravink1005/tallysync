import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { CloudOff } from 'lucide-react';
import api from '../../services/api';
import { HealthStatus } from '../../types';

/** "12-11-2026 10:30" -> "10:30 today" / "12-11 10:30". */
export function formatAsOf(asOf?: string | null): string {
  if (!asOf) return '';
  const [d, t] = asOf.split(' ');
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  if (d === today) return `${t} today`;
  const [y, m, day] = d.split('-');
  return `${day}-${m}-${y} ${t}`;
}

/**
 * Shown on Add Bill / Pay Bill while Tally is offline: the user can keep
 * working, entries are saved and posted later.
 */
export const OfflineNotice: React.FC<{ asOf?: string | null; what: string }> = ({ asOf, what }) => {
  const { data } = useQuery<HealthStatus>({
    queryKey: ['health'],
    queryFn: async () => (await api.get<HealthStatus>('/health')).data,
    refetchInterval: 10000,
  });
  if (!data || data.tally_online) return null;
  return (
    <div className="flex items-start gap-3 p-3 rounded-lg border border-amber-500/40 bg-amber-500/10 text-xs text-text" role="status">
      <CloudOff className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
      <div className="space-y-0.5">
        <div className="font-bold text-sm">Tally Prime is offline. You can keep working.</div>
        <div className="text-text-muted">
          {what} you save now are kept safely in TallyFlow and posted to Tally when it is back (see{' '}
          <Link to="/pending" className="text-primary font-semibold underline" tabIndex={-1}>
            Pending
          </Link>
          ).
          {asOf ? ` Supplier and ledger lists are as of ${formatAsOf(asOf)}.` : ''}
        </div>
      </div>
    </div>
  );
};
