import React, { useEffect, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { FilePlus2, IndianRupee, Clock, BookOpen, ShieldCheck, CloudUpload, BarChart3, HandCoins, Hourglass, Users, FileText, BadgeCheck, BadgePercent } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { NAV_SHORTCUTS } from '../../keyboard/keyboard';
import { Kbd } from '../../keyboard/KeyboardShortcuts';
import { useCanUsePending, usePendingSummary } from '../Pending/usePending';
import { useTdsSettings } from '../Tds/useTds';

type Side = 'suppliers' | 'customers';
const CUSTOMER_ROUTES = ['/add-invoice', '/receive-payment', '/unpaid-invoices', '/customers'];
const SUPPLIER_ROUTES = ['/add-bill', '/pay-bill', '/unpaid-bills', '/suppliers', '/supplier-tax', '/tds'];
const SIDE_KEY = 'tallyflow_side';

interface Item { to: string; label: string; icon: React.ComponentType<{ className?: string }>; visible: boolean }

/** Suppliers | Customers switch, that side's tabs, then the shared tabs. */
export const Navbar: React.FC = () => {
  const { hasPermission, isAdmin, selectedCompany } = useAuth();
  const tds = useTdsSettings(selectedCompany);
  const canUsePending = useCanUsePending();
  const { data: pending } = usePendingSummary();
  const pendingCount = pending?.total_open ?? 0;
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const supplierItems: Item[] = [
    { to: '/add-bill', label: 'Add Bill', icon: FilePlus2, visible: hasPermission('add_bill') },
    { to: '/pay-bill', label: 'Pay Bill', icon: IndianRupee, visible: hasPermission('pay_bill') },
    { to: '/unpaid-bills', label: 'Unpaid Bills', icon: Clock, visible: hasPermission('unpaid_bills') },
    { to: '/suppliers', label: 'Supplier Statements', icon: BookOpen, visible: hasPermission('all_suppliers') },
    // TDS is off until an administrator switches it on for the company; only administrators see this tab before that
    { to: '/tds', label: 'TDS', icon: BadgePercent, visible: hasPermission('reports') && (!!tds.data?.enabled || isAdmin()) },
    { to: '/supplier-tax', label: 'Supplier PAN', icon: BadgeCheck, visible: hasPermission('all_suppliers') && (!!tds.data?.enabled || isAdmin()) },
  ];
  const customerItems: Item[] = [
    { to: '/add-invoice', label: 'Add Invoice', icon: FileText, visible: hasPermission('add_invoice') },
    { to: '/receive-payment', label: 'Receive Payment', icon: HandCoins, visible: hasPermission('receive_payment') },
    { to: '/unpaid-invoices', label: 'Unpaid Invoices', icon: Hourglass, visible: hasPermission('customers') },
    { to: '/customers', label: 'Customer Statements', icon: Users, visible: hasPermission('customers') },
  ];
  const sharedItems: Item[] = [
    { to: '/reports', label: 'Reports', icon: BarChart3, visible: hasPermission('reports') },
    { to: '/audit-logs', label: 'Audit Log', icon: ShieldCheck, visible: isAdmin() },
    { to: '/pending', label: 'Pending', icon: CloudUpload, visible: canUsePending },
  ];
  const hasSuppliers = supplierItems.some((i) => i.visible);
  const hasCustomers = customerItems.some((i) => i.visible);

  const [side, setSide] = useState<Side>(() => {
    if (CUSTOMER_ROUTES.some((r) => pathname.startsWith(r))) return 'customers';
    if (SUPPLIER_ROUTES.some((r) => pathname.startsWith(r))) return 'suppliers';
    try {
      return localStorage.getItem(SIDE_KEY) === 'customers' ? 'customers' : 'suppliers';
    } catch {
      return 'suppliers';
    }
  });
  // The page decides the side (also when opened with a keyboard shortcut)
  useEffect(() => {
    const s: Side | null = CUSTOMER_ROUTES.some((r) => pathname.startsWith(r)) ? 'customers'
      : SUPPLIER_ROUTES.some((r) => pathname.startsWith(r)) ? 'suppliers' : null;
    if (s && s !== side) setSide(s);
  }, [pathname, side]);
  useEffect(() => {
    try {
      localStorage.setItem(SIDE_KEY, side);
    } catch {
      // not important
    }
  }, [side]);
  const effective: Side = side === 'customers' && !hasCustomers ? 'suppliers' : side === 'suppliers' && !hasSuppliers && hasCustomers ? 'customers' : side;

  const switchTo = (s: Side) => {
    setSide(s);
    const first = (s === 'customers' ? customerItems : supplierItems).find((i) => i.visible);
    if (first) navigate(first.to);
  };

  const link = (item: Item) => {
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
        <Kbd className="hidden xl:inline-flex">{NAV_SHORTCUTS.find((s) => s.to === item.to)?.hint}</Kbd>
      </NavLink>
    );
  };

  return (
    <nav className="bg-surface border-b border-border px-4 py-1.5 flex items-center gap-1.5 overflow-x-auto text-xs font-semibold shadow-2xs">
      {hasSuppliers && hasCustomers && (
        <div className="flex shrink-0 rounded-lg border border-border overflow-hidden mr-1.5" role="tablist" aria-label="Suppliers or customers">
          {(['suppliers', 'customers'] as Side[]).map((s) => (
            <button
              key={s}
              type="button"
              role="tab"
              tabIndex={-1}
              aria-selected={effective === s}
              onClick={() => switchTo(s)}
              className={`px-3 py-1.5 font-bold transition-colors ${
                effective === s ? 'bg-primary text-white' : 'text-text-muted hover:text-text hover:bg-surface-raised'
              }`}
            >
              {s === 'suppliers' ? 'Suppliers' : 'Customers'}
            </button>
          ))}
        </div>
      )}
      {(effective === 'customers' ? customerItems : supplierItems).filter((i) => i.visible).map(link)}
      {sharedItems.some((i) => i.visible) && <span className="w-px h-5 bg-border mx-1.5 shrink-0" aria-hidden="true" />}
      {sharedItems.filter((i) => i.visible).map(link)}
    </nav>
  );
};
