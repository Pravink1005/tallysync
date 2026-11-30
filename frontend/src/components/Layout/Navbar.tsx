import React, { useEffect, useRef, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { FilePlus2, IndianRupee, Clock, BookOpen, ShieldCheck, CloudUpload, BarChart3, HandCoins, Hourglass, Users, FileText, ChevronDown, List, MoreHorizontal, BadgeCheck, BadgePercent, Landmark } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { NAV_SHORTCUTS } from '../../keyboard/keyboard';
import { Kbd } from '../../keyboard/KeyboardShortcuts';
import { useCanUsePending, usePendingSummary } from '../Pending/usePending';
import { useTdsSettings } from '../Tds/useTds';

type Side = 'suppliers' | 'customers';
const CUSTOMER_ROUTES = ['/add-invoice', '/receive-payment', '/unpaid-invoices', '/customers'];
const SUPPLIER_ROUTES = ['/add-bill', '/pay-bill', '/unpaid-bills', '/suppliers', '/supplier-tax', '/tds', '/to-pay'];
const SIDE_KEY = 'tallyflow_side';

interface Item { to: string; label: string; icon: React.ComponentType<{ className?: string }>; visible: boolean }
const hintFor = (to: string) => NAV_SHORTCUTS.find((s) => s.to === to)?.hint;

/** A tab that opens a short list of pages. Shows the current page's name when one of them is open. */
const NavMenu: React.FC<{ label: string; icon: React.ComponentType<{ className?: string }>; items: Item[] }> = ({ label, icon: MenuIcon, items }) => {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  const active = items.find((i) => pathname.startsWith(i.to));
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);
  if (!items.length) return null;
  const Icon = active?.icon || MenuIcon;
  return (
    <div className="relative shrink-0" ref={ref}>
      <button type="button" tabIndex={-1} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}
        className={`flex items-center gap-2 px-3 py-1.5 rounded-lg border transition-all whitespace-nowrap ${
          active ? 'bg-primary/10 text-primary border-primary/30 font-bold shadow-2xs' : 'border-transparent text-text-muted hover:text-text hover:bg-surface-raised'}`}>
        <Icon className="w-3.5 h-3.5" />
        <span>{active ? active.label : label}</span>
        <ChevronDown className={`w-3.5 h-3.5 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div role="menu" className="absolute left-0 top-full mt-1 z-50 min-w-[230px] rounded-lg border border-border bg-surface shadow-xl py-1">
          {items.map((item) => {
            const ItemIcon = item.icon;
            return (
              <NavLink key={item.to} to={item.to} role="menuitem"
                className={({ isActive }) => `flex items-center gap-2.5 px-3 py-2 text-xs ${isActive ? 'text-primary font-bold bg-primary/5' : 'text-text hover:bg-surface-raised'}`}>
                <ItemIcon className="w-3.5 h-3.5" />
                <span className="flex-1 whitespace-nowrap">{item.label}</span>
                {hintFor(item.to) && <Kbd>{hintFor(item.to)}</Kbd>}
              </NavLink>
            );
          })}
        </div>
      )}
    </div>
  );
};

/** Suppliers | Customers switch, that side's two actions, Lists and More menus, and the Pending badge. */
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
    { to: '/to-pay', label: 'What to Pay', icon: Landmark, visible: hasPermission('reports') },
    { to: '/suppliers', label: 'Supplier Statements', icon: BookOpen, visible: hasPermission('all_suppliers') },
    // TDS is off until an administrator switches it on for the company; only administrators see these before that
    { to: '/tds', label: 'TDS', icon: BadgePercent, visible: hasPermission('reports') && (!!tds.data?.enabled || isAdmin()) },
    { to: '/supplier-tax', label: 'Supplier PAN', icon: BadgeCheck, visible: hasPermission('all_suppliers') && (!!tds.data?.enabled || isAdmin()) },
  ];
  const customerItems: Item[] = [
    { to: '/add-invoice', label: 'Add Invoice', icon: FileText, visible: hasPermission('add_invoice') },
    { to: '/receive-payment', label: 'Receive Payment', icon: HandCoins, visible: hasPermission('receive_payment') },
    { to: '/unpaid-invoices', label: 'Unpaid Invoices', icon: Hourglass, visible: hasPermission('customers') },
    { to: '/customers', label: 'Customer Statements', icon: Users, visible: hasPermission('customers') },
  ];
  const moreItems: Item[] = [
    { to: '/reports', label: 'Reports', icon: BarChart3, visible: hasPermission('reports') },
    { to: '/audit-logs', label: 'Audit Log', icon: ShieldCheck, visible: isAdmin() },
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
          `flex shrink-0 items-center gap-2 px-3 py-1.5 rounded-lg border transition-all whitespace-nowrap cursor-pointer ${
            isActive
              ? 'bg-primary/10 text-primary border-primary/30 font-bold shadow-2xs'
              : 'border-transparent text-text-muted hover:text-text hover:bg-surface-raised'
          }`
        }
      >
        <Icon className="w-3.5 h-3.5" />
        <span>{item.label}</span>
        <Kbd className="hidden xl:inline-flex">{hintFor(item.to)}</Kbd>
      </NavLink>
    );
  };

  const sideItems = (effective === 'customers' ? customerItems : supplierItems).filter((i) => i.visible);
  const ACTIONS = ['/add-bill', '/pay-bill', '/add-invoice', '/receive-payment'];
  const actions = sideItems.filter((i) => ACTIONS.includes(i.to));  // the daily work stays as tabs
  const lists = sideItems.filter((i) => !ACTIONS.includes(i.to));   // Unpaid ... and Statements
  const onPending = pathname.startsWith('/pending');

  return (
    <nav className="bg-surface border-b border-border px-4 py-1.5 flex flex-wrap items-center gap-1.5 text-xs font-semibold shadow-2xs">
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
      {actions.map(link)}
      <NavMenu label="Lists" icon={List} items={lists} />
      <NavMenu label="More" icon={MoreHorizontal} items={moreItems.filter((i) => i.visible)} />
      {canUsePending && (
        <NavLink
          to="/pending"
          tabIndex={-1}
          title={pendingCount ? `${pendingCount} saved while Tally was offline (Alt+6)` : 'Pending: nothing waiting (Alt+6)'}
          className={`ml-auto flex shrink-0 items-center gap-1.5 px-2.5 py-1.5 rounded-lg border transition-all whitespace-nowrap ${
            onPending ? 'bg-primary/10 text-primary border-primary/30 font-bold'
              : pendingCount ? (pending?.failed ? 'border-rose-500/40 bg-rose-500/10 text-rose-300' : 'border-amber-400/40 bg-amber-400/10 text-amber-300')
              : 'border-transparent text-text-muted hover:text-text hover:bg-surface-raised'}`}
        >
          <CloudUpload className="w-3.5 h-3.5" />
          <span>Pending</span>
          {pendingCount > 0 && (
            <span className={`min-w-[1.25rem] px-1.5 py-0.5 rounded-full text-3xs font-bold text-center ${pending?.failed ? 'bg-rose-500 text-white' : 'bg-amber-400 text-black'}`}>
              {pendingCount}
            </span>
          )}
        </NavLink>
      )}
    </nav>
  );
};
