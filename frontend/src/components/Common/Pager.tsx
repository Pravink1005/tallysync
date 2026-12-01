import React from 'react';
import { ChevronLeft, ChevronRight, Search } from 'lucide-react';

export const PAGE_SIZES = [25, 50, 100];

/** Rows of this page, the number of pages and the page itself kept inside its range. */
export function pageOf<T>(rows: T[], page: number, size: number) {
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const p = Math.min(Math.max(1, page), pages);
  return { rows: rows.slice((p - 1) * size, p * size), page: p, pages, from: rows.length ? (p - 1) * size + 1 : 0, to: Math.min(rows.length, p * size) };
}

/** A search box for a long list. */
export const ListSearch: React.FC<{ value: string; onChange: (v: string) => void; placeholder: string; label: string }> = ({ value, onChange, placeholder, label }) => (
  <div className="relative">
    <Search className="w-3.5 h-3.5 text-text-muted absolute left-2.5 top-2" />
    <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label={label}
      className="w-56 bg-background border border-border rounded-lg pl-8 pr-2.5 py-1.5 text-xs text-text focus:outline-none focus:border-primary" />
  </div>
);

interface Props {
  total: number;
  page: number;
  size: number;
  onPage: (p: number) => void;
  onSize: (s: number) => void;
  noun: string;
}

/** "Showing 26-50 of 183 bills", page buttons and the page size. Hidden when everything fits on one small page. */
export const Pager: React.FC<Props> = ({ total, page, size, onPage, onSize, noun }) => {
  const v = pageOf(new Array(total), page, size);
  if (total <= PAGE_SIZES[0] && size === PAGE_SIZES[0]) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-t border-border text-xs text-text-muted" role="navigation" aria-label={`${noun} pages`}>
      <span>Showing {v.from}-{v.to} of {total} {noun}</span>
      <div className="flex items-center gap-2">
        <label className="flex items-center gap-1.5">Rows
          <select value={size} onChange={(e) => onSize(Number(e.target.value))} aria-label="Rows per page"
            className="bg-background border border-border rounded px-1.5 py-1 text-text">
            {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <button type="button" onClick={() => onPage(v.page - 1)} disabled={v.page <= 1} aria-label="Previous page"
          className="p-1.5 rounded border border-border text-text disabled:opacity-40 hover:bg-surface-raised"><ChevronLeft className="w-3.5 h-3.5" /></button>
        <span className="font-semibold text-text">Page {v.page} of {v.pages}</span>
        <button type="button" onClick={() => onPage(v.page + 1)} disabled={v.page >= v.pages} aria-label="Next page"
          className="p-1.5 rounded border border-border text-text disabled:opacity-40 hover:bg-surface-raised"><ChevronRight className="w-3.5 h-3.5" /></button>
      </div>
    </div>
  );
};
