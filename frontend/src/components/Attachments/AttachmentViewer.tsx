import React, { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, FileText, Paperclip, Plus, RefreshCw, X } from 'lucide-react';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { ACCEPT, AttachmentInfo, checkFile, fileUrl, formatSize, uploadFiles, useRefreshAttachments } from './attachments';

type Target =
  | { company: string; ref: string; kind: 'bill' | 'payment' | 'journal'; vendor?: string; title: string }
  | { company: string; ids: string[]; title: string };

/** 📎 button: shows the number of files; opens the viewer. */
export const AttachmentButton: React.FC<{ count: number; target: Target; allowAdd?: boolean }> = ({ count, target, allowAdd }) => {
  const [open, setOpen] = useState(false);
  if (!count && !allowAdd) return null;
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        title={count ? `${count} attached file${count > 1 ? 's' : ''}` : 'Attach a file'}
        className={`inline-flex items-center gap-0.5 p-1 rounded hover:bg-surface-raised ${count ? 'text-primary' : 'text-text-muted/60 hover:text-text'}`}
      >
        <Paperclip className="w-3.5 h-3.5" />
        {count > 0 && <span className="text-3xs font-bold">{count}</span>}
      </button>
      {open && <AttachmentViewer target={target} allowAdd={allowAdd} onClose={() => setOpen(false)} />}
    </>
  );
};

