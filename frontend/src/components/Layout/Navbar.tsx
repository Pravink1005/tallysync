import React from 'react';
import { NavLink } from 'react-router-dom';
import { FilePlus2, IndianRupee, Clock, BookOpen, ShieldCheck } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export const Navbar: React.FC = () => {
  const { hasPermission, isAdmin } = useAuth();

  const navItems = [
    {
      to: '/add-bill',
      label: 'Add Bill',
      icon: FilePlus2,
      visible: hasPermission('add_bill'),
      badge: '📥',
    },
    {
      to: '/pay-bill',
      label: 'Pay Bill',
      icon: IndianRupee,
      visible: hasPermission('pay_bill'),
      badge: '₹',
    },
    {
      to: '/unpaid-bills',
      label: 'Unpaid Bills',
      icon: Clock,
      visible: hasPermission('unpaid_bills'),
      badge: '🔴',
    },
    {
      to: '/suppliers',
      label: 'Supplier Statements',
      icon: BookOpen,
      visible: hasPermission('all_suppliers'),
      badge: '🟢',
    },
    {
      to: '/audit-logs',
      label: 'MCA Audit Trail',
      icon: ShieldCheck,
      visible: isAdmin(),
      badge: '🛡️',
    },
  ];

  return (
    <nav className="bg-surface-raised border-b border-border px-4 flex items-center gap-1 overflow-x-auto text-xs font-medium">
      {navItems
        .filter((item) => item.visible)
        .map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) =>
              `flex items-center gap-1.5 px-3 py-2 border-b-2 transition-colors whitespace-nowrap ${
                isActive
                  ? 'border-primary text-primary font-bold bg-surface'
                  : 'border-transparent text-text-muted hover:text-text hover:bg-surface/50'
              }`
            }
          >
            <span>{item.badge}</span>
            <span>{item.label}</span>
          </NavLink>
        ))}
    </nav>
  );
};
