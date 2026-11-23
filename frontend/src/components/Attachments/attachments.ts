import { useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../../services/api';

export interface AttachmentInfo {
  id: string;
  company: string;
  kind: 'bill' | 'payment' | null;
  ref: string | null;
  vendor: string | null;
  name: string;
  mime: string;
  size: number;
  sha256: string;
  status: 'unlinked' | 'active' | 'replaced' | 'bill_deleted';
  replaces?: string | null;
  uploaded_by: string;
  uploaded_at?: string | null;
}

export const MAX_FILE_BYTES = 10 * 1024 * 1024;
export const ACCEPT = '.pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png';

export const formatSize = (bytes: number) =>
  bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

/** Client-side check before uploading (the server checks again, by file content). */
export function checkFile(f: File): string | null {
  const okType = /\.(pdf|jpe?g|png)$/i.test(f.name) || ['application/pdf', 'image/jpeg', 'image/png'].includes(f.type);
  if (!okType) return `"${f.name}" is not a JPG, PNG or PDF file.`;
  if (f.size > MAX_FILE_BYTES) return `"${f.name}" is ${formatSize(f.size)}. The limit is 10 MB per file.`;
  return null;
}

/** Upload files one by one; returns their attachment ids (in order). */
export async function uploadFiles(company: string, files: File[]): Promise<string[]> {
  const ids: string[] = [];
  for (const f of files) {
    const form = new FormData();
    form.append('company', company);
    form.append('file', f);
    // Must not stay application/json (the api default), or axios turns the form into JSON;
    // with multipart/form-data axios lets the browser add the boundary.
    const res = await api.post<AttachmentInfo>('/attachments', form, {
      timeout: 120000,
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    ids.push(res.data.id);
  }
  return ids;
}

/** All current attachments of a company, grouped by bill/payment reference (lower-case). */
export function useCompanyAttachments(company: string | undefined | null) {
  return useQuery<Record<string, AttachmentInfo[]>>({
    queryKey: ['attachments', company],
    enabled: !!company && company !== 'ALL',
    staleTime: 15000,
    queryFn: async () => {
      const res = await api.get<AttachmentInfo[]>('/attachments', { params: { company } });
      const map: Record<string, AttachmentInfo[]> = {};
      for (const a of res.data) {
        const key = (a.ref || '').trim().toLowerCase();
        (map[key] ||= []).push(a);
      }
      return map;
    },
  });
}

export function useRefreshAttachments() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ['attachments'] });
}

/** Fetch a file with the signed-in token and return a temporary browser URL for it. */
export async function fileUrl(id: string): Promise<{ url: string; mime: string }> {
  const res = await api.get(`/attachments/${id}/file`, { responseType: 'blob' });
  const blob: Blob = res.data;
  return { url: URL.createObjectURL(blob), mime: blob.type };
}