export const AttachmentViewer: React.FC<{ target: Target; allowAdd?: boolean; onClose: () => void }> = ({
  target,
  allowAdd,
  onClose,
}) => {
  const { hasPermission } = useAuth();
  const { success } = useToast();
  const refresh = useRefreshAttachments();
  const canChange = !!allowAdd && (hasPermission('add_bill') || hasPermission('pay_bill') || hasPermission('journal'));
  const byRef = 'ref' in target;

  const { data: files = [], refetch, isLoading } = useQuery<AttachmentInfo[]>({
    queryKey: ['attachment-list', target.company, byRef ? target.ref : target.ids.join(',')],
    queryFn: async () => {
      if (byRef) {
        return (await api.get<AttachmentInfo[]>('/attachments', {
          params: { company: target.company, ref: target.ref, kind: target.kind },
        })).data;
      }
      return target.ids.map((id) => ({ id, name: id, mime: '', size: 0 } as AttachmentInfo));
    },
  });
  const [current, setCurrent] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ id: string; url: string; mime: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const addInput = useRef<HTMLInputElement>(null);
  const replaceInput = useRef<HTMLInputElement>(null);

  const activeId = current && files.some((f) => f.id === current) ? current : files[0]?.id || null;

  useEffect(() => {
    let url: string | null = null;
    let active = true;
    if (!activeId) return;
    fileUrl(activeId)
      .then((p) => {
        url = p.url;
        if (active) setPreview({ id: activeId, ...p });
      })
      .catch(() => {
        if (active) setPreview(null);
      });
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [activeId]);

  const cur = files.find((f) => f.id === activeId);
  const visiblePreview = preview && preview.id === activeId ? preview : null;

  const download = async () => {
    if (!activeId) return;
    const res = await api.get(`/attachments/${activeId}/file`, { params: { download: true }, responseType: 'blob' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(res.data);
    a.download = cur?.name && cur.name !== cur.id ? cur.name : `${activeId}`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const pick = async (list: FileList | null, mode: 'add' | 'replace') => {
    if (!list || !list.length || !byRef) return;
    const chosen = Array.from(list);
    const problem = chosen.map(checkFile).find(Boolean);
    if (problem) {
      window.alert(problem);
      return;
    }
    setBusy(true);
    try {
      const ids = await uploadFiles(target.company, mode === 'replace' ? chosen.slice(0, 1) : chosen);
      if (mode === 'replace' && activeId) {
        await api.post(`/attachments/${activeId}/replace`, { new_id: ids[0] });
        setCurrent(ids[0]);
        success('File replaced', 'The previous version is kept.');
      } else {
        await api.post('/attachments/link', {
          company: target.company, kind: target.kind, ref: target.ref, vendor: target.vendor || '', ids,
        });
        setCurrent(ids[0]);
        success('File attached', `${ids.length} file${ids.length > 1 ? 's' : ''} added.`);
      }
      await refetch();
      refresh();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/70 p-4" role="dialog" aria-modal="true" aria-label="Attached files">
      <div className="w-full max-w-5xl h-[85vh] bg-surface border border-border rounded-xl shadow-2xl flex flex-col overflow-hidden">
        <div className="flex items-center justify-between px-4 py-2.5 border-b border-border">
          <div className="font-bold text-sm text-text flex items-center gap-2">
            <Paperclip className="w-4 h-4 text-primary" /> {target.title}
          </div>
          <div className="flex items-center gap-1.5">
            {canChange && byRef && (
              <>
                <button type="button" disabled={busy} onClick={() => addInput.current?.click()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded border border-border hover:bg-surface-raised disabled:opacity-50">
                  <Plus className="w-3.5 h-3.5" /> Add file
                </button>
                {activeId && (
                  <button type="button" disabled={busy} onClick={() => replaceInput.current?.click()}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded border border-border hover:bg-surface-raised disabled:opacity-50">
                    <RefreshCw className="w-3.5 h-3.5" /> Replace
                  </button>
                )}
              </>
            )}
            {activeId && (
              <button type="button" onClick={download}
                className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded bg-primary text-white hover:bg-primary-hover">
                <Download className="w-3.5 h-3.5" /> Download
              </button>
            )}
            <button type="button" data-dialog-close onClick={onClose} aria-label="Close" className="p-1 text-text-muted hover:text-text">
              <X className="w-4 h-4" />
            </button>
          </div>
          <input ref={addInput} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => { pick(e.target.files, 'add'); e.target.value = ''; }} />
          <input ref={replaceInput} type="file" accept={ACCEPT} className="hidden" onChange={(e) => { pick(e.target.files, 'replace'); e.target.value = ''; }} />
        </div>
        <div className="flex flex-1 min-h-0">
          <ul className="w-56 shrink-0 border-r border-border overflow-y-auto p-2 space-y-1">
            {isLoading && <li className="text-xs text-text-muted p-2">Loading...</li>}
            {!isLoading && files.length === 0 && (
              <li className="text-xs text-text-muted p-2">No files attached yet.{canChange ? ' Use "Add file".' : ''}</li>
            )}
            {files.map((f) => (
              <li key={f.id}>
                <button type="button" onClick={() => setCurrent(f.id)}
                  className={`w-full text-left px-2 py-1.5 rounded text-xs ${activeId === f.id ? 'bg-primary/15 text-primary' : 'text-text hover:bg-surface-raised'}`}>
                  <div className="truncate font-semibold">{f.name}</div>
                  <div className="text-3xs text-text-muted font-mono">
                    {f.id}{f.size ? ` · ${formatSize(f.size)}` : ''}
                  </div>
                  {f.uploaded_by && <div className="text-3xs text-text-muted">{f.uploaded_by} · {f.uploaded_at}</div>}
                </button>
              </li>
            ))}
          </ul>
          <div className="flex-1 min-w-0 bg-background flex items-center justify-center">
            {!activeId ? null : !visiblePreview ? (
              <div className="text-xs text-text-muted">Opening...</div>
            ) : visiblePreview.mime === 'application/pdf' ? (
              <iframe title="PDF" src={visiblePreview.url} className="w-full h-full border-0" />
            ) : visiblePreview.mime.startsWith('image/') ? (
              <img src={visiblePreview.url} alt={cur?.name || activeId} className="max-w-full max-h-full object-contain" />
            ) : (
              <div className="text-xs text-text-muted flex items-center gap-2"><FileText className="w-4 h-4" /> Use Download to open this file.</div>
            )}
          </div>
        </div>
        {cur?.sha256 && (
          <div className="px-4 py-1.5 border-t border-border text-3xs text-text-muted font-mono truncate" title="Fingerprint: proves the file was not changed">
            SHA-256 {cur.sha256}
          </div>
        )}
      </div>
    </div>
  );
};
