import { api } from '../services/api';

/** Download a file (e.g. an Excel list) from the API; the name comes from the server when it sends one. */
export async function downloadFile(path: string, params: Record<string, unknown>, fallbackName: string): Promise<void> {
  const res = await api.get(path, { params, responseType: 'blob' });
  const cd = String(res.headers?.['content-disposition'] || '');
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(res.data);
  a.download = m ? decodeURIComponent(m[1]) : fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

/** Error text from a failed blob download (the server's JSON detail is inside the blob). */
export async function downloadError(e: any, fallback: string): Promise<string> {
  try {
    const d = e?.response?.data;
    if (d instanceof Blob) return JSON.parse(await d.text()).detail || fallback;
    return d?.detail || fallback;
  } catch {
    return fallback;
  }
}

export const SORTS: [string, string][] = [
  ['date_new', 'Newest first'], ['date_old', 'Oldest first'], ['due', 'Due date'],
  ['amount_high', 'Amount: high to low'], ['amount_low', 'Amount: low to high'], ['name', 'Name A-Z'],
];
