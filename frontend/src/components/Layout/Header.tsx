import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Building2, LogOut, Moon, Sun, Settings, Users } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useTheme } from '../../context/ThemeContext';
import api from '../../services/api';
import { HealthStatus } from '../../types';

interface HeaderProps {
  onOpenSettings: () => void;
  onOpenUserManagement: () => void;
}

export const Header: React.FC<HeaderProps> = ({ onOpenSettings, onOpenUserManagement }) => {
  const { user, selectedCompany, setSelectedCompany, logout, isAdmin } = useAuth();
  const { resolvedTheme, toggleTheme } = useTheme();

  // Fetch loaded companies
  const { data: companiesData } = useQuery({
    queryKey: ['companies'],
    queryFn: async () => {
      const res = await api.get<{ companies: string[] }>('/companies');
      return res.data.companies;
    },
    staleTime: 30000,
  });

  // Poll health status every 10 seconds
  const { data: healthData } = useQuery<HealthStatus>({
    queryKey: ['health'],
    queryFn: async () => {
      const res = await api.get<HealthStatus>('/health');
      return res.data;
    },
    refetchInterval: 10000,
  });

  const isTallyOnline = healthData?.tally_online ?? false;
  const companies = companiesData || ['Demo_new'];

  return (
    <header className="bg-surface border-b border-border px-4 py-2 flex items-center justify-between shadow-sm sticky top-0 z-30">
      {/* Brand & Tally Status */}
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded bg-primary flex items-center justify-center font-bold text-white text-xs tracking-wider shadow">
            TF
          </div>
          <span className="font-bold text-sm tracking-tight text-text">
            TallyFlow
          </span>
        </div>

        {/* Tally Connectivity Badge */}
        <div
          className={`flex items-center gap-1.5 px-2 py-0.5 rounded text-2xs font-semibold border ${
            isTallyOnline
              ? 'bg-success/10 border-success/30 text-success'
              : 'bg-error/10 border-error/30 text-error'
          }`}
          title={isTallyOnline ? 'Tally Prime Gateway active on port 9000' : 'Tally Prime Gateway offline or unreachable'}
        >
          <span className={`w-1.5 h-1.5 rounded-full ${isTallyOnline ? 'bg-success animate-pulse' : 'bg-error'}`} />
          <span>{isTallyOnline ? 'TALLY PRIME CONNECTED' : 'TALLY OFFLINE'}</span>
        </div>
      </div>


      {/* Right: Actions, User Tag, Theme Toggle, Logout */}
      <div className="flex items-center gap-2">
        {/* Admin User Management Button */}
        {isAdmin() && (
          <button
            onClick={onOpenUserManagement}
            className="flex items-center gap-1 px-2 py-1 text-xs text-text-muted hover:text-text hover:bg-surface-raised rounded border border-transparent hover:border-border transition-colors"
            title="User Management & Provisioning"
          >
            <Users className="w-3.5 h-3.5 text-primary" />
            <span className="hidden sm:inline">Users</span>
          </button>
        )}

        {/* Settings Button */}
        <button
          onClick={onOpenSettings}
          className="p-1.5 text-text-muted hover:text-text hover:bg-surface-raised rounded border border-transparent hover:border-border transition-colors"
          title="Connection Settings & Password"
        >
          <Settings className="w-4 h-4" />
        </button>

        {/* Theme Toggle Button */}
        <button
          onClick={toggleTheme}
          className="p-1.5 text-text-muted hover:text-text hover:bg-surface-raised rounded border border-transparent hover:border-border transition-colors"
          title={`Switch to ${resolvedTheme === 'dark' ? 'Light' : 'Dark'} Mode`}
          aria-label="Theme Toggle"
        >
          {resolvedTheme === 'dark' ? (
            <Sun className="w-4 h-4 text-accent" />
          ) : (
            <Moon className="w-4 h-4 text-primary" />
          )}
        </button>

        {/* User Badge */}
        <div className="border-l border-border pl-2 ml-1 flex items-center gap-1.5">
          <div className="text-right">
            <span className="text-xs font-semibold text-text block leading-tight">
              {user?.full_name || user?.username}
            </span>
            <span className="text-2xs text-primary-light font-medium uppercase tracking-wide">
              [{user?.role === 'admin' ? 'Admin' : 'Customer'}]
            </span>
          </div>

          {/* Sign Out */}
          <button
            onClick={logout}
            className="p-1.5 text-error hover:bg-error/10 rounded transition-colors ml-1"
            title="Sign Out"
            aria-label="Sign Out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </div>
    </header>
  );
};

