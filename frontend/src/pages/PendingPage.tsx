import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { CloudOff, CloudUpload, Pencil, Trash2, X, AlertTriangle, CheckCircle2, Clock } from 'lucide-react';
import api from '../services/api';
import { useToast } from '../context/ToastContext';
import { PendingEntry } from '../types';
import { usePendingSummary, usePostPending, useRefreshPending } from '../components/Pending/usePending';
import { AttachmentButton } from '../components/Attachments/AttachmentViewer';
import { ReceiptEditModal, type ReceiptValues } from '../components/Customers/ReceiptEditModal';
import { apiError } from '../utils/customerChanges';
import { ListSearch, Pager, pageOf } from '../components/Common/Pager';

type Show = 'open' | 'posted' | 'cancelled';

const STATUS_STYLE: Record<string, string> = {
  waiting: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  posting: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
  failed: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  posted: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  cancelled: 'bg-surface-raised text-text-muted border-border',
};
const STATUS_LABEL: Record<string, string> = {
  waiting: 'Waiting for Tally',
  posting: 'Posting...',
  failed: 'Needs attention',
  posted: 'Posted',
  cancelled: 'Deleted',
};

const money = (n: number) => `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
const ddmmyyyy = (d?: string | null) => {
  if (!d) return '';
  const [date, time] = d.split(' ');
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date);
  return (m ? `${m[3]}-${m[2]}-${m[1]}` : date) + (time ? ` ${time.slice(0, 5)}` : '');
};

/** Bills and payments saved while Tally Prime was offline. */
export const PendingPage: React.FC = () => {
  const [show, setShow] = useState<Show>('open');
  const [editing, setEditing] = useState<PendingEntry | null>(null);
  const [editingReceipt, setEditingReceipt] = useState<PendingEntry | null>(null);
  const [receiptError, setReceiptError] = useState('');
  const navigate = useNavigate();
  const { data: summary } = usePendingSummary();
  const post = usePostPending();
  const refresh = useRefreshPending();
  const { success } = useToast();

  const { data: entries = [], isLoading } = useQuery<PendingEntry[]>({
    queryKey: ['pending', show],
    queryFn: async () => (await api.get<PendingEntry[]>('/pending', { params: { show } })).data,
    refetchInterval: show === 'open' ? 10000 : false,
  });

  const remove = useMutation({
    mutationFn: async (id: string) => (await api.delete(`/pending/${id}`)).data,
    onSuccess: () => {
      refresh();
      success('Deleted', 'The entry will not be posted to Tally. This is recorded in the audit log.');
    },
  });

  const [find, setFind] = useState('');
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(25);
  useEffect(() => { setPage(1); }, [find, show, size]);
  const shown = useMemo(() => {
    const q = find.trim().toLowerCase();
    return q ? entries.filter((e) => [e.vendor, e.ref, e.company, e.tag, e.created_by, e.kind].some((x) => (x || '').toLowerCase().includes(q))) : entries;
  }, [entries, find]);
  const pg = pageOf(shown, page, size);

  const online = summary?.tally_online ?? false;
  const openCount = summary?.total_open ?? 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-text flex items-center gap-2">
            <CloudUpload className="w-5 h-5 text-primary" /> Pending (saved while Tally was offline)
          </h2>
          <p className="text-xs text-text-muted mt-1 max-w-3xl">
            Bills and payments saved while Tally Prime could not be reached. They are posted in this order: bills
            first, then payments, oldest first. Each one carries a tag (e.g. <span className="font-mono">TF-1A2B3C4D</span>)
            in its Tally narration, so it is never posted twice.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold ${
              online ? 'border-emerald-500/30 text-emerald-300 bg-emerald-500/10' : 'border-rose-500/30 text-rose-300 bg-rose-500/10'
            }`}
          >
            {online ? <CheckCircle2 className="w-3.5 h-3.5" /> : <CloudOff className="w-3.5 h-3.5" />}
            {online ? 'Tally Prime online' : 'Tally Prime offline'}
          </span>
          <button
            type="button"
            onClick={() => post.mutate(undefined)}
            disabled={!online || openCount === 0 || post.isPending}
            title={online ? 'Post every waiting entry to Tally now' : 'Tally Prime is offline'}
            className="px-4 py-2 rounded-lg bg-primary text-white text-xs font-bold hover:bg-primary-hover disabled:opacity-40"
          >
            {post.isPending ? 'Posting...' : `Post all to Tally${openCount ? ` (${openCount})` : ''}`}
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex gap-1.5 text-xs font-semibold" role="tablist">
        {(['open', 'posted', 'cancelled'] as Show[]).map((s) => (
          <button
            key={s}
            type="button"
            role="tab"
            aria-selected={show === s}
            onClick={() => setShow(s)}
            className={`px-3 py-1.5 rounded-lg border ${
              show === s ? 'bg-primary/10 text-primary border-primary/30' : 'border-border text-text-muted hover:text-text'
            }`}
          >
            {s === 'open' ? `Waiting${openCount ? ` (${openCount})` : ''}` : s === 'posted' ? 'Posted' : 'Deleted'}
          </button>
        ))}
      </div>
      {entries.length > 8 && <ListSearch value={find} onChange={setFind} placeholder="Search supplier, bill no. or tag..." label="Search pending entries" />}
      </div>

      <div className="bg-surface border border-border rounded-xl overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="bg-surface-raised text-text-muted text-2xs uppercase tracking-wider">
            <tr>
              <th className="text-left px-3 py-2">#</th>
              <th className="text-left px-3 py-2">Type</th>
              <th className="text-left px-3 py-2">Company</th>
              <th className="text-left px-3 py-2">Supplier / customer</th>
              <th className="text-left px-3 py-2">Bill / invoice no.</th>
              <th className="text-left px-3 py-2">Date</th>
              <th className="text-right px-3 py-2">Amount</th>
              <th className="text-left px-3 py-2">Saved by</th>
              <th className="text-left px-3 py-2">Status</th>
              <th className="text-right px-3 py-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {isLoading && (
              <tr>
                <td colSpan={10} className="px-3 py-6 text-center text-text-muted">Loading...</td>
              </tr>
            )}
            {!isLoading && shown.length === 0 && (
              <tr>
                <td colSpan={10} className="px-3 py-8 text-center text-text-muted">
                  {find ? 'Nothing matches your search.' : show === 'open' ? 'Nothing waiting. Everything is in Tally.' : 'No entries.'}
                </td>
              </tr>
            )}
            {pg.rows.map((e, i) => {
              const editable = e.status === 'waiting' || e.status === 'failed';
              return (
                <tr key={e.id} className="border-t border-border align-top">
                  <td className="px-3 py-2 text-text-muted">{pg.from + i}</td>
                  <td className="px-3 py-2 font-semibold">
                    {e.kind === 'bill' ? 'Bill' : e.kind === 'invoice' ? 'Invoice' : e.kind === 'receipt' ? `Receipt (${e.payment_mode})` : `Payment (${e.payment_mode})`}
                    <div className="font-mono text-3xs text-text-muted">{e.tag}</div>
                  </td>
                  <td className="px-3 py-2">{e.company}</td>
                  <td className="px-3 py-2">{e.vendor}</td>
                  <td className="px-3 py-2 font-mono">
                    {e.ref || 'On Account'}
                    <AttachmentButton
                      count={(e.payload.attachment_ids || []).length}
                      target={{ company: e.company, ids: e.payload.attachment_ids || [], title: `Files for ${e.tag}` }}
                    />
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{ddmmyyyy(e.date)}</td>
                  <td className="px-3 py-2 text-right font-bold whitespace-nowrap">{money(e.amount)}</td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    {e.created_by}
                    <div className="text-3xs text-text-muted">{ddmmyyyy(e.created_at)}</div>
                  </td>
                  <td className="px-3 py-2 max-w-xs">
                    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-2xs font-bold ${STATUS_STYLE[e.status]}`}>
                      {e.status === 'failed' ? <AlertTriangle className="w-3 h-3" /> : e.status === 'posted' ? <CheckCircle2 className="w-3 h-3" /> : <Clock className="w-3 h-3" />}
                      {STATUS_LABEL[e.status]}
                    </span>
                    {e.error && <div className="text-2xs text-rose-300 mt-1">{e.error}</div>}
                    {e.status === 'posted' && (
                      <div className="text-2xs text-text-muted mt-1">
                        {ddmmyyyy(e.posted_at)} by {e.posted_by}
                        {e.result_message ? ` · ${e.result_message}` : ''}
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    {editable && (
                      <div className="flex justify-end gap-1">
                        <button
                          type="button"
                          onClick={() => post.mutate([e.id])}
                          disabled={!online || post.isPending}
                          className="px-2 py-1 rounded bg-primary/15 text-primary font-semibold hover:bg-primary/25 disabled:opacity-40"
                          title={online ? 'Post this entry now' : 'Tally Prime is offline'}
                        >
                          Post
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (e.kind === 'invoice') navigate(`/add-invoice?pending=${encodeURIComponent(e.id)}&company=${encodeURIComponent(e.company)}`);
                            else if (e.kind === 'receipt') { setReceiptError(''); setEditingReceipt(e); }
                            else setEditing(e);
                          }}
                          className="p-1.5 rounded text-text-muted hover:text-text hover:bg-surface-raised"
                          title="Edit before posting"
                          aria-label="Edit"
                        >
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (window.confirm(`Delete this ${e.kind} (${e.vendor}, ${money(e.amount)})? It will not be posted to Tally.`)) {
                              remove.mutate(e.id);
                            }
                          }}
                          className="p-1.5 rounded text-rose-400 hover:bg-rose-500/10"
                          title="Delete (never post)"
                          aria-label="Delete"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <Pager total={shown.length} page={pg.page} size={size} onPage={setPage} onSize={setSize} noun="entries" />
      </div>

      {editing && <EditPendingModal entry={editing} onClose={() => setEditing(null)} onSaved={refresh} />}
      {editingReceipt && (
        <ReceiptEditModal
          title={`Edit waiting receipt ${editingReceipt.tag}`} company={editingReceipt.company} customer={editingReceipt.vendor}
          against={editingReceipt.payload.invoice_ref || ''} error={receiptError}
          initial={{ amount: String(editingReceipt.payload.amount ?? ''), receipt_date: editingReceipt.payload.receipt_date || '',
            receipt_mode: editingReceipt.payload.receipt_mode || 'UPI', bank_account: editingReceipt.payload.bank_account || '', instrument_ref: editingReceipt.payload.instrument_ref || '' }}
          onClose={() => setEditingReceipt(null)}
          onSubmit={async (v: ReceiptValues) => {
            try {
              await api.put(`/pending/${editingReceipt.id}`, {
                amount: parseFloat(v.amount), receipt_date: v.receipt_date, receipt_mode: v.receipt_mode,
                bank_account: v.receipt_mode === 'Cash' ? null : v.bank_account || null, instrument_ref: v.receipt_mode === 'Cash' ? null : v.instrument_ref || null,
              });
              refresh();
              success('Saved', 'The receipt will be posted with these details.');
              setEditingReceipt(null);
            } catch (err) { setReceiptError(apiError(err, 'The receipt could not be saved.')); }
          }}
        />
      )}
    </div>
  );
};

/** Edit a waiting entry. The server re-checks it exactly like Add Bill / Pay Bill. */
const EditPendingModal: React.FC<{ entry: PendingEntry; onClose: () => void; onSaved: () => void }> = ({
  entry,
  onClose,
  onSaved,
}) => {
  const { success } = useToast();
  const [form, setForm] = useState<Record<string, any>>({ ...entry.payload });
  const set = (k: string, v: any) => setForm((f) => ({ ...f, [k]: v }));

  const save = useMutation({
    mutationFn: async () =>
      (await api.put(`/pending/${entry.id}`, { ...form, amount: parseFloat(String(form.amount)) })).data,
    onSuccess: () => {
      onSaved();
      success('Saved', 'The entry will be posted with these details.');
      onClose();
    },
  });

  const isBill = entry.kind === 'bill';
  const fields: { key: string; label: string; type?: string }[] = isBill
    ? [
        { key: 'vendor', label: 'Supplier' },
        { key: 'ref', label: 'Bill no.' },
        { key: 'date', label: 'Bill date', type: 'date' },
        { key: 'item', label: 'Item / expense' },
        { key: 'amount', label: 'Amount (₹)', type: 'number' },
      ]
    : [
        { key: 'vendor', label: 'Pay to (supplier)' },
        { key: 'ref', label: 'Bill no. (or On Account)' },
        { key: 'payment_date', label: 'Payment date', type: 'date' },
        { key: 'amount', label: 'Amount (₹)', type: 'number' },
        ...(form.payment_mode !== 'Cash'
          ? [
              { key: 'bank_account', label: 'Pay from (bank)' },
              { key: 'instrument_ref', label: 'Reference / UTR / cheque no.' },
            ]
          : []),
      ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true">
      <form
        onSubmit={(ev) => {
          ev.preventDefault();
          save.mutate();
        }}
        className="w-full max-w-md bg-surface border border-border rounded-lg shadow-xl"
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-border">
          <h3 className="font-bold text-sm text-text">
            Edit waiting {isBill ? 'bill' : 'payment'} <span className="font-mono text-text-muted">{entry.tag}</span>
          </h3>
          <button type="button" data-dialog-close onClick={onClose} className="p-1 text-text-muted hover:text-text" aria-label="Close">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-4 space-y-3">
          <div className="text-2xs text-text-muted">
            Company: <strong className="text-text">{entry.company}</strong>
            {!isBill && (
              <>
                {' '}· Method: <strong className="text-text">{form.payment_mode}</strong>
              </>
            )}
          </div>
          {fields.map((f) => (
            <label key={f.key} className="block">
              <span className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">{f.label}</span>
              <input
                type={f.type || 'text'}
                step={f.type === 'number' ? '0.01' : undefined}
                value={form[f.key] ?? ''}
                onChange={(ev) => set(f.key, ev.target.value)}
                className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary"
              />
            </label>
          ))}
        </div>
        <div className="px-4 py-3 border-t border-border flex justify-end gap-2">
          <button type="button" onClick={onClose} className="px-3 py-1.5 text-xs rounded border border-border text-text-muted hover:text-text">
            Cancel
          </button>
          <button type="submit" disabled={save.isPending} className="px-3 py-1.5 text-xs font-bold rounded bg-primary text-white hover:bg-primary-hover disabled:opacity-50">
            {save.isPending ? 'Saving...' : 'Save changes'}
          </button>
        </div>
      </form>
    </div>
  );
};
