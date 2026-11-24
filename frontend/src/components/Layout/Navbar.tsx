import React from 'react';
import { NavLink } from 'react-router-dom';
import { FilePlus2, IndianRupee, Clock, BookOpen, ShieldCheck, CloudUpload, BarChart3, LayoutDashboard } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { NAV_SHORTCUTS } from '../../keyboard/keyboard';
import { Kbd } from '../../keyboard/KeyboardShortcuts';
import { useCanUsePending, usePendingSummary } from '../Pending/usePending';

export const Navbar: React.FC = () => {
  const { hasPermission, isAdmin } = useAuth();
  const canUsePending = useCanUsePending();
  const { data: pending } = usePendingSummary();
  const pendingCount = pending?.total_open ?? 0;

  const navItems = [
    {
      to: '/dashboard',
      label: 'Dashboard',
      icon: LayoutDashboard,
      visible: hasPermission('reports'),
      accentColor: 'text-primary',
    },
    {
      to: '/add-bill',
      label: 'Add Bill',
      icon: FilePlus2,
      visible: hasPermission('add_bill'),
      accentColor: 'text-primary',
    },
    {
      to: '/pay-bill',
      label: 'Pay Bill',
      icon: IndianRupee,
      visible: hasPermission('pay_bill'),
      accentColor: 'text-emerald-400',
    },
    {
      to: '/unpaid-bills',
      label: 'Unpaid Bills',
      icon: Clock,
      visible: hasPermission('unpaid_bills'),
      accentColor: 'text-rose-400',
    },
    {
      to: '/suppliers',
      label: 'Supplier Statements',
      icon: BookOpen,
      visible: hasPermission('all_suppliers'),
      accentColor: 'text-blue-400',
    },
    {
      to: '/audit-logs',
      label: 'Audit Log',
      icon: ShieldCheck,
      visible: isAdmin(),
      accentColor: 'text-amber-400',
    },
    {
      to: '/pending',
      label: 'Pending',
      icon: CloudUpload,
      // Always there while something is waiting; otherwise only for users who save entries.
      visible: canUsePending,
      accentColor: 'text-primary',
    },
    {
      to: '/reports',
      label: 'Reports',
      icon: BarChart3,
      visible: hasPermission('reports'),
      accentColor: 'text-violet-400',
    },
  ];

  return (
    <nav className="bg-surface border-b border-border px-4 py-1.5 flex items-center gap-1.5 overflow-x-auto text-xs font-semibold shadow-2xs">
      {navItems
        .filter((item) => item.visible)
        .map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              tabIndex={-1}
              className={({ isActive }) =>
                `flex items-center gap-2 px-3 py-1.5 rounded-lg border transition-all whitespace-nowrap cursor-pointer ${
                  isActive
                    ? 'bg-primary/10 text-primary border-primary/30 font-bold shadow-2xs'
                    : 'border-transparent text-text-muted hover:text-text hover:bg-surface-raised'
                }`
              }
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{item.label}</span>
              {item.to === '/pending' && pendingCount > 0 && (
                <span
                  className={`min-w-[1.25rem] px-1.5 py-0.5 rounded-full text-3xs font-bold text-center ${
                    pending?.failed ? 'bg-rose-500 text-white' : 'bg-amber-400 text-black'
                  }`}
                  title={`${pendingCount} saved while Tally was offline`}
                >
                  {pendingCount}
                </span>
              )}
              <Kbd className="hidden lg:inline-flex">{NAV_SHORTCUTS.find((s) => s.to === item.to)?.hint}</Kbd>
            </NavLink>
          );
        })}
    </nav>
  );
};
