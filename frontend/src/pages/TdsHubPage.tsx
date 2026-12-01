import React from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { TdsReportPage } from './TdsReportPage';
import { SupplierTaxPage } from './SupplierTaxPage';

/** TDS in one place: the register and report, and the suppliers' PAN details (two tabs). */
export const TdsHubPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const [sp, setSp] = useSearchParams();
  const canRegister = hasPermission('reports');
  const canPan = hasPermission('all_suppliers');
  const tab: 'register' | 'pan' = sp.get('tab') === 'pan' ? (canPan ? 'pan' : 'register') : canRegister ? 'register' : 'pan';
  const tabs = ([['register', 'Register and report', canRegister], ['pan', 'Supplier PAN', canPan]] as const).filter(([, , ok]) => ok);

  return (
    <div className="space-y-3">
      {tabs.length > 1 && (
        <div className="flex gap-1.5 border-b border-border pb-2" role="tablist" aria-label="TDS">
          {tabs.map(([k, text]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setSp(k === 'register' ? {} : { tab: k })}
              className={`px-4 py-2 rounded-lg text-xs font-bold border ${tab === k ? 'bg-primary/10 text-primary border-primary/40' : 'border-border text-text-muted hover:text-text hover:bg-surface-raised'}`}>
              {text}
            </button>
          ))}
        </div>
      )}
      {tab === 'register' ? <TdsReportPage /> : <SupplierTaxPage />}
    </div>
  );
};
