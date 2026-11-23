import React from 'react';
import { AttachmentButton } from './AttachmentViewer';
import { useCompanyAttachments } from './attachments';

/** 📎 for one bill (or payment) row; one request per company, shared by all rows. */
export const BillAttachments: React.FC<{
  company: string;
  billRef: string;
  kind?: 'bill' | 'payment';
  vendor?: string;
  allowAdd?: boolean;
}> = ({ company, billRef, kind = 'bill', vendor, allowAdd }) => {
  const { data } = useCompanyAttachments(company);
  const files = (data?.[(billRef || '').trim().toLowerCase()] || []).filter((a) => a.kind === kind);
  return (
    <AttachmentButton
      count={files.length}
      allowAdd={allowAdd}
      target={{ company, ref: billRef, kind, vendor, title: `Files for ${kind === 'bill' ? 'bill' : 'payment'} #${billRef}` }}
    />
  );
};
