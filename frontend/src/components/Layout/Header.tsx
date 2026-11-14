import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Building2, LogOut, Settings, Users, Sparkles } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { PaletteCustomizer } from './PaletteCustomizer';
import api from '../../services/api';
import { HealthStatus } from '../../types';

interface HeaderProps {
  onOpenSettings: () => void;
  onOpenUserManagement: () => void;
}

export const Header: React.FC<HeaderProps> = ({ onOpenSettings, onOpenUserManagement }) => {
  const { user, selectedCompany, setSelectedCompany, logout, isAdmin } = useAuth();

  // Fetch loaded companies
  const { data: companiesData } = useQuery<string[]>({
    queryKey: ['companies'],
    queryFn: async () => {
      const res = await api.get<any>('/companies');
      if (Array.isArray(res.data)) return res.data;
      if (res.data && Array.isArray(res.data.companies)) return res.data.companies;
      return [selectedCompany || 'Demo_new'];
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
  const companies: string[] = Array.isArray(companiesData)
    ? companiesData
    : (companiesData && Array.isArray((companiesData as any).companies)
        ? (companiesData as any).companies
        : [selectedCompany || 'Demo_new']);

  return (
    <header className="bg-surface/90 backdrop-blur-md border-b border-border px-4 py-2 flex items-center justify-between shadow-xs sticky top-0 z-30 transition-colors">
      {/* Left: Brand & Tally Status & Company Books */}
      <div className="flex items-center gap-3">
        {/* Brand Lockup (Stripe / Mercury Style) */}
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-primary to-primary-hover flex items-center justify-center font-bold text-white text-xs tracking-wider shadow-sm">
            TF
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="font-extrabold text-sm tracking-tight text-text">
                TallyFlow
              </span>
              <span className="hidden sm:inline-block text-3xs font-bold uppercase tracking-widest px-1.5 py-0.5 rounded bg-primary/10 text-primary border border-primary/20">
                Enterprise
              </span>
            </div>
          </div>
        </div>

        {/* Tally Connectivity Badge */}
        <div
          className={`hidden md:flex items-center gap-1.5 px-2.5 py-1 rounded-full text-2xs font-semibold border shadow-2xs transition-all ${
            isTallyOnline
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
              : 'bg-rose-500/10 border-rose-500/30 text-rose-400'
          }`}
          title={isTallyOnline ? 'Tally Prime Gateway active on port 9000' : 'Tally Prime Gateway offline or unreachable'}
        >
          <span className={`w-1.5 h-1.5 rounded-full ${isTallyOnline ? 'bg-emerald-400 animate-pulse' : 'bg-rose-500'}`} />
          <span className="font-mono text-3xs">{isTallyOnline ? 'TALLY PORT 9000 ONLINE' : 'TALLY OFFLINE'}</span>
        </div>

        {/* Active Company Selector */}
        <div className="flex items-center gap-1.5 px-2.5 py-1 bg-surface-raised border border-border rounded-lg text-xs shadow-2xs">
          <Building2 className="w-3.5 h-3.5 text-primary shrink-0" />
          <select
            value={selectedCompany}
            onChange={(e) => setSelectedCompany(e.target.value)}
            className="bg-transparent font-bold text-text text-xs focus:outline-none cursor-pointer"
          >
            {companies.map((c) => (
              <option key={c} value={c} className="bg-surface text-text">
                {c}
              </option>
            ))}
          </select>
        </div>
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
            className="p-1.5 text-text-muted hover:text-rose-400 bg-surface hover:bg-rose-500/10 rounded-lg border border-border hover:border-rose-500/30 transition-colors cursor-pointer shadow-2xs"
            title="Sign out of TallyFlow"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </header>
  );
};
