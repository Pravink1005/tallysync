import React from 'react';
import { useTallyOnline } from './useCompanies';

/** The <option>s of a company drop-down. While Tally is offline the names are the last ones seen, and say so. */
export const CompanyOptions: React.FC<{ companies: string[] }> = ({ companies }) => {
  const online = useTallyOnline();
  return (
    <>
      {companies.map((c) => <option key={c} value={c}>{online === false ? `${c} (last known, Tally offline)` : c}</option>)}
    </>
  );
};
