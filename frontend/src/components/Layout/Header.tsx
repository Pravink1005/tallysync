import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Building2, LogOut, Power, RefreshCw, Settings, Users, Sparkles } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { PaletteCustomizer } from './PaletteCustomizer';
import api from '../../services/api';
import { HealthStatus } from '../../types';
import { Logo, LogoMark } from '../Brand/Logo';
import { refreshCompanies } from '../Common/useCompanies';
import { useLaunchTally } from '../Tally/useLaunchTally';

interface HeaderProps {
  onOpenSettings: () => void;
  onOpenUserManagement: () => void;
}

export const Header: React.FC<HeaderProps> = ({ onOpenSettings, onOpenUserManagement }) => {
  const { user, selectedCompany, setSelectedCompany, logout, isAdmin } = useAuth();
  const queryClient = useQueryClient();
  const { launch, launching } = useLaunchTally();
  const [refreshing, setRefreshing] = useState(false);

  // Fetch loaded companies
  const { data: companiesData } = useQuery<string[]>({
    queryKey: ['companies'],
    queryFn: async () => {
      const res = await api.get<any>('/companies');
      if (Array.isArray(res.data)) return res.data;
      if (res.data && Array.isArray(res.data.companies)) return res.data.companies;
      return [];
    },
    staleTime: 4000,
    // a company opened, created or closed in Tally shows up in every company list within a few seconds
    refetchInterval: 6000,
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
  const tallyPort = healthData?.tally_port ?? 9000;
  const tallyAddress = `${healthData?.tally_host ?? '127.0.0.1'}:${tallyPort}`;
  const companies: string[] = Array.isArray(companiesData)
    ? companiesData
    : (companiesData && Array.isArray((companiesData as any).companies)
        ? (companiesData as any).companies
        : []);

  return (
    <header className="bg-surface/90 backdrop-blur-md border-b border-border px-4 py-2 flex items-center justify-between shadow-xs sticky top-0 z-30 transition-colors">
      {/* Left: Brand & Tally Status & Company Books */}
      <div className="flex items-center gap-3">
        {/* Brand Lockup (Stripe / Mercury Style) */}
        <div className="flex items-center gap-2">
          {/* A phone shows the mark alone: the full name would be cut off by the buttons on the right */}
          <LogoMark size={32} className="sm:hidden" />
          <Logo size={38} className="hidden sm:flex" />
        </div>

        {/* Tally Connectivity Badge */}
        <div
          className={`hidden md:flex items-center gap-1.5 px-2.5 py-1 rounded-full text-2xs font-semibold border shadow-2xs transition-all ${
            isTallyOnline
              ? 'bg-success/10 border-success/30 text-success'
              : 'bg-error/10 border-error/30 text-error'
          }`}
          title={isTallyOnline ? `Tally Prime active on ${tallyAddress}` : `Tally Prime on ${tallyAddress} is offline or unreachable (change it in Settings)`}
        >
          <span className={`w-1.5 h-1.5 rounded-full ${isTallyOnline ? 'bg-emerald-400 animate-pulse' : 'bg-rose-500'}`} />
          <span className="text-2xs font-bold tracking-wide">{isTallyOnline ? `TALLY PORT ${tallyPort} ONLINE` : `TALLY PORT ${tallyPort} OFFLINE`}</span>
        </div>
        {!isTallyOnline && healthData && (
          <button
            type="button"
            onClick={launch}
            disabled={launching}
            className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-2xs font-bold border border-primary/40 bg-primary text-white hover:bg-primary-hover disabled:opacity-60 cursor-pointer"
            title="Start Tally Prime on this PC"
          >
            <Power className="w-3 h-3" />
            {launching ? 'Starting Tally...' : 'Launch Tally'}
          </button>
        )}
        <button
          type="button"
          onClick={() => { setRefreshing(true); refreshCompanies(queryClient).finally(() => setRefreshing(false)); }}
          className="hidden md:inline-flex p-1.5 rounded-full text-text-muted hover:text-text border border-border bg-surface hover:bg-surface-raised cursor-pointer"
          title="Refresh the list of companies open in Tally"
          aria-label="Refresh companies"
        >
          <RefreshCw className={`w-3 h-3 ${refreshing ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {/* Right: Actions, Palette Customizer, Settings, User Info */}
      <div className="flex items-center gap-2">
        {/* Live Color Customizer */}
        <PaletteCustomizer />

        {/* Admin User Management Button */}
        {isAdmin() && (
          <button
            type="button"
            onClick={onOpenUserManagement}
            className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-semibold text-text-muted hover:text-text bg-surface hover:bg-surface-raised rounded-lg border border-border shadow-2xs transition-colors cursor-pointer"
            title="User Administration & RBAC"
          >
            <Users className="w-3.5 h-3.5 text-primary" />
            <span className="hidden sm:inline">Users</span>
          </button>
        )}

        {/* Settings Button */}
        <button
          type="button"
          onClick={onOpenSettings}
          className="p-1.5 text-text-muted hover:text-text bg-surface hover:bg-surface-raised rounded-lg border border-border shadow-2xs transition-colors cursor-pointer"
          title="Connection Settings & Password"
        >
          <Settings className="w-4 h-4" />
        </button>

        {/* User Profile Badge */}
        <div className="border-l border-border pl-2.5 ml-0.5 flex items-center gap-2">
          <div className="text-right hidden sm:block">
            <span className="text-xs font-bold text-text block leading-tight">
              {user?.full_name || user?.username}
            </span>
            <span className="text-3xs text-primary font-bold uppercase tracking-wider">
              {user?.role === 'admin' ? 'Administrator' : 'Accountant'}
            </span>
          </div>

          {/* User Initials Avatar */}
          <div
            className="w-7 h-7 rounded-full bg-primary/15 border border-primary/30 flex items-center justify-center font-bold text-primary text-xs uppercase"
            title={user?.full_name || user?.username}
          >
            {(user?.full_name || user?.username || 'U').slice(0, 2)}
          </div>

          {/* Logout Button */}
          <button
            type="button"
            onClick={logout}
            className="p-1.5 text-text-muted hover:text-error bg-surface hover:bg-error/10 rounded-lg border border-border hover:border-error/30 transition-colors cursor-pointer shadow-2xs"
            title="Sign out of TallyFlow"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </header>
  );
};
