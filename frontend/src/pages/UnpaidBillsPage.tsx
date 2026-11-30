import React, { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { BillAttachments } from '../components/Attachments/BillAttachments';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Clock,
  Search,
  IndianRupee,
  Edit2,
  Trash2,
  X,
  AlertTriangle,
  Building2,
  ChevronLeft,
  ChevronRight,
  Lock,
  Layers,
  FileText,
  Calendar,
  Download,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import api from '../services/api';
import { PagedBillsResponse, BillItem } from '../types';
import { formatTallyDate, formatINR, toInputDateFormat, calculateDaysElapsed } from '../utils/formatters';
import { DateRangePicker } from '../components/Common/DateRangePicker';
import { downloadError, downloadFile, SORTS } from '../utils/download';

export const UnpaidBillsPage: React.FC = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { selectedCompany, setSelectedCompany, hasPermission } = useAuth();
  const { success, error: showError } = useToast();
  const [sort, setSort] = useState(() => { try { return localStorage.getItem('tf_unpaid_bills_sort') || ''; } catch { return ''; } });
  const [exporting, setExporting] = useState(false);

  const [page, setPage] = useState(1);
  const [searchTerm, setSearchTerm] = useState('');
  const [dueFilter, setDueFilter] = useState<'' | 'late' | 'week'>('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [filterCompany, setFilterCompany] = useState<string>(selectedCompany || 'ALL');
  const [editBill, setEditBill] = useState<BillItem | null>(null);
  const [deleteBill, setDeleteBill] = useState<BillItem | null>(null);
  const [deleteReason, setDeleteReason] = useState('Incorrect voucher entry');

  // Form states for Edit Dialog
  const [editVendor, setEditVendor] = useState('');
  const [editItem, setEditItem] = useState('');
  const [editGroup, setEditGroup] = useState('Fixed Assets');
  const [editAmount, setEditAmount] = useState('');
  const [editGst, setEditGst] = useState('');
  const [editDate, setEditDate] = useState('');

  // Fetch all available companies safely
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
  const companies = Array.isArray(companiesList) ? companiesList : [];

  // Fetch unpaid bills (15 per page)
  const { data: billsData, isLoading } = useQuery<PagedBillsResponse>({
    queryKey: ['unpaid_bills', filterCompany, page, searchTerm, startDate, endDate, dueFilter, sort],
    queryFn: async () => {
      const params = new URLSearchParams({
        page: page.toString(),
        page_size: '15',
      });
      if (filterCompany && filterCompany !== 'ALL') {
        params.set('company', filterCompany);
      }
      if (searchTerm.trim()) {
        params.set('search', searchTerm.trim());
      }
      if (startDate) {
        params.set('start_date', startDate);
      }
      if (endDate) {
        params.set('end_date', endDate);
      }
      if (dueFilter) params.set('due', dueFilter);
      if (sort) params.set('sort', sort);
      const res = await api.get<PagedBillsResponse>(`/bills/unpaid?${params.toString()}`);
      return res.data;
    },
    staleTime: 5000,
  });

  // Open Edit Modal
  const openEditModal = (bill: BillItem) => {
    setEditBill(bill);
    setEditVendor(bill.vendor);
    setEditItem(bill.item);
    setEditGroup(bill.group || 'Fixed Assets');
    // Bills with TDS: Tally holds the amount payable after TDS; the form works on the invoice total
    setEditAmount((bill.gross_amount ?? bill.amount).toString());
    setEditGst(bill.gst_amount != null ? String(bill.gst_amount) : '');
    setEditDate(toInputDateFormat(bill.date) || new Date().toISOString().slice(0, 10));
  };

  // Edit Mutation
  const editBillMutation = useMutation({
    mutationFn: async () => {
      if (!editBill) return;
      const targetComp = editBill.company || filterCompany || selectedCompany;
      return api.put(`/bills/${encodeURIComponent(editBill.ref)}`, {
        company: targetComp,
        vendor: editVendor.trim(),
        item: editItem.trim(),
        group: editGroup.trim() || 'Fixed Assets',
        amount: parseFloat(editAmount),
        date: editDate,
        ...(editBill.tds_outcome ? { gst_amount: parseFloat(editGst) || 0 } : {}),
      });
    },
    onSuccess: () => {
      success('Bill Updated', `Bill #${editBill?.ref} updated in Tally Prime.`);
      queryClient.invalidateQueries({ queryKey: ['unpaid_bills'] });
      setEditBill(null);
    },
  });

  // Delete Mutation
  const deleteBillMutation = useMutation({
    mutationFn: async () => {
      if (!deleteBill) return;
      const targetComp = deleteBill.company || filterCompany || selectedCompany;
      return api.delete(`/bills/${encodeURIComponent(deleteBill.ref)}`, {
        data: {
          company: targetComp,
          reason: deleteReason.trim(),
        },
      });
    },
    onSuccess: () => {
      success('Bill Deleted', `Bill #${deleteBill?.ref} permanently deleted from Tally Prime.`);
      queryClient.invalidateQueries({ queryKey: ['unpaid_bills'] });
      setDeleteBill(null);
    },
  });

  const handleSettle = (bill: BillItem) => {
    const targetComp = bill.company || (filterCompany !== 'ALL' ? filterCompany : selectedCompany);
    navigate(
      `/pay-bill?ref=${encodeURIComponent(bill.ref)}&vendor=${encodeURIComponent(bill.vendor)}&amount=${bill.amount}&company=${encodeURIComponent(targetComp)}`
    );
  };

  const totalPages = billsData?.pages || 1;

  return (
    <div className="space-y-5">
      {/* Page Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h2 className="text-xl font-bold text-text flex items-center gap-2">
            <Clock className="w-5 h-5 text-amber-500" />
            <span>Unpaid Bills</span>
          </h2>
          <p className="text-xs text-text-muted mt-1">
            Supplier bills not yet paid in Tally Prime. Search, edit, or pay them in one click.
          </p>
        </div>
      </div>

      {/* Prominent Large Metric Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {/* Total Outstanding Card */}
        <div className="bg-surface border border-border/80 rounded-xl p-4 shadow-sm relative overflow-hidden flex items-center justify-between">
          <div className="space-y-1">
            <div className="flex items-center gap-1.5 text-xs uppercase font-bold tracking-wider text-rose-500">
              <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
              <span>Total still to pay</span>
            </div>
            <div className="text-2xl sm:text-3xl font-extrabold font-mono text-rose-500 tracking-tight">
              {formatINR(billsData?.total_amount || 0)}
            </div>
            <div className="text-2xs text-text-muted">
              {filterCompany === 'ALL'
                ? 'Aggregated across all connected companies in Tally Prime'
                : `Active payable balance in ${filterCompany}`}
            </div>
          </div>
          <div className="p-3 bg-rose-500/10 rounded-xl text-rose-500 shrink-0">
            <IndianRupee className="w-8 h-8" />
          </div>
        </div>

        {/* Open Bills Card */}
        <div className="bg-surface border border-border/80 rounded-xl p-4 shadow-sm relative overflow-hidden flex items-center justify-between">
          <div className="space-y-1">
            <div className="flex items-center gap-1.5 text-xs uppercase font-bold tracking-wider text-primary">
              <FileText className="w-3.5 h-3.5" />
              <span>Unpaid bills</span>
            </div>
            <div className="text-2xl sm:text-3xl font-extrabold text-text tracking-tight">
              {billsData?.total || 0}
              <span className="text-sm font-semibold text-text-muted ml-1.5">vouchers</span>
            </div>
            <div className="text-2xs text-text-muted">
              {totalPages > 1
                ? `Showing 15 records per page • Page ${billsData?.page || 1} of ${totalPages}`
                : `${billsData?.total || 0} active open bills in scope`}
            </div>
          </div>
          <div className="p-3 bg-primary/10 rounded-xl text-primary shrink-0">
            <Layers className="w-8 h-8" />
          </div>
        </div>
      </div>

      {/* Search & Company & Date Filter Controls Bar */}
      <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        {/* Search Input */}
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-text-muted absolute left-3 top-2.5" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => {
              setSearchTerm(e.target.value);
              setPage(1);
            }}
            placeholder="Search by supplier name, bill ref #, or item description..."
            className="w-full bg-surface-raised border border-border text-text text-xs rounded-lg pl-9 pr-3 py-2 focus:outline-none focus:border-primary transition-colors"
          />
        </div>

        {/* Late / due this week */}
        <div className="flex rounded-lg border border-border overflow-hidden shrink-0 text-xs" role="group" aria-label="Due">
          {([['', 'All'], ['late', 'Late'], ['week', 'Due this week']] as ['' | 'late' | 'week', string][]).map(([k, label]) => (
            <button key={k || 'all'} type="button" aria-pressed={dueFilter === k}
              onClick={() => { setDueFilter(k); setPage(1); }}
              className={`px-3 py-1.5 font-bold ${dueFilter === k ? (k === 'late' ? 'bg-rose-500 text-white' : 'bg-primary text-white') : 'text-text-muted hover:bg-surface-raised'}`}>
              {label}
            </button>
          ))}
        </div>

        {/* Single Unified Date Range Picker (1st to 14th full cover) */}
        <DateRangePicker
          startDate={startDate}
          endDate={endDate}
          onChange={(start, end) => {
            setStartDate(start);
            setEndDate(end);
            setPage(1);
          }}
        />

        <select value={sort} aria-label="Sort"
          onChange={(e) => { setSort(e.target.value); setPage(1); try { localStorage.setItem('tf_unpaid_bills_sort', e.target.value); } catch { /* ok */ } }}
          className="bg-surface-raised border border-border rounded-lg px-3 py-1.5 text-xs text-text font-bold focus:outline-none focus:border-primary cursor-pointer">
          <option value="">Sort: as in Tally</option>
          {SORTS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
        </select>
        <button type="button" disabled={exporting || !billsData?.items?.length}
          onClick={async () => {
            setExporting(true);
            try {
              await downloadFile('/bills/unpaid', {
                company: filterCompany !== 'ALL' ? filterCompany : undefined, search: searchTerm.trim() || undefined,
                start_date: startDate || undefined, end_date: endDate || undefined, due: dueFilter || undefined, sort: sort || undefined, format: 'xlsx',
              }, 'Unpaid_bills.xlsx');
            } catch (e) { showError('Download failed', await downloadError(e, 'Could not make the Excel file.')); }
            finally { setExporting(false); }
          }}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface-raised text-xs text-text font-bold hover:bg-surface disabled:opacity-50">
          <Download className="w-3.5 h-3.5" /> {exporting ? 'Making...' : 'Excel'}
        </button>

        {/* Company Filter Selector */}
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 text-xs text-text-muted font-semibold whitespace-nowrap">
            <Building2 className="w-4 h-4 text-primary" />
            <span>Company:</span>
          </div>
          <select
            value={filterCompany}
            onChange={(e) => {
              setFilterCompany(e.target.value);
              if (e.target.value && e.target.value !== 'ALL' && !e.target.value.startsWith('🌐')) setSelectedCompany(e.target.value); // same company on every tab
              setPage(1);
            }}
            className="bg-surface-raised border border-border rounded-lg px-3 py-1.5 text-xs text-text font-bold focus:outline-none focus:border-primary cursor-pointer shadow-2xs"
          >
            <option value="ALL">🌐 All Companies (Global View)</option>
            {companies.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Bills Table */}
      <div className="bg-surface border border-border rounded-xl shadow-xs overflow-hidden">
        {isLoading ? (
          <div className="text-center py-16 text-text-muted text-xs space-y-2">
            <div className="w-6 h-6 border-2 border-primary border-t-transparent rounded-full animate-spin mx-auto" />
            <div>Loading open bills from Tally Prime...</div>
          </div>
        ) : billsData?.items && billsData.items.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-raised text-2xs uppercase text-text-muted font-bold tracking-wider">
                  <th className="py-3 px-3.5">Date &amp; Time</th>
                  <th className="py-3 px-3.5">Invoice Ref #</th>
                  {filterCompany === 'ALL' && <th className="py-3 px-3.5">Company</th>}
                  <th className="py-3 px-3.5">Supplier Name</th>
                  <th className="py-3 px-3.5">Product / Expense Item</th>
                  <th className="py-3 px-3.5 text-right">Amount (₹)</th>
                  <th className="py-3 px-3.5 text-center">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border font-medium">
                {billsData.items.map((b) => (
                  <tr key={`${b.company}-${b.ref}`} className="hover:bg-surface-raised/60 transition-colors">
                    {/* Clean Formatted Accounting Date (DD-MM-YYYY) with Exact Time & Age Calculation */}
                    <td className="py-2.5 px-3.5 text-text font-mono font-semibold">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span>{formatTallyDate(b.date)}</span>
                        {b.time && (
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-3xs font-mono font-bold bg-primary/10 text-primary border border-primary/20 shadow-2xs">
                            <Clock className="w-2.5 h-2.5 text-primary" />
                            {b.time}
                          </span>
                        )}
                      </div>
                      {calculateDaysElapsed(b.date) !== null && (
                        <div className="text-3xs font-sans text-text-muted mt-0.5 flex items-center gap-1">
                          <span>
                            {calculateDaysElapsed(b.date) === 0
                              ? 'Today'
                              : `${calculateDaysElapsed(b.date)} days ago`}
                          </span>
                          {b.time && <span className="text-text-muted/60">&bull; {b.time}</span>}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 px-3.5 font-mono font-bold text-primary">
                      #{b.ref}
                      {b.voucher_no && <div className="mt-0.5 font-sans text-3xs text-text-muted">Vch {b.voucher_no}</div>}
                      {b.is_opening && <div className="mt-0.5 font-sans text-3xs font-semibold text-amber-300">Opening balance</div>}
                      {b.pending && (
                        <div className="mt-0.5 font-sans text-3xs font-bold text-amber-300" title="Saved while Tally was offline">
                          Not in Tally yet
                        </div>
                      )}
                    </td>
                    {filterCompany === 'ALL' && (
                      <td className="py-2.5 px-3.5">
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-2xs font-bold bg-primary/10 text-primary border border-primary/20">
                          <Building2 className="w-3 h-3" />
                          {b.company}
                        </span>
                      </td>
                    )}
                    <td className="py-2.5 px-3.5 text-text font-bold">{b.vendor}
                      {b.billwise_off && <div className="text-3xs font-normal text-amber-300" title="Bill-wise is off for this supplier in Tally: bill-wise amounts are a best guess">bill-wise off</div>}</td>
                    <td className="py-2.5 px-3.5 text-text">{b.item}</td>
                    <td className="py-2.5 px-3.5 text-right font-mono font-bold text-rose-500 text-xs">
                      {formatINR(b.amount)}
                      {b.tds_outcome && (
                        <div className="mt-0.5 font-sans text-3xs font-normal text-text-muted" title={b.tds_section || ''}>
                          {b.tds_outcome === 'DEDUCTED' && b.tds_amount
                            ? `after TDS ${formatINR(b.tds_amount)} (bill ${formatINR(b.gross_amount ?? b.amount)})`
                            : b.tds_outcome === 'BELOW_THRESHOLD' ? 'no TDS: below limit' : b.tds_outcome === 'EXEMPT' ? 'no TDS: exempt' : 'no TDS: n/a'}
                        </div>
                      )}
                      {b.due_date && (
                        <div className={`mt-0.5 font-sans text-3xs ${b.overdue_days ? 'text-rose-400 font-bold' : 'text-text-muted font-normal'}`}>
                          {b.overdue_days ? `Late ${b.overdue_days} days` : `Due ${b.due_date.slice(8, 10)}-${b.due_date.slice(5, 7)}-${b.due_date.slice(0, 4)}`}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 px-3.5 text-center">
                      <div className="flex items-center justify-center gap-1.5">
                        {/* Settle Button with Indian Rupee */}
                        {hasPermission('pay_bill') ? (
                          <button
                            onClick={() => handleSettle(b)}
                            className="flex items-center gap-1 px-2.5 py-1 bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-400 border border-emerald-500/30 rounded-md text-2xs font-bold transition-all cursor-pointer shadow-2xs hover:shadow-xs"
                            title="Settle this bill now"
                          >
                            <IndianRupee className="w-3 h-3" />
                            <span>Settle</span>
                          </button>
                        ) : (
                          <span className="flex items-center gap-1 text-2xs text-text-muted bg-surface-raised px-2 py-0.5 rounded border border-border">
                            <Lock className="w-2.5 h-2.5" />
                            <span>View Only</span>
                          </span>
                        )}

                        {/* Saved offline: change it on the Pending screen (it is not in Tally yet) */}
                        {b.pending && (
                          <Link to="/pending" className="text-2xs text-amber-300 underline whitespace-nowrap">
                            Edit in Pending
                          </Link>
                        )}

                        {/* Attached bill image / PDF */}
                        <BillAttachments company={b.company} billRef={b.ref} vendor={b.vendor} allowAdd={hasPermission('add_bill')} />

                        {/* Edit Button */}
                        {hasPermission('add_bill') && !b.pending && (
                          <button
                            onClick={() => openEditModal(b)}
                            className="p-1 text-text-muted hover:text-primary rounded hover:bg-surface transition-colors cursor-pointer"
                            title="Edit Bill"
                          >
                            <Edit2 className="w-3.5 h-3.5" />
                          </button>
                        )}

                        {/* Delete Button */}
                        {hasPermission('add_bill') && !b.pending && (
                          <button
                            onClick={() => setDeleteBill(b)}
                            className="p-1 text-text-muted hover:text-error rounded hover:bg-surface transition-colors cursor-pointer"
                            title="Delete Bill"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="text-center py-16 text-text-muted text-xs space-y-1.5">
            <div className="text-sm font-semibold text-text">No Unpaid Bills Found</div>
            <div className="max-w-md mx-auto">
              {startDate || endDate ? (
                <span>
                  No bills found in the selected date range. Click{' '}
                  <button
                    type="button"
                    onClick={() => {
                      setStartDate('');
                      setEndDate('');
                    }}
                    className="text-primary hover:underline font-bold inline-flex items-center cursor-pointer"
                  >
                    Clear Date Filter
                  </button>{' '}
                  to view all open bills.
                </span>
              ) : filterCompany === 'ALL' ? (
                'All invoices across all companies are fully settled or match no filters.'
              ) : (
                `No unpaid bills in ${filterCompany}. Choose another company above to see its bills.`
              )}
            </div>
          </div>
        )}

        {/* Bottom Pagination Bar: only show when more than 1 page */}
        {billsData && billsData.total > 0 && totalPages > 1 && (
          <div className="p-3 border-t border-border bg-surface-raised flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-text-muted">
            <div>
              Showing page <strong className="text-text">{billsData.page}</strong> of{' '}
              <strong className="text-text">{totalPages}</strong> ({billsData.total} total open bills • 15 per page)
            </div>

            <div className="flex items-center gap-1">
              {/* Prev Button */}
              <button
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="p-1.5 rounded-md border border-border bg-surface hover:bg-surface-raised text-text disabled:opacity-40 transition-colors cursor-pointer"
                title="Previous Page"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>

              {/* Numbered Page Buttons */}
              {Array.from({ length: totalPages }, (_, i) => i + 1).map((pNum) => (
                <button
                  key={pNum}
                  onClick={() => setPage(pNum)}
                  className={`min-w-7 h-7 px-2 rounded-md text-xs font-bold transition-all cursor-pointer ${
                    pNum === page
                      ? 'bg-primary text-white shadow-xs'
                      : 'border border-border bg-surface hover:bg-surface-raised text-text'
                  }`}
                >
                  {pNum}
                </button>
              ))}

              {/* Next Button */}
              <button
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="p-1.5 rounded-md border border-border bg-surface hover:bg-surface-raised text-text disabled:opacity-40 transition-colors cursor-pointer"
                title="Next Page"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Edit Bill Dialog (Ref Locked) */}
      {editBill && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-surface border border-border rounded-lg shadow-2xl max-w-md w-full p-5 space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center justify-between pb-2 border-b border-border">
              <div className="flex items-center gap-2 text-primary">
                <Edit2 className="w-4 h-4" />
                <h3 className="font-bold text-sm text-text">Edit Unpaid Bill #{editBill.ref}</h3>
              </div>
              <button onClick={() => setEditBill(null)} className="text-text-muted hover:text-text cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                editBillMutation.mutate();
              }}
              className="space-y-3"
            >
              <div>
                <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                  Invoice Reference # (Audit Locked)
                </label>
                <input
                  type="text"
                  disabled
                  value={editBill.ref}
                  className="w-full bg-surface-raised border border-border text-text-muted text-xs font-mono font-bold rounded px-3 py-1.5 cursor-not-allowed"
                />
              </div>

              <div>
                <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                  Supplier / Vendor Name
                </label>
                <input
                  type="text"
                  required
                  value={editVendor}
                  onChange={(e) => setEditVendor(e.target.value)}
                  className="w-full bg-background border border-border text-text text-xs rounded px-3 py-1.5 focus:outline-none focus:border-primary"
                />
              </div>

              <div>
                <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                  Product / Expense Item
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={editItem}
                  onChange={(e) => setEditItem(e.target.value)}
                  className="w-full bg-background border border-border text-text text-xs rounded px-3 py-1.5 focus:outline-none focus:border-primary"
                />
              </div>

              <div>
                <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                  Tally Group
                </label>
                <div className="relative">
                  <input
                    type="text"
                    required
                    value={editGroup}
                    onChange={(e) => setEditGroup(e.target.value)}
                    placeholder="e.g. Fixed Assets, Indirect Expenses"
                    list="edit-bill-group-options"
                    className="w-full bg-background border border-border text-text text-xs rounded px-3 py-1.5 focus:outline-none focus:border-primary font-medium"
                  />
                  <datalist id="edit-bill-group-options">
                    <option value="Fixed Assets" />
                    <option value="Indirect Expenses" />
                    <option value="Direct Expenses" />
                    <option value="Duties & Taxes" />
                    <option value="Purchase Accounts" />
                    <option value="Current Assets" />
                    <option value="Current Liabilities" />
                    <option value="Capital Account" />
                  </datalist>
                </div>
                <span className="text-3xs text-text-muted mt-0.5 block">
                  Parent account group in Tally Prime (auto-provisions if new).
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Bill Amount (₹)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    required
                    value={editAmount}
                    onChange={(e) => setEditAmount(e.target.value)}
                    className="w-full bg-background border border-border text-text text-xs font-mono font-bold rounded px-3 py-1.5 focus:outline-none focus:border-primary"
                  />
                  {editBill.tds_outcome && (
                    <div className="mt-1.5 space-y-1.5" data-testid="edit-tds-note">
                      <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold">GST included (₹)
                        <input type="number" step="0.01" min="0" value={editGst} onChange={(e) => setEditGst(e.target.value)} aria-label="GST included"
                          className="mt-1 w-full bg-background border border-border text-text text-xs font-mono font-bold rounded px-3 py-1.5 focus:outline-none focus:border-primary" />
                      </label>
                      <span className="text-2xs text-text-muted block">
                        This is the bill total. TDS ({editBill.tds_section}) is worked out again on the new amount.
                      </span>
                    </div>
                  )}
                </div>
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold">
                      Bill Date
                    </label>
                    {calculateDaysElapsed(editDate) !== null && (
                      <span className="text-3xs text-primary font-semibold">
                        {calculateDaysElapsed(editDate) === 0
                          ? 'Today'
                          : `${calculateDaysElapsed(editDate)} days elapsed`}
                      </span>
                    )}
                  </div>
                  <input
                    type="date"
                    required
                    value={editDate}
                    onChange={(e) => setEditDate(e.target.value)}
                    className="w-full bg-background border border-border text-text text-xs rounded px-3 py-1.5 focus:outline-none focus:border-primary cursor-pointer font-mono font-bold"
                  />
                </div>
              </div>

              <div className="pt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setEditBill(null)}
                  className="px-3 py-1.5 text-xs text-text-muted rounded border border-border hover:bg-surface-raised cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={editBillMutation.isPending}
                  className="px-4 py-1.5 text-xs font-bold text-white bg-primary hover:bg-primary-hover rounded shadow disabled:opacity-50 cursor-pointer"
                >
                  {editBillMutation.isPending ? 'Updating...' : 'Save Changes'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Confirmation Dialog */}
      {deleteBill && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-surface border border-border rounded-lg shadow-2xl max-w-md w-full p-5 space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center gap-2 text-error pb-2 border-b border-border">
              <AlertTriangle className="w-5 h-5 shrink-0" />
              <h3 className="font-bold text-sm text-text">Permanently Delete Bill?</h3>
            </div>

            <p className="text-xs text-text leading-relaxed">
              Are you sure you want to delete <strong>Bill #{deleteBill.ref}</strong> for{' '}
              <strong>{deleteBill.vendor}</strong> (
              <strong className="text-error">{formatINR(deleteBill.amount)}</strong>) from Tally Prime?
              This action cannot be undone.
            </p>

            <div>
              <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                Reason for Permanent Deletion *
              </label>
              <input
                type="text"
                required
                value={deleteReason}
                onChange={(e) => setDeleteReason(e.target.value)}
                placeholder="Reason (logged in MCA forensic audit trail)"
                className="w-full bg-background border border-border text-text text-xs rounded px-3 py-1.5 focus:outline-none focus:border-primary"
              />
            </div>

            <div className="pt-2 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeleteBill(null)}
                className="px-3 py-1.5 text-xs text-text-muted rounded border border-border hover:bg-surface-raised cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleteBillMutation.isPending}
                onClick={() => deleteBillMutation.mutate()}
                className="px-4 py-1.5 text-xs font-bold text-white bg-error hover:bg-error/90 rounded shadow disabled:opacity-50 cursor-pointer"
              >
                {deleteBillMutation.isPending ? 'Deleting...' : 'Delete from Tally'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
