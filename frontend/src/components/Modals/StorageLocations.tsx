import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronDown, ChevronRight, FolderOpen, HardDrive } from 'lucide-react';
import api from '../../services/api';

interface Location {
  key: string;
  label: string;
  path: string;
  what: string;
  exists: boolean;
  files: number;
  bytes: number;
}

const size = (b: number) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.ceil(b / 1024)} KB`);

/** Settings (administrators): every folder TallyFlow saves to on this PC, with its size and an Open button. */
export const StorageLocations: React.FC<{ defaultOpen?: boolean; hideToggle?: boolean }> = ({ defaultOpen = false, hideToggle = false }) => {
  const [open, setOpen] = useState(defaultOpen);
  const { data } = useQuery<{ root: string; items: Location[]; can_open: boolean }>({
    queryKey: ['settings-storage'],
    queryFn: async () => (await api.get('/settings/storage')).data,
    enabled: open,
    staleTime: 0,
  });
  const openFolder = (key: string) => api.post('/settings/storage/open', { key }).catch(() => undefined);

  return (
    <div className={hideToggle ? '' : 'pt-1 border-t border-border'}>
      {!hideToggle && <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="w-full flex items-center justify-between gap-2 py-1 text-xs font-semibold text-text"
      >
        <span className="flex items-center gap-1.5">
          <HardDrive className="w-3.5 h-3.5 text-primary" /> Where your data is saved
        </span>
        {open ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
      </button>}
      {open && (
        <div className="mt-1 space-y-2">
          {!data && <div className="text-2xs text-text-muted">Loading...</div>}
          {data && (
            <>
              <div className="flex items-center justify-between gap-2 text-2xs">
                <span className="font-mono text-text break-all">{data.root}</span>
                {data.can_open && (
                  <button type="button" onClick={() => openFolder('root')}
                    className="shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border hover:bg-surface">
                    <FolderOpen className="w-3 h-3" /> Open
                  </button>
                )}
              </div>
              <ul className="space-y-1.5">
                {data.items.map((it) => (
                  <li key={it.key} className="p-2 rounded border border-border bg-surface text-2xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-text">{it.label}</span>
                      <span className="flex items-center gap-2 shrink-0">
                        <span className="text-text-muted">{it.exists ? `${it.files} files, ${size(it.bytes)}` : 'empty'}</span>
                        {data.can_open && (
                          <button type="button" onClick={() => openFolder(it.key)} title={`Open ${it.path}`}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border hover:bg-surface-raised">
                            <FolderOpen className="w-3 h-3" /> Open
                          </button>
                        )}
                      </span>
                    </div>
                    <div className="text-text-muted mt-0.5">{it.what}</div>
                    <div className="font-mono text-text-muted mt-0.5 break-all">{it.path}</div>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </div>
  );
};
