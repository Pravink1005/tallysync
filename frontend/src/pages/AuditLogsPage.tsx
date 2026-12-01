import React, { useState } from 'react';
import { AttachmentButton } from '../components/Attachments/AttachmentViewer';
import { CashReportModal } from '../components/Modals/CashReportModal';
import { useQuery } from '@tanstack/react-query';
import {
  ShieldAlert,
  FileSpreadsheet,
  FileText,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  CheckCircle2,
  Calendar,
  User as UserIcon,
  Building2,
  Activity,
  RotateCcw,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { api } from '../services/api';
import type { PagedAuditLogsResponse, AuditLogItem } from '../types';
import { formatTallyDate } from '../utils/formatters';

export const AuditLogsPage: React.FC = () => {
  const { user } = useAuth();
  const { addToast } = useToast();

  const [companyFilter, setCompanyFilter] = useState<string>('ALL');
  const [userFilter, setUserFilter] = useState<string>('ALL');
  const [actionFilter, setActionFilter] = useState<string>('ALL');
  const [dateFilter, setDateFilter] = useState<string>('');
  const [page, setPage] = useState<number>(1);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const pageSize = 15;

  const [downloadingPdf, setDownloadingPdf] = useState<boolean>(false);
  const [cashReportOpen, setCashReportOpen] = useState(false);
  const [downloadingExcel, setDownloadingExcel] = useState<boolean>(false);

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
  const companies = Array.isArray(companiesList) ? companiesList : [];

  // Fetch registered users for username filter dropdown
  const { data: usersList = [] } = useQuery<any[]>({
    queryKey: ['users'],
    queryFn: async () => {
      try {
        const res = await api.get<any[]>('/users');
        return Array.isArray(res.data) ? res.data : [];
      } catch {
        return [];
      }
    },
    staleTime: 60000,
  });

  // Fetch paginated audit logs
  const {
    data: auditData,
    isLoading,
    isFetching,
    refetch,
  } = useQuery<PagedAuditLogsResponse>({
    queryKey: ['audit-logs', companyFilter, userFilter, actionFilter, dateFilter, page],
    queryFn: async () => {
      const params: Record<string, string | number> = {
        page,
        page_size: pageSize,
      };
      if (companyFilter && companyFilter !== 'ALL') params.company = companyFilter;
      if (userFilter && userFilter !== 'ALL') params.user = userFilter;
      if (actionFilter && actionFilter !== 'ALL') params.action = actionFilter;
      if (dateFilter) params.date = dateFilter;

      const res = await api.get<PagedAuditLogsResponse>('/audit/logs', { params });
      return res.data;
    },
    enabled: user?.role === 'admin',
  });

  const handleDownloadPdf = async () => {
    try {
      setDownloadingPdf(true);
      const params: Record<string, string> = {};
      if (companyFilter && companyFilter !== 'ALL') params.company = companyFilter;
      if (userFilter && userFilter !== 'ALL') params.user = userFilter;
      if (actionFilter && actionFilter !== 'ALL') params.action = actionFilter;
      if (dateFilter) params.date = dateFilter;

      const res = await api.get('/audit/pdf', {
        params,
        responseType: 'blob',
      });

      const blob = new Blob([res.data], { type: 'application/pdf' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `TallyFlow_Audit_Trail_${dateFilter || 'report'}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);

      addToast({
        title: 'PDF Exported',
        message: 'Forensic MCA Rule 3(1) PDF successfully downloaded.',
        type: 'success',
      });
    } catch {
      addToast({
        title: 'Export Failed',
        message: 'Could not generate audit PDF report.',
        type: 'error',
      });
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleDownloadExcel = async () => {
    try {
      setDownloadingExcel(true);
      const params: Record<string, string> = {};
      if (companyFilter && companyFilter !== 'ALL') params.company = companyFilter;
      if (userFilter && userFilter !== 'ALL') params.user = userFilter;
      if (actionFilter && actionFilter !== 'ALL') params.action = actionFilter;
      if (dateFilter) params.date = dateFilter;

      const res = await api.get('/audit/excel', {
        params,
        responseType: 'blob',
      });

      const blob = new Blob([res.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `TallyFlow_Audit_Trail_${dateFilter || 'report'}.xlsx`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);

      addToast({
        title: 'Excel Exported',
        message: 'Compliance audit trail workbook downloaded.',
        type: 'success',
      });
    } catch {
      addToast({
        title: 'Export Failed',
        message: 'Could not generate Excel compliance workbook.',
        type: 'error',
      });
    } finally {
      setDownloadingExcel(false);
    }
  };

  if (user?.role !== 'admin') {
    return (
      <div className="p-8 text-center bg-surface border border-border rounded-xl shadow-xs">
        <ShieldAlert className="w-10 h-10 text-error mx-auto mb-3" />
        <h2 className="text-base font-semibold text-text">Admin Only Access</h2>
        <p className="text-text-muted mt-1 text-sm">
          Audit Log (MCA Rule 3(1)) are strictly restricted to system administrators.
        </p>
      </div>
    );
  }

  const logs: AuditLogItem[] = auditData?.items || [];
  const total = auditData?.total || 0;
  const totalPages = auditData?.pages || 1;

  const getActionBadgeColor = (action: string) => {
    if (action.startsWith('AUTH_')) return 'bg-primary/10 text-primary border-primary/20';
    if (action.startsWith('BILL_CREATE')) return 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20';
    if (action.startsWith('BILL_DELETE')) return 'bg-rose-500/10 text-rose-500 border-rose-500/20';
    if (action.startsWith('PAYMENT_')) return 'bg-primary/15 text-primary border-primary/30';
    if (action.startsWith('USER_')) return 'bg-primary-light/10 text-primary-light border-primary-light/20';
    return 'bg-surface-raised text-text-muted border-border';
  };

  const formatTimestamp = (ts?: string) => {
    if (!ts) return 'N/A';
    // If format is YYYY-MM-DD HH:mm:ss, convert date portion to DD-MM-YYYY
    const parts = ts.split(' ');
    if (parts.length === 2) {
      return `${formatTallyDate(parts[0])} ${parts[1]}`;
    }
    return ts;
  };

  return (
    <div className="space-y-4">
      {/* Header & Export Actions */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 pb-3 border-b border-border">
        <div>
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-primary" />
            <h2 className="text-lg font-bold text-text">Audit Log (MCA Rule 3(1))</h2>
          </div>
          <p className="text-2xs text-text-muted mt-0.5">
            Record of every bill, payment, ledger and user change and every sign-in made through TallyFlow (Companies (Accounts) Rules, 2014, Rule 3(1)).
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setCashReportOpen(true)}
            disabled={companies.length === 0}
            title="Suppliers paid more than the day limit in cash on one day (Income Tax s.40A(3))"
            className="inline-flex items-center whitespace-nowrap gap-1.5 px-3 py-1.5 bg-surface-raised hover:bg-border/30 text-text border border-border rounded-lg text-xs font-semibold transition-colors disabled:opacity-50 cursor-pointer shadow-2xs"
          >
            <span className="text-amber-400 font-bold">₹</span>
            <span>Cash report</span>
          </button>
          {cashReportOpen && (
            <CashReportModal companies={companies} defaultCompany={companyFilter} onClose={() => setCashReportOpen(false)} />
          )}
          <button
            onClick={handleDownloadExcel}
            disabled={downloadingExcel || logs.length === 0}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-surface-raised hover:bg-border/30 text-text border border-border rounded-lg text-xs font-semibold transition-colors disabled:opacity-50 cursor-pointer shadow-2xs"
          >
            <FileSpreadsheet className={`w-3.5 h-3.5 text-emerald-400 ${downloadingExcel ? 'animate-spin' : ''}`} />
            <span>{downloadingExcel ? 'Exporting...' : 'Export Excel'}</span>
          </button>

          <button
            onClick={handleDownloadPdf}
            disabled={downloadingPdf || logs.length === 0}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white rounded-lg text-xs font-semibold shadow-xs transition-colors disabled:opacity-50 cursor-pointer"
          >
            <FileText className={`w-3.5 h-3.5 ${downloadingPdf ? 'animate-spin' : ''}`} />
            <span>{downloadingPdf ? 'Exporting...' : 'Download PDF'}</span>
          </button>
        </div>
      </div>

      {/* Filter Toolbar */}
      <div className="bg-surface border border-border rounded-xl p-3.5 shadow-xs flex flex-wrap items-end gap-3">
        {/* Company Filter (Allows choosing All Companies or any specific company) */}
        <div className="min-w-[170px] flex-1">
          <label className="block text-2xs font-bold text-text-muted mb-1 flex items-center gap-1">
            <Building2 className="w-3 h-3 text-primary" />
            <span>Company</span>
          </label>
          <select
            value={companyFilter}
            onChange={(e) => {
              setCompanyFilter(e.target.value);
              setPage(1);
            }}
            className="w-full bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-xs text-text font-bold focus:outline-none focus:border-primary cursor-pointer"
          >
            <option value="ALL">🌐 All Companies</option>
            {companies.map((c: string) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        {/* Username Filter */}
        <div className="min-w-[130px] flex-1">
          <label className="block text-2xs font-bold text-text-muted mb-1 flex items-center gap-1">
            <UserIcon className="w-3 h-3 text-primary" />
            <span>Username</span>
          </label>
          <select
            value={userFilter}
            onChange={(e) => {
              setUserFilter(e.target.value);
              setPage(1);
            }}
            className="w-full bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-xs text-text focus:outline-none focus:border-primary cursor-pointer"
          >
            <option value="ALL">All Users</option>
            {usersList.map((u: any) => (
              <option key={u.username} value={u.username}>
                {u.username}
              </option>
            ))}
          </select>
        </div>

        {/* Action Type Filter */}
        <div className="min-w-[150px] flex-1">
          <label className="block text-2xs font-bold text-text-muted mb-1 flex items-center gap-1">
            <Activity className="w-3 h-3 text-primary" />
            <span>Action Type</span>
          </label>
          <select
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value);
              setPage(1);
            }}
            className="w-full bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-xs text-text focus:outline-none focus:border-primary cursor-pointer"
          >
            <option value="ALL">All Actions</option>
            <option value="AUTH_LOGIN_SUCCESS">AUTH_LOGIN_SUCCESS</option>
            <option value="AUTH_LOGIN_FAILED">AUTH_LOGIN_FAILED</option>
            <option value="AUTH_LOGOUT">AUTH_LOGOUT</option>
            <option value="BILL_CREATE">BILL_CREATE</option>
            <option value="BILL_EDIT">BILL_EDIT</option>
            <option value="BILL_DELETE">BILL_DELETE</option>
            <option value="PAYMENT_CREATE">PAYMENT_CREATE</option>
            <option value="USER_CREATE">USER_CREATE</option>
            <option value="USER_TOGGLE">USER_TOGGLE</option>
            <option value="USER_DELETE">USER_DELETE</option>
          </select>
        </div>

        {/* Date Filter with Instant Calendar Picker */}
        <div className="min-w-[140px] flex-1">
          <label className="block text-2xs font-bold text-text-muted mb-1 flex items-center gap-1">
            <Calendar className="w-3 h-3 text-primary" />
            <span>Date (Click for Calendar)</span>
          </label>
          <input
            type="date"
            value={dateFilter}
            onChange={(e) => {
              setDateFilter(e.target.value);
              setPage(1);
            }}
            onClick={(e) => e.currentTarget.showPicker && e.currentTarget.showPicker()}
            className="w-full bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-xs text-text focus:outline-none focus:border-primary cursor-pointer"
          />
        </div>

        {/* Compact Reset & Refresh Controls */}
        <div className="flex items-center gap-1.5 pb-0.5">
          <button
            onClick={() => {
              setCompanyFilter('ALL');
              setUserFilter('ALL');
              setActionFilter('ALL');
              setDateFilter('');
              setPage(1);
            }}
            className="px-2.5 py-1.5 bg-surface-raised hover:bg-border/30 text-text border border-border rounded-lg text-2xs font-bold transition-all cursor-pointer flex items-center gap-1 shadow-2xs"
            title="Reset All Filters"
          >
            <RotateCcw className="w-3 h-3 text-text-muted" />
            <span>Reset</span>
          </button>

          <button
            onClick={() => refetch()}
            disabled={isFetching}
            className="p-1.5 bg-surface-raised hover:bg-border/30 text-text border border-border rounded-lg transition-colors cursor-pointer shadow-2xs"
            title="Refresh logs"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? 'animate-spin text-primary' : ''}`} />
          </button>
        </div>
      </div>

      {/* Audit Log Table */}
      <div className="bg-surface border border-border rounded-xl shadow-xs overflow-hidden">
        <div className="px-4 py-3 border-b border-border bg-surface-raised flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-primary" />
            <span className="font-bold text-text text-sm">Audit entries</span>
          </div>
          <span className="text-xs text-text-muted font-mono font-semibold">{total} records captured</span>
        </div>

        {isLoading ? (
          <div className="p-12 text-center text-text-muted text-xs space-y-2">
            <div className="w-6 h-6 border-2 border-primary border-t-transparent rounded-full animate-spin mx-auto" />
            <div>Loading audit log entries...</div>
          </div>
        ) : logs.length === 0 ? (
          <div className="p-12 text-center text-text-muted text-sm space-y-1">
            <CheckCircle2 className="w-8 h-8 text-text-muted mx-auto mb-2 opacity-60" />
            <p className="font-bold text-text">No audit entries matching the selected criteria.</p>
            <p className="text-xs text-text-muted">Adjust the filter parameters or reset filters above.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-border bg-surface-raised/80 text-text-muted font-bold uppercase text-2xs tracking-wider">
                  <th className="py-2.5 px-3.5">Timestamp (IST)</th>
                  <th className="py-2.5 px-3.5">User &amp; Role</th>
                  <th className="py-2.5 px-3.5">Company</th>
                  <th className="py-2.5 px-3.5">Action</th>
                  <th className="py-2.5 px-3.5">Target Ref</th>
                  <th className="py-2.5 px-3.5">Details</th>
                  <th className="py-2.5 px-3.5 text-center">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border font-mono text-2xs">
                {logs.map((item) => (
                  <tr key={item.log_id} className="hover:bg-surface-raised/50 transition-colors">
                    {/* Clean Formatted DD-MM-YYYY HH:mm:ss Timestamp */}
                    <td className="py-2.5 px-3.5 text-text-muted font-semibold whitespace-nowrap">
                      {formatTimestamp(item.timestamp)}
                    </td>
                    <td className="py-2.5 px-3.5 font-sans">
                      <span className="font-bold text-text">{item.username}</span>
                      <span className="text-2xs text-text-muted block">({item.role})</span>
                    </td>
                    <td className="py-2.5 px-3.5 text-text font-sans font-medium">{item.company}</td>
                    <td className="py-2.5 px-3.5">
                      <span className={`inline-block px-1.5 py-0.5 rounded text-2xs font-semibold border ${getActionBadgeColor(item.action)}`}>
                        {item.action}
                      </span>
                    </td>
                    <td className="py-2.5 px-3.5 text-primary font-bold">
                      {item.target_ref || '—'}
                    </td>
                    <td className={`py-2.5 px-3.5 font-sans text-text max-w-md cursor-pointer ${expanded[String(item.log_id)] ? 'whitespace-pre-wrap break-words' : 'truncate'}`}
                      title={expanded[String(item.log_id)] ? 'Click to shorten' : 'Click to see the full text'}
                      onClick={() => setExpanded((p) => ({ ...p, [String(item.log_id)]: !p[String(item.log_id)] }))}>
                      {(() => {
                        const ids = Array.from(new Set((item.diff_summary || '').match(/TF-ATT-[0-9A-F]{8}/g) || []));
                        return ids.length > 0 && item.company && item.company !== '-' ? (
                          <AttachmentButton count={ids.length} target={{ company: item.company, ids, title: `Files in this entry` }} />
                        ) : null;
                      })()}
                      {item.diff_summary || '—'}
                    </td>
                    <td className="py-2.5 px-3.5 text-center">
                      <span className="inline-flex items-center px-1.5 py-0.5 rounded text-2xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                        {item.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Bottom Pagination Bar: only render when totalPages > 1 */}
        {logs.length > 0 && totalPages > 1 && (
          <div className="p-3 border-t border-border bg-surface-raised flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-text-muted">
            <div>
              Showing Page <strong className="text-text">{page}</strong> of{' '}
              <strong className="text-text">{totalPages}</strong> ({total} total logs • 15 per page)
            </div>
            <div className="flex items-center gap-1.5">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="inline-flex items-center gap-1 px-2.5 py-1 bg-surface border border-border rounded-md text-xs font-bold text-text hover:bg-surface-raised transition-colors disabled:opacity-40 cursor-pointer"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                Previous
              </button>
              <button
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
                className="inline-flex items-center gap-1 px-2.5 py-1 bg-surface border border-border rounded-md text-xs font-bold text-text hover:bg-surface-raised transition-colors disabled:opacity-40 cursor-pointer"
              >
                Next
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
