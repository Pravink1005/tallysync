import React, { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, RefreshCw, X } from 'lucide-react';
import { refreshCompanies, useCompanies, useTallyOnline } from '../Common/useCompanies';

/**
 * Under the menu: says so when the company you were working in is closed in Tally (and which one TallyFlow moved to),
 * or when no company is open at all. Shown only while Tally answers; offline has its own notices and the Launch button.
 */
export const CompanyNotice: React.FC = () => {
  const qc = useQueryClient();
  const online = useTallyOnline();
  const { companies, company } = useCompanies();
  const lastOpen = useRef('');
  const [closed, setClosed] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!online || companies.length === 0) return;
    if (closed && companies.includes(closed)) setClosed('');
    if (lastOpen.current && !companies.includes(lastOpen.current)) setClosed(lastOpen.current);
    if (company && companies.includes(company)) lastOpen.current = company;
  }, [companies, company, online]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!online) return null;
  const none = companies.length === 0;
  if (!none && !closed) return null;
  const refresh = async () => { setBusy(true); try { await refreshCompanies(qc); } finally { setBusy(false); } };
  return (
    <div className="flex items-center gap-3 px-4 py-2 border-b border-rose-500/30 bg-rose-500/10 text-xs text-text" role="alert" data-testid="company-notice">
      <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
      <span className="flex-1">
        {none
          ? <><b>No company is open in Tally Prime.</b> Open your company in Tally, then press Refresh.</>
          : <><b>"{closed}" is closed in Tally.</b> {company && company !== closed ? <>TallyFlow moved to <b>"{company}"</b>. Check the company before you post anything.</> : <>Open it in Tally again, or choose another company.</>}</>}
      </span>
      <button type="button" onClick={refresh} disabled={busy} className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-border bg-surface text-text font-semibold hover:bg-surface-raised disabled:opacity-50">
        <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} /> Refresh
      </button>
      {closed && <button type="button" onClick={() => setClosed('')} aria-label="Dismiss" className="text-text-muted hover:text-text"><X className="w-4 h-4" /></button>}
    </div>
  );
};
