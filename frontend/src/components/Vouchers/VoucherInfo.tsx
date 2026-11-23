import React from 'react';
import { FolderOpen } from 'lucide-react';
import api from '../../services/api';

/** "Tally Vch No.: Payment 12" + "Open folder" (the voucher's folder on this PC). */
export const VoucherInfo: React.FC<{ vchType?: string | null; vchNo?: string | null; tallyId?: string | null; folder?: string | null }> = ({
  vchType,
  vchNo,
  tallyId,
  folder,
}) => {
  if (!tallyId) return null;
  return (
    <div className="space-y-1.5">
      <div className="flex justify-between text-xs">
        <span className="text-text-muted">Tally Vch No.:</span>
        <span className="font-mono font-bold text-primary">
          {vchNo ? `${vchType || ''} ${vchNo}`.trim() : 'not read yet (Settings > Refresh Vch numbers)'}
        </span>
      </div>
      {folder && (
        <div className="flex items-center justify-between gap-2 text-2xs">
          <span className="text-text-muted truncate" title={folder}>{folder}</span>
          <button
            type="button"
            onClick={() => api.post(`/vouchers/${tallyId}/open`).catch(() => undefined)}
            className="shrink-0 inline-flex items-center gap-1 px-2 py-1 rounded border border-border text-text hover:bg-surface-raised"
          >
            <FolderOpen className="w-3.5 h-3.5" /> Open folder
          </button>
        </div>
      )}
    </div>
  );
};
