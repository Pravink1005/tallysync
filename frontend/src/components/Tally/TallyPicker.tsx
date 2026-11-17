import React, { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Loader2, RefreshCw, Server } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';
import { TallyConnectionStatus } from '../../types';

interface TallyPickerProps {
  status: TallyConnectionStatus | undefined;
  isLoading: boolean;
  onRefresh: () => void;
  /** Called after a successful switch. */
  onSwitched?: (next: TallyConnectionStatus) => void;
  /** Show the "other PC / custom port" form. */
  showManual?: boolean;
}

/** Folder of the Tally install, e.g. "C:\Program Files\TallyPrime". */
const installFolder = (exe: string) => exe.replace(/\\tally\.exe$/i, '') || 'Tally Prime';

export const TallyPicker: React.FC<TallyPickerProps> = ({ status, isLoading, onRefresh, onSwitched, showManual = true }) => {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [manualHost, setManualHost] = useState('');
  const [manualPort, setManualPort] = useState('');

  const switchMutation = useMutation({
    mutationFn: async (target: { host: string; port: number }) => {
      const res = await api.put<TallyConnectionStatus>('/tally/connection', target);
      return res.data;
    },
    onSuccess: (next) => {
      queryClient.setQueryData(['tally-connection'], next);
      // Everything read from the previous Tally is now stale.
      queryClient.invalidateQueries();
      toast('success', 'Tally Prime switched', `Now using Tally on ${next.host}:${next.port}.`);
      onSwitched?.(next);
    },
  });

  const isCurrent = (port: number) =>
    !!status && (status.host === '127.0.0.1' || status.host === 'localhost') && status.port === port;

  const submitManual = (e: React.FormEvent) => {
    e.preventDefault();
    const port = parseInt(manualPort, 10);
    if (!port || port < 1 || port > 65535) {
      toast('error', 'Invalid port', 'Enter a port between 1 and 65535 (Tally default is 9000).');
      return;
    }
    switchMutation.mutate({ host: manualHost.trim() || '127.0.0.1', port });
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-2xs text-text-muted">Tally Prime running on this PC</span>
        <button
          type="button"
          onClick={onRefresh}
          disabled={isLoading}
          className="flex items-center gap-1 text-2xs text-primary hover:underline disabled:opacity-50"
        >
          <RefreshCw className={`w-3 h-3 ${isLoading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {isLoading && !status && (
        <div className="flex items-center gap-2 text-2xs text-text-muted py-2">
          <Loader2 className="w-3.5 h-3.5 animate-spin" /> Looking for Tally Prime...
        </div>
      )}

      {status && status.instances.length === 0 && (
        <div className="text-2xs text-text-muted p-2.5 rounded border border-border bg-surface">
          No Tally Prime with its XML server enabled is running on this PC. Open Tally Prime (F1 &gt; Settings &gt;
          Connectivity: TallyPrime acts as <strong>Server</strong> or <strong>Both</strong>), then click Refresh.
        </div>
      )}

      <ul className="space-y-1.5">
        {status?.instances.map((inst) => {
          const current = isCurrent(inst.port);
          return (
            <li
              key={inst.port}
              className={`flex items-center justify-between gap-3 p-2.5 rounded border ${
                current ? 'border-emerald-500/40 bg-emerald-500/5' : 'border-border bg-surface'
              }`}
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-text">
                  <Server className="w-3.5 h-3.5 text-primary shrink-0" />
                  Port {inst.port}
                  {current && (
                    <span className="flex items-center gap-1 text-3xs font-bold uppercase text-emerald-400">
                      <CheckCircle2 className="w-3 h-3" /> In use
                    </span>
                  )}
                </div>
                <div className="text-2xs text-text-muted truncate" title={inst.exe}>
                  {inst.exe ? installFolder(inst.exe) : 'Tally Prime'}
                </div>
                <div className="text-2xs text-text truncate">
                  {inst.companies.length ? `Companies: ${inst.companies.join(', ')}` : 'No company open'}
                </div>
              </div>
              {(!current || status?.needs_choice) && (
                <button
                  type="button"
                  disabled={switchMutation.isPending}
                  onClick={() => switchMutation.mutate({ host: '127.0.0.1', port: inst.port })}
                  className="shrink-0 px-3 py-1.5 text-2xs font-bold rounded bg-primary text-white hover:bg-primary-hover disabled:opacity-50"
                >
                  {current ? 'Keep this one' : 'Use this Tally'}
                </button>
              )}
            </li>
          );
        })}
      </ul>

      {status && status.blocked.length > 0 && (
        <div className="flex items-start gap-2 p-2.5 rounded border border-accent/40 bg-accent/10 text-2xs text-text">
          <AlertTriangle className="w-3.5 h-3.5 text-accent shrink-0 mt-0.5" />
          <span>
            {status.blocked.length === 1 ? 'One Tally Prime is' : `${status.blocked.length} Tally Prime windows are`} running
            without a usable XML port. Two Tallys cannot share a port: in that Tally press F1 &gt; Settings &gt;
            Connectivity, set a different <strong>Port</strong> (e.g. 9001), restart it, then click Refresh.
          </span>
        </div>
      )}

      {showManual && (
        <form onSubmit={submitManual} className="pt-1 space-y-1.5">
          <span className="text-2xs text-text-muted block">Tally on another PC or a custom port</span>
          <div className="flex gap-2">
            <input
              value={manualHost}
              onChange={(e) => setManualHost(e.target.value)}
              placeholder="127.0.0.1 or 192.168.1.50"
              className="flex-1 min-w-0 px-2 py-1.5 text-xs rounded border border-border bg-surface text-text font-mono"
              aria-label="Tally host"
            />
            <input
              value={manualPort}
              onChange={(e) => setManualPort(e.target.value.replace(/\D/g, ''))}
              placeholder="9000"
              inputMode="numeric"
              className="w-20 px-2 py-1.5 text-xs rounded border border-border bg-surface text-text font-mono"
              aria-label="Tally port"
            />
            <button
              type="submit"
              disabled={switchMutation.isPending || !manualPort}
              className="px-3 py-1.5 text-2xs font-bold rounded border border-primary text-primary hover:bg-primary/10 disabled:opacity-50"
            >
              Connect
            </button>
          </div>
        </form>
      )}
    </div>
  );
};
