import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { X, KeyRound, Server, ShieldAlert, IndianRupee, CalendarClock } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import api from '../../services/api';
import { TallyConnectionStatus } from '../../types';
import { TallyPicker } from '../Tally/TallyPicker';
import { CashLimitModal } from './CashLimitModal';
import { StorageLocations } from './StorageLocations';
import { CreditDaysModal } from './CreditDaysModal';

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const SettingsModal: React.FC<SettingsModalProps> = ({ isOpen, onClose }) => {
  const { user, updateUserPassword, isAdmin, selectedCompany } = useAuth();
  const [cashOpen, setCashOpen] = useState(false);
  const [creditOpen, setCreditOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const { success, error } = useToast();

  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const tallyQuery = useQuery<TallyConnectionStatus>({
    queryKey: ['tally-connection'],
    queryFn: async () => (await api.get<TallyConnectionStatus>('/tally/connection')).data,
    enabled: isOpen && !!user && !user.must_change_password,
    staleTime: 0,
    retry: false,
  });

  const adminTools = isOpen && !!user && !user.must_change_password && isAdmin();

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (newPassword.length < 8) {
      error('Password Too Short', 'New password must be at least 8 characters long.');
      return;
    }

    if (newPassword !== confirmPassword) {
      error('Passwords Do Not Match', 'New password and confirmation must match exactly.');
      return;
    }

    setIsSubmitting(true);
    try {
      await updateUserPassword({
        old_password: oldPassword,
        new_password: newPassword,
      });
      success('Password Updated', 'Your password has been changed successfully.');
      setOldPassword('');
      setNewPassword('');
      setConfirmPassword('');
      onClose();
    } catch {
      // Toast is handled by api interceptor
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4" role="dialog" aria-modal="true">
      <div className="bg-surface border border-border rounded-lg shadow-2xl max-w-md w-full overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-surface-raised">
          <div className="flex items-center gap-2">
            <Server className="w-4 h-4 text-primary" />
            <h3 className="font-bold text-sm text-text">Settings & System Info</h3>
          </div>
          <button
            data-dialog-close onClick={onClose}
            className="text-text-muted hover:text-text p-1 transition-colors rounded"
            aria-label="Close settings"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Content */}
        <div className="p-4 space-y-4 max-h-[80vh] overflow-y-auto">
          {/* Tally Gateway Card */}
          <div className="p-3 bg-surface-raised rounded border border-border space-y-2">
            <div className="text-xs font-semibold text-text flex items-center gap-1.5">
              <Server className="w-3.5 h-3.5 text-primary" />
              <span>Tally Prime Connection</span>
            </div>
            <div className="grid grid-cols-2 gap-2 text-2xs">
              <div>
                <span className="text-text-muted block">Host / Address:</span>
                <span className="font-mono text-text font-bold">{tallyQuery.data?.host ?? '127.0.0.1'}</span>
              </div>
              <div>
                <span className="text-text-muted block">ODBC / XML Port:</span>
                <span className="font-mono text-text font-bold">
                  {tallyQuery.data?.port ?? '-'}
                  {tallyQuery.data && (
                    <span className={tallyQuery.data.online ? 'text-emerald-400' : 'text-rose-400'}>
                      {tallyQuery.data.online ? ' (online)' : ' (offline)'}
                    </span>
                  )}
                </span>
              </div>
              <div>
                <span className="text-text-muted block">Protocol:</span>
                <span className="font-mono text-text font-bold">HTTP / XML</span>
              </div>
              <div>
                <span className="text-text-muted block">Current User:</span>
                <span className="font-mono text-text font-bold">{user?.username}</span>
              </div>
            </div>
            {!user?.must_change_password && (
              <div className="pt-2 border-t border-border">
                <TallyPicker
                  status={tallyQuery.data}
                  isLoading={tallyQuery.isFetching}
                  onRefresh={() => tallyQuery.refetch()}
                />
              </div>
            )}
          </div>

          {adminTools && (
            <div className="p-3 bg-surface-raised rounded border border-border space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className="text-xs font-semibold text-text flex items-center gap-1.5">
                  <IndianRupee className="w-3.5 h-3.5 text-primary" /> Cash rules (single payment limit, day notice)
                </div>
                <button type="button" onClick={() => setCashOpen(true)}
                  className="px-2.5 py-1 text-2xs font-bold rounded border border-border hover:bg-surface">
                  Change rule
                </button>
              </div>
              <div className="flex items-center justify-between gap-2 pt-1 border-t border-border">
                <div className="text-xs font-semibold text-text flex items-center gap-1.5">
                  <CalendarClock className="w-3.5 h-3.5 text-primary" /> Credit days (due dates){selectedCompany ? ` - ${selectedCompany}` : ''}
                </div>
                <button type="button" disabled={!selectedCompany} onClick={() => setCreditOpen(true)}
                  className="shrink-0 px-2.5 py-1 text-2xs font-bold rounded border border-border hover:bg-surface disabled:opacity-50">
                  Change days
                </button>
              </div>
              <div className="flex items-center justify-between gap-2 pt-1 border-t border-border">
                <div className="text-2xs text-text-muted">
                  Voucher folders follow Tally's Vch No. If Tally renumbered vouchers, refresh them for the current company.
                </div>
                <button type="button" disabled={refreshing}
                  onClick={async () => {
                    setRefreshing(true);
                    try {
                      const r = (await api.post('/vouchers/refresh', { company: selectedCompany })).data;
                      success('Vch numbers refreshed', `${r.changed.length} folder(s) renamed, ${r.unchanged} unchanged.`);
                    } catch {
                      // message shown by the api layer
                    } finally {
                      setRefreshing(false);
                    }
                  }}
                  className="shrink-0 px-2.5 py-1 text-2xs font-bold rounded border border-border hover:bg-surface disabled:opacity-50">
                  {refreshing ? 'Refreshing...' : 'Refresh Vch numbers'}
                </button>
              </div>
              <StorageLocations />
            </div>
          )}
          {cashOpen && <CashLimitModal onClose={() => setCashOpen(false)} />}
          {creditOpen && selectedCompany && <CreditDaysModal company={selectedCompany} onClose={() => setCreditOpen(false)} />}

          {/* Change Password Form */}
          <form onSubmit={handleSubmit} className="space-y-3 pt-1">
            <div className="text-xs font-semibold text-text flex items-center gap-1.5 border-b border-border pb-1">
              <KeyRound className="w-3.5 h-3.5 text-accent" />
              <span>Change Account Password</span>
            </div>

            {user?.must_change_password && (
              <div className="p-2.5 bg-accent/10 border border-accent/30 rounded text-2xs text-text flex items-start gap-2">
                <ShieldAlert className="w-4 h-4 text-accent shrink-0 mt-0.5" />
                <span>
                  <strong>Security Requirement:</strong> You are currently using the default system password. You must update your password before accessing operational ERP workflows.
                </span>
              </div>
            )}

            <div>
              <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                Current Password
              </label>
              <input
                type="password"
                required
                value={oldPassword}
                onChange={(e) => setOldPassword(e.target.value)}
                placeholder="Enter current password"
                className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary transition-colors"
              />
            </div>

            <div>
              <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                New Password (min 8 characters)
              </label>
              <input
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Enter new strong password"
                className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary transition-colors"
              />
            </div>

            <div>
              <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                Confirm New Password
              </label>
              <input
                type="password"
                required
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Confirm new password"
                className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary transition-colors"
              />
            </div>

            <div className="pt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-3 py-1.5 text-xs text-text-muted hover:text-text rounded border border-border hover:bg-surface-raised transition-colors"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isSubmitting}
                className="px-3 py-1.5 text-xs font-bold text-white bg-primary hover:bg-primary-hover rounded shadow transition-colors disabled:opacity-50"
              >
                {isSubmitting ? 'Updating...' : 'Update Password'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
};
