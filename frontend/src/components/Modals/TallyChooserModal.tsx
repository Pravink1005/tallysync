import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Server, X } from 'lucide-react';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { TallyConnectionStatus } from '../../types';
import { TallyPicker } from '../Tally/TallyPicker';

/**
 * Shown once after login when 2+ Tally Prime instances are running on this PC
 * and none of them has been chosen before. The choice is remembered, so the
 * question only comes back if that Tally is not running next time.
 */
export const TallyChooserModal: React.FC = () => {
  const { user } = useAuth();
  const [dismissed, setDismissed] = useState(false);

  const { data, isFetching, refetch } = useQuery<TallyConnectionStatus>({
    queryKey: ['tally-connection'],
    queryFn: async () => (await api.get<TallyConnectionStatus>('/tally/connection')).data,
    enabled: !!user && !user.must_change_password,
    staleTime: Infinity,
    retry: false,
  });

  if (!data?.needs_choice || dismissed) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true">
      <div className="w-full max-w-lg bg-surface border border-border rounded-lg shadow-xl">
        <div className="flex items-center justify-between px-4 py-3 border-b border-border">
          <div className="flex items-center gap-2">
            <Server className="w-4 h-4 text-primary" />
            <h3 className="font-bold text-sm text-text">Choose Tally Prime</h3>
          </div>
          <button
            data-dialog-close
            onClick={() => setDismissed(true)}
            className="text-text-muted hover:text-text p-1 rounded"
            aria-label="Decide later"
            title={`Decide later (keeps using port ${data.port} for now)`}
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-4 space-y-3">
          <p className="text-xs text-text">
            {data.instances.length} Tally Prime instances are running on this PC. Choose the one TallyFlow should post
            to. TallyFlow remembers your choice; you can change it anytime in <strong>Settings</strong>.
          </p>
          <TallyPicker
            status={data}
            isLoading={isFetching}
            onRefresh={() => refetch()}
            onSwitched={() => setDismissed(true)}
            showManual={false}
          />
        </div>
      </div>
    </div>
  );
};
