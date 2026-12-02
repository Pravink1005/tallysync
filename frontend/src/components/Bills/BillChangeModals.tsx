import React, { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { AlertTriangle, Edit2, X } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';
import type { BillItem } from '../../types';
import { calculateDaysElapsed, formatINR, toInputDateFormat } from '../../utils/formatters';

interface Props {
  bill: BillItem;
  /** The company the bill is in. */
  company: string;
  onClose: () => void;
  /** Called after Tally accepted the change (refresh the lists). */
  onDone: () => void;
}

/** Edit an unpaid supplier bill in Tally (the invoice number stays). */
export const BillEditModal: React.FC<Props> = ({ bill, company, onClose, onDone }) => {
  const { success } = useToast();
  const [editVendor, setEditVendor] = useState(bill.vendor);
  const [editItem, setEditItem] = useState(bill.item || '');
  const [editGroup, setEditGroup] = useState(bill.group || 'Fixed Assets');
  // Bills with TDS: Tally holds the amount payable after TDS; the form works on the invoice total
  const [editAmount, setEditAmount] = useState((bill.gross_amount ?? bill.amount).toString());
  const [editGst, setEditGst] = useState(bill.gst_amount != null ? String(bill.gst_amount) : '');
  const [editDate, setEditDate] = useState(toInputDateFormat(bill.date) || new Date().toISOString().slice(0, 10));
  const several = (bill.lines?.length ?? 0) > 1;   // its lines stay; date and supplier can be changed
  const mutation = useMutation({
    mutationFn: async () => api.put(`/bills/${encodeURIComponent(bill.ref)}`, {
      company: bill.company || company, vendor: editVendor.trim(), original_vendor: bill.vendor, item: editItem.trim(), group: editGroup.trim() || 'Fixed Assets',
      amount: parseFloat(editAmount), date: editDate, ...(bill.tds_outcome ? { gst_amount: parseFloat(editGst) || 0 } : {}),
    }),
    onSuccess: () => { success('Bill Updated', `Bill #${bill.ref} updated in Tally Prime.`); onDone(); },
  });
  return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-surface border border-border rounded-lg shadow-2xl max-w-md w-full p-5 space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center justify-between pb-2 border-b border-border">
              <div className="flex items-center gap-2 text-primary">
                <Edit2 className="w-4 h-4" />
                <h3 className="font-bold text-sm text-text">Edit Unpaid Bill #{bill.ref}</h3>
              </div>
              <button onClick={onClose} className="text-text-muted hover:text-text cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                mutation.mutate();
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
                  value={bill.ref}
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

              {several && (
                <div className="rounded border border-border bg-surface-raised p-2.5 text-xs space-y-1" data-testid="edit-bill-lines">
                  <div className="text-2xs uppercase tracking-wider text-text-muted font-bold">{bill.lines!.length} lines (they stay as they are)</div>
                  {bill.lines!.map((l, i) => (
                    <div key={i} className="flex justify-between gap-2"><span className="truncate">{l.item} <span className="text-text-muted">· {l.group}{l.gst_rate ? ` · GST ${l.gst_rate}%` : ''}</span></span>
                      <span className="font-mono">{formatINR(l.amount)}</span></div>))}
                  <div className="text-2xs text-text-muted pt-1">To change the lines or the amount, delete this bill and enter it again.</div>
                </div>
              )}
              {!several && <div>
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
              </div>}

              {!several && <div>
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
              </div>}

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
                    disabled={several}
                    aria-label="Bill amount"
                    value={editAmount}
                    onChange={(e) => setEditAmount(e.target.value)}
                    className="w-full bg-background border border-border text-text text-xs font-mono font-bold rounded px-3 py-1.5 focus:outline-none focus:border-primary"
                  />
                  {bill.tds_outcome && !several && (
                    <div className="mt-1.5 space-y-1.5" data-testid="edit-tds-note">
                      <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold">GST included (₹)
                        <input type="number" step="0.01" min="0" value={editGst} onChange={(e) => setEditGst(e.target.value)} aria-label="GST included"
                          className="mt-1 w-full bg-background border border-border text-text text-xs font-mono font-bold rounded px-3 py-1.5 focus:outline-none focus:border-primary" />
                      </label>
                      <span className="text-2xs text-text-muted block">
                        This is the bill total. TDS ({bill.tds_section}) is worked out again on the new amount.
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
                  onClick={onClose}
                  className="px-3 py-1.5 text-xs text-text-muted rounded border border-border hover:bg-surface-raised cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={mutation.isPending}
                  className="px-4 py-1.5 text-xs font-bold text-white bg-primary hover:bg-primary-hover rounded shadow disabled:opacity-50 cursor-pointer"
                >
                  {mutation.isPending ? 'Updating...' : 'Save Changes'}
                </button>
              </div>
            </form>
          </div>
        </div>
  );
};

/** Delete an unpaid supplier bill from Tally (asks for a reason that goes in the audit log). */
export const BillDeleteModal: React.FC<Props> = ({ bill, company, onClose, onDone }) => {
  const { success } = useToast();
  const [deleteReason, setDeleteReason] = useState('Incorrect voucher entry');
  const mutation = useMutation({
    mutationFn: async () => api.delete(`/bills/${encodeURIComponent(bill.ref)}`, { data: { company: bill.company || company, vendor: bill.vendor, reason: deleteReason.trim() } }),
    onSuccess: () => { success('Bill Deleted', `Bill #${bill.ref} permanently deleted from Tally Prime.`); onDone(); },
  });
  return (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-surface border border-border rounded-lg shadow-2xl max-w-md w-full p-5 space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center gap-2 text-error pb-2 border-b border-border">
              <AlertTriangle className="w-5 h-5 shrink-0" />
              <h3 className="font-bold text-sm text-text">Permanently Delete Bill?</h3>
            </div>

            <p className="text-xs text-text leading-relaxed">
              Are you sure you want to delete <strong>Bill #{bill.ref}</strong> for{' '}
              <strong>{bill.vendor}</strong> (
              <strong className="text-error">{formatINR(bill.amount)}</strong>) from Tally Prime?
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
                onClick={onClose}
                className="px-3 py-1.5 text-xs text-text-muted rounded border border-border hover:bg-surface-raised cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={mutation.isPending}
                onClick={() => mutation.mutate()}
                className="px-4 py-1.5 text-xs font-bold text-white bg-error hover:bg-error/90 rounded shadow disabled:opacity-50 cursor-pointer"
              >
                {mutation.isPending ? 'Deleting...' : 'Delete from Tally'}
              </button>
            </div>
          </div>
        </div>
  );
};
