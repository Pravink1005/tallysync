import React, { useState, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { BillAttachments } from '../components/Attachments/BillAttachments';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  FileText,
  Building2,
  CreditCard,
  Hash,
  RefreshCw,
  IndianRupee,
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  BookOpen,
  Layers,
  Scale,
  ArrowRight,
  CheckCircle2,
  Clock,
  ShieldCheck,
  Search,
  Check,
  FilePlus2,
  ExternalLink,
  Download,
  Edit2,
  Trash2,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { api } from '../services/api';
import type { MastersData, VendorStatementResponse, BillJourneyItem, PaymentDisbursementDetail } from '../types';
import { formatTallyDate, formatINR } from '../utils/formatters';
import { downloadError, downloadFile } from '../utils/download';
import { CompanyOptions } from '../components/Common/CompanyOptions';
import { PageHeader } from '../components/Common/PageHeader';
import { ConfirmDeleteModal } from '../components/Customers/ConfirmDeleteModal';
import { ReceiptEditModal, type ReceiptValues } from '../components/Customers/ReceiptEditModal';
import { apiError, deletePayment, editPayment } from '../utils/customerChanges';

/** Tally's YYYYMMDD (or YYYY-MM-DD) as YYYY-MM-DD for a date input. */
const isoDate = (d: string) => (/^\d{8}$/.test(d) ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}` : d.slice(0, 10));

const getOrdinalPaymentLabel = (index: number, total: number): string => {
  if (total === 1) return 'Payment Disbursed';
  const names = [
    'First Payment',
    'Second Payment',
    'Third Payment',
    'Fourth Payment',
    'Fifth Payment',
    'Sixth Payment',
    'Seventh Payment',
    'Eighth Payment',
    'Ninth Payment',
    'Tenth Payment',
  ];
  return names[index] || `${index + 1}th Payment`;
};

/** Page buttons: all of them when there are few, otherwise 1 2 3 ... last, around the current page. */
function pageNumbers(total: number, current: number): (number | '…')[] {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const keep = new Set([1, 2, 3, total - 1, total, current - 1, current, current + 1].filter((n) => n >= 1 && n <= total));
  const sorted = [...keep].sort((a, b) => a - b);
  const out: (number | '…')[] = [];
  sorted.forEach((n, k) => { if (k > 0 && n - sorted[k - 1] > 1) out.push('…'); out.push(n); });
  return out;
}

export const SupplierStatementsPage: React.FC = () => {
  const navigate = useNavigate();
  const { selectedCompany, setSelectedCompany, hasPermission } = useAuth();
  const { addToast } = useToast();

  const [filterCompany, setFilterCompany] = useState<string>(selectedCompany || '');
  const [selectedVendor, setSelectedVendor] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'SETTLED' | 'UNPAID'>('ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [page, setPage] = useState<number>(1);
  const [pageSize, setPageSize] = useState<number>(5);   // bills per page: 5, 10 or 25
  const [exporting, setExporting] = useState<'one' | 'all' | ''>('');
  const qc = useQueryClient();
  const [delPay, setDelPay] = useState<PaymentDisbursementDetail | null>(null);
  const [editPay, setEditPay] = useState<PaymentDisbursementDetail | null>(null);
  const [busyChange, setBusyChange] = useState(false);
  const [changeError, setChangeError] = useState('');
  const closeChange = () => { setDelPay(null); setEditPay(null); setChangeError(''); };
  const runChange = async (fn: () => Promise<{ message?: string }>, title: string) => {
    setBusyChange(true); setChangeError('');
    try {
      const res = await fn();
      addToast({ title, message: res.message || 'Done.', type: 'success' });
      closeChange();
      qc.invalidateQueries({ queryKey: ['vendor-statement'] });
      qc.invalidateQueries({ queryKey: ['unpaid_bills'] });
    } catch (e) { setChangeError(apiError(e, 'Tally did not accept the change.')); }
    finally { setBusyChange(false); }
  };
  const PaymentActions: React.FC<{ p: PaymentDisbursementDetail }> = ({ p }) => (!hasPermission('pay_bill') || p.is_note) ? null : (
    <span className="inline-flex items-center gap-0.5">
      {p.can_edit && (
        <button type="button" onClick={() => { setChangeError(''); setEditPay(p); }} aria-label={`Edit payment ${p.voucher_no}`} title="Change date, amount, mode, bank or UTR"
          className="p-1 rounded text-text-muted hover:text-primary hover:bg-surface"><Edit2 className="w-3 h-3" /></button>)}
      {p.can_delete && (
        <button type="button" onClick={() => { setChangeError(''); setDelPay(p); }} aria-label={`Delete payment ${p.voucher_no}`} title="Delete this payment in Tally"
          className="p-1 rounded text-text-muted hover:text-error hover:bg-surface"><Trash2 className="w-3 h-3" /></button>)}
    </span>
  );

  const canViewSuppliers = hasPermission('all_suppliers');

  // Fetch available companies safely
  const { data: companiesList = [] } = useQuery<string[]>({
    queryKey: ['companies'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/companies');
        if (Array.isArray(res.data)) return res.data;
        if (res.data && Array.isArray(res.data.companies)) return res.data.companies;
        return [];
      } catch {
        return [];
      }
    },
    staleTime: 60000,
  });
  const fallbackCompanies: string[] = [];
  const companies = Array.isArray(companiesList) && companiesList.length > 0 ? companiesList : fallbackCompanies;

  // Ensure filterCompany is always valid and in sync
  useEffect(() => {
    if (companies.length > 0) {
      if (!filterCompany || !companies.includes(filterCompany)) {
        const nextComp = selectedCompany && companies.includes(selectedCompany) ? selectedCompany : companies[0];
        setFilterCompany(nextComp);
      }
    }
  }, [companies, selectedCompany, filterCompany]);

  // Fetch masters to get vendor list for the chosen company
  const { data: masters, isLoading: mastersLoading } = useQuery<MastersData>({
    queryKey: ['masters', filterCompany],
    queryFn: async () => {
      if (!filterCompany) return { company: '', vendors: [], items: [], banks: [], cash_ledgers: [] };
      const res = await api.get<MastersData>('/masters', { params: { company: filterCompany } });
      return res.data;
    },
    enabled: !!filterCompany && canViewSuppliers,
  });

  // Auto-select first vendor when vendor list loads or company changes
  useEffect(() => {
    if (masters?.vendors && masters.vendors.length > 0) {
      if (!selectedVendor || !masters.vendors.includes(selectedVendor)) {
        setSelectedVendor(masters.vendors[0]);
        setPage(1);
      }
    } else {
      setSelectedVendor('');
      setPage(1);
    }
  }, [masters?.vendors, filterCompany]);

  const effectiveVendor = selectedVendor || (masters?.vendors && masters.vendors.length > 0 ? masters.vendors[0] : '');

  // Fetch Statement with Invoice Journey for selected vendor in the chosen company
  const {
    data: statement,
    isLoading: statementLoading,
    isFetching: statementFetching,
    refetch,
    error: statementError,
  } = useQuery<VendorStatementResponse>({
    queryKey: ['vendor-statement', filterCompany, effectiveVendor],
    queryFn: async () => {
      if (!filterCompany || !effectiveVendor) {
        return {
          company: filterCompany,
          vendor: effectiveVendor,
          total_paid: 0,
          total_bills: 0,
          closing_balance: 0,
          invoices: [],
          unlinked_payments: [],
          vouchers: [],
        };
      }
      const res = await api.get<VendorStatementResponse>(
        `/vendors/${encodeURIComponent(effectiveVendor)}/statement`,
        { params: { company: filterCompany } }
      );
      return res.data;
    },
    enabled: !!filterCompany && !!effectiveVendor && canViewSuppliers,
  });

  useEffect(() => {
    if (statementError) {
      addToast({
        title: 'Statement Error',
        message: 'Failed to load supplier statement from Tally gateway.',
        type: 'error',
      });
    }
  }, [statementError, addToast]);

  const invoices = statement?.invoices || [];

  // Filter invoices by status and search query
  const filteredInvoices = useMemo(() => {
    return invoices.filter((inv) => {
      // Status filter
      if (statusFilter === 'SETTLED' && inv.status !== 'SETTLED') return false;
      if (statusFilter === 'UNPAID' && inv.status === 'SETTLED') return false;

      // Search query
      if (searchQuery.trim()) {
        const q = searchQuery.trim().toLowerCase();
        const vchMatch = inv.voucher_no.toLowerCase().includes(q);
        const refMatch = (inv.bill_ref || '').toLowerCase().includes(q);
        const descMatch = (inv.item_description || '').toLowerCase().includes(q);
        return vchMatch || refMatch || descMatch;
      }

      return true;
    });
  }, [invoices, statusFilter, searchQuery]);

  if (!canViewSuppliers) {
    return (
      <div className="p-8 text-center bg-surface border border-border rounded-xl shadow-xs">
        <AlertCircle className="w-10 h-10 text-error mx-auto mb-3" />
        <h2 className="text-base font-semibold text-text">Access Restricted</h2>
        <p className="text-text-muted mt-1 text-sm">
          Your account does not possess the <code className="font-mono text-primary font-medium">all_suppliers</code> permission required to view supplier ledgers.
        </p>
      </div>
    );
  }


  const unlinkedPayments = statement?.unlinked_payments || [];
  const totalPaid = statement?.total_paid || 0;
  const totalBills = statement?.total_bills || 0;
  const unpaidAmount = statement?.closing_balance !== undefined ? statement.closing_balance : Math.max(0, totalBills - totalPaid);

  const settledCount = invoices.filter((i) => i.status === 'SETTLED').length;
  const unsettledCount = invoices.filter((i) => i.status !== 'SETTLED').length;

  const totalPages = Math.ceil(filteredInvoices.length / pageSize) || 1;
  const paginatedInvoices = filteredInvoices.slice((page - 1) * pageSize, page * pageSize);
  const showBar = !statementLoading && filteredInvoices.length > 5;
  const pagerBar = (
    <div className="p-2.5 bg-surface-raised flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-text-muted" role="navigation" aria-label="Timeline pages">
      <div>
        Showing <strong className="text-text">{(page - 1) * pageSize + 1}</strong> - <strong className="text-text">{Math.min(page * pageSize, filteredInvoices.length)}</strong> of{' '}
        <strong className="text-text">{filteredInvoices.length}</strong> bills
        <label className="ml-3 inline-flex items-center gap-1.5">Per page
          <select value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }} aria-label="Bills per page"
            className="bg-background border border-border rounded px-1.5 py-0.5 text-text">
            {[5, 10, 25].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
      </div>
      <div className="flex items-center gap-1">
        <button type="button" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} aria-label="Previous page"
          className="p-1.5 rounded-md border border-border bg-surface hover:bg-surface-raised text-text disabled:opacity-40 cursor-pointer"><ChevronLeft className="w-4 h-4" /></button>
        {pageNumbers(totalPages, page).map((n, i) => n === '…'
          ? <span key={`gap${i}`} className="px-1">…</span>
          : <button key={n} type="button" onClick={() => setPage(n)} aria-label={`Page ${n}`} aria-current={n === page ? 'page' : undefined}
              className={`min-w-7 h-7 px-2 rounded-md text-xs font-bold cursor-pointer ${n === page ? 'bg-primary text-white' : 'border border-border bg-surface hover:bg-surface-raised text-text'}`}>{n}</button>)}
        <button type="button" disabled={page >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))} aria-label="Next page"
          className="p-1.5 rounded-md border border-border bg-surface hover:bg-surface-raised text-text disabled:opacity-40 cursor-pointer"><ChevronRight className="w-4 h-4" /></button>
      </div>
    </div>
  );

  // Excel with all the information: every bill (status, due date, GST, TDS), every payment, the ledger. One supplier or all.
  const exportExcel = async (all: boolean) => {
    setExporting(all ? 'all' : 'one');
    try {
      await downloadFile('/vendors/statement-export', { company: filterCompany, vendor: all ? undefined : effectiveVendor },
        all ? 'Supplier_statement_All.xlsx' : `Supplier_statement_${effectiveVendor}.xlsx`);
    } catch (e) {
      addToast({ title: 'Download failed', message: await downloadError(e, 'Could not make the Excel file.'), type: 'error' });
    } finally {
      setExporting('');
    }
  };

  const handleSettleNow = (inv: BillJourneyItem) => {
    const billRef = inv.bill_ref || inv.voucher_no;
    navigate(`/pay-bill?ref=${encodeURIComponent(billRef)}&vendor=${encodeURIComponent(effectiveVendor)}&amount=${inv.balance_amount}&company=${encodeURIComponent(filterCompany)}`);
  };

  return (
    <div className="space-y-5">
      {delPay && (
        <ConfirmDeleteModal title={`Delete payment ${delPay.voucher_no}?`} confirmLabel="Delete payment" busy={busyChange} error={changeError} onClose={closeChange}
          onConfirm={(reason) => runChange(() => deletePayment(filterCompany, effectiveVendor, delPay.master_id || '', reason), 'Payment deleted')}>
          The payment of {formatINR(delPay.amount)} ({formatTallyDate(delPay.date)}) to {effectiveVendor} is removed from Tally{delPay.edit?.against ? `, and bill ${delPay.edit.against} is unpaid again` : ', and the bill it paid is unpaid again'}. The money itself is not returned: only the entry is deleted.
        </ConfirmDeleteModal>
      )}
      {editPay && editPay.edit && (
        <ReceiptEditModal side="supplier" title={`Edit payment ${editPay.voucher_no}`} company={filterCompany} customer={effectiveVendor} against={editPay.edit.against}
          busy={busyChange} error={changeError} onClose={closeChange}
          initial={{ amount: String(editPay.amount), receipt_date: isoDate(editPay.date), receipt_mode: editPay.edit.mode, bank_account: editPay.edit.account, instrument_ref: editPay.edit.instrument_ref }}
          onSubmit={(v: ReceiptValues) => runChange(() => editPayment(filterCompany, effectiveVendor, editPay.master_id || '', v, editPay.edit?.instrument_date || ''), 'Payment changed')} />
      )}
      {/* Page Header */}
      <PageHeader icon={FileText} title="Supplier Statements" subtitle="Every bill and payment for a supplier, read from Tally Prime." />

      {/* Top Controls Bar with Company & Supplier Filters */}
      <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 flex-1">
          {/* Company Filter Selector */}
          <div className="flex items-center gap-2 min-w-[200px]">
            <Building2 className="w-4 h-4 text-primary shrink-0" />
            <span className="text-xs font-bold text-text-muted whitespace-nowrap">Company:</span>
            <select
              value={filterCompany || companies[0] || ''}
              onChange={(e) => {
                const newComp = e.target.value;
                setFilterCompany(newComp);
                if (newComp) setSelectedCompany(newComp); // same company on every tab
                setSelectedVendor('');
                setPage(1);
              }}
              className="w-full bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-bold text-xs focus:outline-none focus:border-primary cursor-pointer"
            >
              {companies.length === 0 && <option value="">No company open in Tally Prime</option>}
              <CompanyOptions companies={companies} />
            </select>
          </div>

          {/* Supplier Dropdown */}
          <div className="flex items-center gap-2 flex-1">
            <span className="text-xs font-bold text-text-muted whitespace-nowrap">Supplier / Ledger:</span>
            <select
              value={effectiveVendor}
              onChange={(e) => {
                setSelectedVendor(e.target.value);
                setPage(1);
              }}
              className="w-full bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-text font-semibold text-xs focus:outline-none focus:border-primary cursor-pointer"
              disabled={mastersLoading}
            >
              {mastersLoading ? (
                <option value="">Loading suppliers...</option>
              ) : masters?.vendors && masters.vendors.length > 0 ? (
                masters.vendors.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))
              ) : (
                <option value="">No suppliers found in {filterCompany}</option>
              )}
            </select>
          </div>
        </div>

        {/* Refresh Button */}
        <div className="flex items-center gap-2 self-end md:self-auto shrink-0">
          <button
            onClick={() => refetch()}
            disabled={statementFetching || !effectiveVendor}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-surface-raised hover:bg-border/30 text-text border border-border rounded-lg text-xs font-bold transition-all disabled:opacity-50 cursor-pointer shadow-2xs"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${statementFetching ? 'animate-spin text-primary' : ''}`} />
            <span>Refresh Statement</span>
          </button>
          <button
            type="button"
            onClick={() => exportExcel(false)}
            disabled={!!exporting || !effectiveVendor}
            title="Excel with every bill, payment, GST, TDS and the ledger of this supplier"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white rounded-lg text-xs font-bold transition-all disabled:opacity-50 cursor-pointer shadow-2xs"
          >
            <Download className="w-3.5 h-3.5" />
            <span>{exporting === 'one' ? 'Preparing...' : 'Excel'}</span>
          </button>
          <button
            type="button"
            onClick={() => exportExcel(true)}
            disabled={!!exporting || !filterCompany}
            title="Excel with a summary and every bill and payment of all suppliers"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-surface-raised hover:bg-border/30 text-text border border-border rounded-lg text-xs font-bold transition-all disabled:opacity-50 cursor-pointer shadow-2xs"
          >
            <Download className="w-3.5 h-3.5" />
            <span>{exporting === 'all' ? 'Preparing...' : 'All suppliers'}</span>
          </button>
        </div>
      </div>

      {/* Summary Cards with Outstanding / Unpaid Amount */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {/* Active Supplier Card */}
        <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs text-text-muted font-bold uppercase tracking-wider">Active Supplier</span>
            <Building2 className="w-4 h-4 text-primary" />
          </div>
          <div className="text-sm font-bold text-text mt-1.5 truncate" title={effectiveVendor || 'None'}>
            {effectiveVendor || 'None selected'}
          </div>
          <div className="text-2xs text-text-muted mt-0.5">
            Company: <strong className="text-text">{filterCompany}</strong> • {invoices.length} Invoices Tracked
          </div>
        </div>

        {/* Total Invoiced / Bills Card */}
        <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs text-text-muted font-bold uppercase tracking-wider">Total Invoiced / Bills</span>
            <Layers className="w-4 h-4 text-primary" />
          </div>
          <div className="text-lg sm:text-xl font-extrabold text-primary mt-1.5 font-mono">
            {formatINR(totalBills)}
          </div>
          <div className="text-2xs text-text-muted mt-0.5">Gross purchase liability recorded</div>
        </div>

        {/* Total paid Card */}
        <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs text-text-muted font-bold uppercase tracking-wider">Total paid</span>
            <IndianRupee className="w-4 h-4 text-success" />
          </div>
          <div className="text-lg sm:text-xl font-extrabold text-success mt-1.5 font-mono">
            {formatINR(totalPaid)}
          </div>
          <div className="text-2xs text-text-muted mt-0.5">
            {statement?.total_notes ? `Money paid. Debit notes (returns): ${formatINR(statement.total_notes)}` : 'All payment vouchers in Tally'}
          </div>
        </div>

        {/* Outstanding / Unpaid Amount Card */}
        <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs text-text-muted font-bold uppercase tracking-wider">Unpaid Amount (Balance)</span>
            <Scale className={`w-4 h-4 ${unpaidAmount > 0.01 ? 'text-error' : 'text-success'}`} />
          </div>
          <div
            className={`text-lg sm:text-xl font-extrabold mt-1.5 font-mono ${
              unpaidAmount > 0.01 ? 'text-error' : 'text-success'
            }`}
          >
            {formatINR(unpaidAmount)}
          </div>
          <div className="text-2xs text-text-muted mt-0.5">
            {unpaidAmount > 0.01 ? 'Pending payable liability in Tally' : 'Account fully settled'}
          </div>
        </div>
      </div>

      {/* Main Container: Connected Invoice Journey & Settlement Timeline */}
      <div className="bg-surface border border-border rounded-xl shadow-xs overflow-hidden">
        {/* Timeline Header & Filter Controls Bar */}
        <div className="p-4 border-b border-border bg-surface-raised flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-primary" />
              <h3 className="font-bold text-text text-sm">Bills &amp; payments timeline</h3>
            </div>
            <p className="text-2xs text-text-muted mt-0.5">
              Each bill with the payments made against it.
            </p>
          </div>

          {/* Status Tabs and Search Input */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
            {/* Status Filter Buttons */}
            <div className="flex items-center bg-surface border border-border rounded-lg p-0.5 text-xs font-semibold">
              <button
                type="button"
                onClick={() => {
                  setStatusFilter('ALL');
                  setPage(1);
                }}
                className={`px-2.5 py-1 rounded-md transition-all cursor-pointer ${
                  statusFilter === 'ALL'
                    ? 'bg-primary text-white shadow-2xs'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                All ({invoices.length})
              </button>
              <button
                type="button"
                onClick={() => {
                  setStatusFilter('SETTLED');
                  setPage(1);
                }}
                className={`px-2.5 py-1 rounded-md transition-all cursor-pointer ${
                  statusFilter === 'SETTLED'
                    ? 'bg-emerald-500 text-white shadow-2xs'
                    : 'text-text-muted hover:text-success'
                }`}
              >
                Settled ({settledCount})
              </button>
              <button
                type="button"
                onClick={() => {
                  setStatusFilter('UNPAID');
                  setPage(1);
                }}
                className={`px-2.5 py-1 rounded-md transition-all cursor-pointer ${
                  statusFilter === 'UNPAID'
                    ? 'bg-rose-500 text-white shadow-2xs'
                    : 'text-text-muted hover:text-error'
                }`}
              >
                Pending ({unsettledCount})
              </button>
            </div>

            {/* Quick Search Box */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-text-muted absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search invoice or item..."
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setPage(1);
                }}
                className="pl-8 pr-3 py-1 bg-surface border border-border rounded-lg text-xs text-text focus:outline-none focus:border-primary w-full sm:w-48"
              />
            </div>
          </div>
        </div>

        {statement?.billwise_off && (
          <div className="mx-4 mt-3 p-3 rounded-lg border border-warn/40 bg-warn/10 text-xs text-warn" role="alert">
            <b>Bill-wise is off for this supplier in Tally.</b> Tally keeps no bill-by-bill details for this ledger, so the bill-wise
            amounts below are TallyFlow's best guess (oldest bill first). The total due is correct. To fix: in Tally, alter the ledger and set
            <i> Maintain balances bill-by-bill</i> to Yes.
          </div>
        )}

        {/* Timeline Body */}
        {statementLoading ? (
          <div className="p-12 text-center text-text-muted text-xs space-y-2">
            <div className="w-6 h-6 border-2 border-primary border-t-transparent rounded-full animate-spin mx-auto" />
            <div>Fetching invoice lifecycle and settlement audit from Tally Prime...</div>
          </div>
        ) : filteredInvoices.length === 0 ? (
          <div className="p-12 text-center text-text-muted text-sm space-y-1">
            <AlertCircle className="w-8 h-8 text-text-muted mx-auto mb-2 opacity-60" />
            <p className="font-bold text-text">No invoices found matching criteria.</p>
            <p className="text-xs text-text-muted">
              {searchQuery
                ? `No invoices match search term "${searchQuery}".`
                : `Invoices entered in ${filterCompany} for ${effectiveVendor} will appear here.`}
            </p>
          </div>
        ) : (
          <div className="p-4 space-y-4">
            {showBar && <div className="rounded-lg border border-border overflow-hidden -mt-1">{pagerBar}</div>}
            {paginatedInvoices.map((inv) => {
              const isSettled = inv.status === 'SETTLED';
              const isPartial = inv.status === 'PARTIALLY_PAID';
              const isUnpaid = inv.status === 'UNPAID';

              return (
                <div
                  key={inv.bill_id}
                  className="bg-surface-raised border border-border rounded-xl p-4 transition-all hover:border-primary/40 shadow-xs space-y-3.5"
                >
                  {/* Top Bar of Invoice Card */}
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-border/70 gap-2">
                    <div className="flex items-center gap-2 flex-wrap">
                      <div className="w-8 h-8 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center text-primary shrink-0">
                        <FilePlus2 className="w-4 h-4" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-mono font-bold text-sm text-text">
                            Bill #{inv.bill_ref || inv.voucher_no}
                          </span>
                          {inv.is_opening ? (
                            <span className="text-2xs font-semibold text-warn bg-warn/10 px-1.5 py-0.5 rounded border border-warn/30">
                              Opening balance
                            </span>
                          ) : (
                            <span className="text-2xs font-mono text-text-muted bg-surface px-1.5 py-0.5 rounded border border-border">
                              Voucher: {inv.voucher_type} #{inv.voucher_no}
                            </span>
                          )}
                        </div>
                        <span className="text-xs text-text-muted block mt-0.5">
                          {inv.item_description || 'Goods / Services'}
                        </span>
                      </div>
                    </div>

                    {/* Status Badge */}
                    <div className="flex items-center gap-2 self-start sm:self-auto">
                      {isSettled && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-2xs font-bold bg-success/15 text-success border border-success/30">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>
                            SETTLED
                            {inv.settlement_days !== null && inv.settlement_days !== undefined
                              ? ` (Cleared in ${inv.settlement_days} day${inv.settlement_days === 1 ? '' : 's'})`
                              : ''}
                          </span>
                        </span>
                      )}

                      {isPartial && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-2xs font-bold bg-warn/15 text-warn border border-warn/30">
                          <Clock className="w-3.5 h-3.5" />
                          <span>PARTIALLY PAID • Bal: {formatINR(inv.balance_amount)}</span>
                        </span>
                      )}

                      {isUnpaid && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-2xs font-bold bg-error/15 text-error border border-error/30">
                          <AlertCircle className="w-3.5 h-3.5" />
                          <span>PENDING PAYMENT • Due: {formatINR(inv.balance_amount)}</span>
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Connected Journey Track (Visual Steps) */}
                  <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-center pt-1">
                    {/* Step 1: Bill Added */}
                    <div className="md:col-span-5 bg-surface border border-border rounded-lg p-3 space-y-1.5">
                      <div className="flex items-center justify-between text-2xs font-bold text-text-muted uppercase tracking-wider">
                        <span className="flex items-center gap-1 text-primary">
                          <span className="w-2 h-2 rounded-full bg-primary" />
                          1. Bill Added (Invoiced)
                        </span>
                        <span className="font-mono text-text">{formatTallyDate(inv.bill_date)}</span>
                      </div>
                      <div className="text-sm font-extrabold text-primary font-mono pt-0.5">
                        +{formatINR(inv.bill_amount)}
                      </div>
                      <div className="text-2xs text-text-muted space-y-0.5 pt-1 border-t border-border/50">
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-text">
                            Bill Number:{' '}
                            <strong className="font-mono text-primary font-bold">
                              {inv.bill_ref || inv.voucher_no}
                            </strong>
                            <BillAttachments company={filterCompany} billRef={inv.bill_ref || inv.voucher_no} vendor={effectiveVendor} />
                          </span>
                          <span className="truncate max-w-[150px]">{inv.item_description}</span>
                        </div>
                        <div className="text-3xs text-text-muted">
                          Tally Voucher: {inv.voucher_type} #{inv.voucher_no}
                        </div>
                      </div>
                    </div>

                    {/* Connecting Transition Indicator */}
                    <div className="md:col-span-2 flex flex-col items-center justify-center py-1 md:py-0">
                      <div className="flex items-center gap-1 text-text-muted text-xs font-bold">
                        <span className="hidden md:inline-block w-6 h-[1.5px] bg-border" />
                        <ArrowRight className="w-4 h-4 text-primary shrink-0" />
                        <span className="hidden md:inline-block w-6 h-[1.5px] bg-border" />
                      </div>
                      <span className="text-3xs text-text-muted mt-0.5">
                        {isSettled ? 'Disbursed' : isPartial ? 'Partial' : 'Awaiting'}
                      </span>
                    </div>

                    {/* Step 2: Payment Settlement Voucher(s) */}
                    <div className="md:col-span-5 bg-surface border border-border rounded-lg p-3 space-y-2">
                      {inv.payments && inv.payments.length > 0 ? (
                        <>
                          <div className="flex items-center justify-between text-2xs font-bold text-text-muted uppercase tracking-wider">
                            <span className="flex items-center gap-1 text-success">
                              <CheckCircle2 className="w-3 h-3 text-success" />
                              <span>2. Payment Settlement ({inv.payments.length} {inv.payments.length === 1 ? 'Voucher' : 'Vouchers'})</span>
                            </span>
                            <span className="flex items-center gap-1.5">
                              <BillAttachments company={filterCompany} billRef={inv.bill_ref || inv.voucher_no}
                                kind="payment" vendor={effectiveVendor} allowAdd={hasPermission('pay_bill')} />
                              <span className="font-mono text-success font-bold">
                                Total: -{formatINR(inv.paid_amount)}
                              </span>
                            </span>
                          </div>

                          <div className="space-y-1.5 pt-0.5">
                            {inv.payments.map((p, pIdx) => {
                              const paymentLabel = getOrdinalPaymentLabel(pIdx, inv.payments.length);
                              return (
                                <div
                                  key={`${p.voucher_no}-${pIdx}`}
                                  className="p-2 bg-surface-raised rounded-md border border-border text-2xs space-y-1"
                                >
                                  <div className="flex items-center justify-between">
                                    <span className="font-bold flex items-center gap-1.5">
                                      <span className={`w-1.5 h-1.5 rounded-full ${p.is_note ? 'bg-amber-400' : 'bg-emerald-400'}`} />
                                      <span className="text-text font-bold">{p.is_note ? `${p.voucher_type} (return, not money)` : paymentLabel}</span>
                                      <span className="font-mono text-text-muted text-3xs font-normal">
                                        ({p.is_note ? p.voucher_type : 'Vch'} #{p.voucher_no})
                                      </span>
                                    </span>
                                    <span className="inline-flex items-center gap-1">
                                      <PaymentActions p={p} />
                                      <span className="font-mono font-extrabold text-success text-xs">
                                        -{formatINR(p.amount)}
                                      </span>
                                    </span>
                                  </div>

                                  <div className="flex items-center justify-between text-3xs text-text-muted pt-0.5 border-t border-border/50">
                                    <span
                                      className="truncate max-w-[210px]"
                                      title={p.narration || p.bank_account || p.instrument}
                                    >
                                      {p.bank_account && p.bank_account !== 'Bank Ledger'
                                        ? p.bank_account
                                        : p.instrument}
                                      {p.reference ? ` • Ref: ${p.reference}` : ''}
                                    </span>
                                    <span className="font-mono text-text-muted font-medium">
                                      {formatTallyDate(p.date)}
                                    </span>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                          {inv.balance_amount > 0.01 && hasPermission('pay_bill') && (
                            <button
                              type="button"
                              onClick={() => handleSettleNow(inv)}
                              className="w-full mt-1 flex items-center justify-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white rounded-md text-2xs font-bold"
                            >
                              <span>Pay balance {formatINR(inv.balance_amount)}</span>
                            </button>
                          )}
                        </>
                      ) : (
                        <div className="py-1">
                          <div className="flex items-center justify-between text-2xs font-bold text-text-muted uppercase tracking-wider">
                            <span className="flex items-center gap-1 text-error">
                              <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
                              2. Awaiting Settlement
                            </span>
                            <span className="text-error font-mono">Pending</span>
                          </div>

                          <div className="text-sm font-extrabold text-error font-mono pt-1">
                            Due: {formatINR(inv.balance_amount)}
                          </div>

                          <div className="pt-2">
                            <button
                              type="button"
                              onClick={() => handleSettleNow(inv)}
                              className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white rounded-md text-xs font-bold transition-all shadow-xs cursor-pointer"
                            >
                              <IndianRupee className="w-3.5 h-3.5" />
                              <span>Settle Bill Now</span>
                              <ExternalLink className="w-3 h-3 opacity-80" />
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Card Bottom Audit Metric Bar */}
                  <div className="pt-2.5 border-t border-border/70 flex flex-wrap items-center justify-between text-2xs text-text-muted gap-2">
                    <div className="flex items-center gap-3">
                      <span>
                        Invoiced: <strong className="font-mono text-text">{formatINR(inv.bill_amount)}</strong>
                      </span>
                      <span>•</span>
                      <span>
                        Disbursed: <strong className="font-mono text-success">{formatINR(inv.paid_amount)}</strong>
                      </span>
                      <span>•</span>
                      <span>
                        Outstanding Balance:{' '}
                        <strong
                          className={`font-mono ${inv.balance_amount > 0.01 ? 'text-error' : 'text-success'}`}
                        >
                          {formatINR(inv.balance_amount)}
                        </strong>
                      </span>
                    </div>

                    <div className="flex items-center gap-1 text-text-muted">
                      <ShieldCheck className="w-3.5 h-3.5 text-primary" />
                      <span>Direct Tally Prime Audit Entry</span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {showBar && <div className="border-t border-border">{pagerBar}</div>}

        {/* Section: Direct / Advance Payments (Unlinked to specific single bill) */}
        {unlinkedPayments.length > 0 && (
          <div className="p-4 border-t border-border bg-surface/50 space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h4 className="text-xs font-bold text-text flex items-center gap-1.5">
                  <CreditCard className="w-3.5 h-3.5 text-primary" />
                  <span>On-Account &amp; Advance Disbursements ({unlinkedPayments.length})</span>
                </h4>
                <p className="text-3xs text-text-muted mt-0.5">
                  Direct disbursements or advances recorded without a specific invoice allocation in Tally.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {unlinkedPayments.map((p, idx) => (
                <div
                  key={`${p.voucher_no}-${idx}`}
                  className="bg-surface border border-border rounded-lg p-2.5 text-xs space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-bold text-text">{p.voucher_type || 'Payment'} #{p.voucher_no}</span>
                    <span className="inline-flex items-center gap-1"><PaymentActions p={p} /><span className="font-mono text-success font-bold">-{formatINR(p.amount)}</span></span>
                  </div>
                  <div className="text-2xs text-text-muted flex items-center justify-between">
                    <span>{formatTallyDate(p.date)}</span>
                    <span className="truncate max-w-[150px]">{p.bank_account || p.instrument}</span>
                  </div>
                  {p.reference && (
                    <div className="text-3xs font-mono text-primary truncate">
                      Ref: {p.reference}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
