import React from 'react';

/** "Tally Vch No.: Payment 12". Where the voucher's files are kept is shown in Settings (Where your data is saved). */
export const VoucherInfo: React.FC<{ vchType?: string | null; vchNo?: string | null; tallyId?: string | null }> = ({
  vchType,
  vchNo,
  tallyId,
}) => {
  if (!tallyId) return null;
  return (
    <div className="flex justify-between text-xs">
      <span className="text-text-muted">Tally Vch No.:</span>
      <span className="font-mono font-bold text-primary">
        {vchNo ? `${vchType || ''} ${vchNo}`.trim() : 'not read yet (Settings > Refresh Vch numbers)'}
      </span>
    </div>
  );
};
