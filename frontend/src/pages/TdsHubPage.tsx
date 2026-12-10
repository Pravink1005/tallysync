import React from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useCompanies } from '../components/Common/useCompanies';
import { TdsReportPage } from './TdsReportPage';
import { SupplierTaxPage } from './SupplierTaxPage';
import { TdsReturnPage } from './TdsReturnPage';
import { CompanyOptions } from '../components/Common/CompanyOptions';

/** TDS in one place: the register and report, the quarterly return, and the suppliers' PAN details. */
export const TdsHubPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const { companies, company, setCompany } = useCompanies();
  const [sp, setSp] = useSearchParams();
  const canRegister = hasPermission('reports');
  const canPan = hasPermission('all_suppliers');
  const want = sp.get('tab');
  const tab: 'register' | 'return' | 'pan' = want === 'pan' ? (canPan ? 'pan' : 'register') : want === 'return' && canRegister ? 'return' : canRegister ? 'register' : 'pan';
  const tabs = ([['register', 'Register and report', canRegister], ['return', 'Quarterly return', canRegister], ['pan', 'Supplier PAN', canPan]] as const).filter(([, , ok]) => ok);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="TDS">
          {tabs.length > 1 && tabs.map(([k, text]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setSp(k === 'register' ? {} : { tab: k })}
              className={`px-4 py-2 rounded-lg text-xs font-bold border ${tab === k ? 'bg-primary/10 text-primary border-primary/40' : 'border-border text-text-muted hover:text-text hover:bg-surface-raised'}`}>
              {text}
            </button>
          ))}
        </div>
        <select value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company"
          className="bg-surface border border-border rounded-lg px-3 py-1.5 text-xs font-bold text-text focus:outline-none focus:border-primary">
          {companies.length === 0 && <option value="">No company open in Tally</option>}
          <CompanyOptions companies={companies} />
        </select>
      </div>
      {tab === 'register' ? <TdsReportPage /> : tab === 'return' ? <TdsReturnPage /> : <SupplierTaxPage />}
    </div>
  );
};
