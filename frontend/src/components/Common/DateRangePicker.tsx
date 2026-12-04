import React, { useEffect, useRef, useState } from 'react';
import { Calendar, ChevronLeft, ChevronRight, X } from 'lucide-react';

/** One calendar for a date range: click the first day, then the last day. Quick periods sit beside the month. */
interface DateRangePickerProps {
  startDate: string; // YYYY-MM-DD or ''
  endDate: string;   // YYYY-MM-DD or ''
  onChange: (start: string, end: string) => void;
  presets?: [string, string, string][];   // [label, from, to]
  label?: string;                          // the button's text when no dates are chosen
  className?: string;
}

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const iso = (y: number, m: number, d: number) => `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
const dmy = (s: string) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : '');
const monthOf = (s: string) => (/^\d{4}-\d{2}-\d{2}$/.test(s) ? new Date(+s.slice(0, 4), +s.slice(5, 7) - 1, 1) : null);

export const DateRangePicker: React.FC<DateRangePickerProps> = ({ startDate, endDate, onChange, presets = [], label = 'All dates', className = '' }) => {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<Date>(() => monthOf(startDate) || monthOf(endDate) || new Date());
  const [first, setFirst] = useState<string | null>(null);   // the first day clicked, waiting for the last
  const [hover, setHover] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) close(); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc); };
  }, [open]);

  const close = () => { setOpen(false); setFirst(null); setHover(null); };
  const toggle = () => {
    if (open) { close(); return; }
    setView(monthOf(startDate) || monthOf(endDate) || new Date());
    setOpen(true);
  };
  const pick = (day: string) => {
    if (!first) { setFirst(day); return; }
    onChange(day < first ? day : first, day < first ? first : day);
    close();
  };
  const choose = (f: string, t: string) => { onChange(f, t); close(); };

  const y = view.getFullYear(), m = view.getMonth();
  const lead = new Date(y, m, 1).getDay();
  const days = new Date(y, m + 1, 0).getDate();
  // what shows as chosen: the range being picked (first day + hover), else the current one
  const h = hover || first;
  const [lo, hi] = first && h ? (h < first ? [h, first] : [first, h]) : [startDate, endDate];
  const text = startDate && endDate ? (startDate === endDate ? dmy(startDate) : `${dmy(startDate)} to ${dmy(endDate)}`)
    : startDate ? `From ${dmy(startDate)}` : endDate ? `Up to ${dmy(endDate)}` : label;

  return (
    <div ref={box} className={`relative inline-flex items-center ${className}`}>
      <button type="button" onClick={toggle} aria-haspopup="dialog" aria-expanded={open} aria-label={`Dates: ${text}`}
        className={`inline-flex items-center gap-2 pl-3 ${startDate || endDate ? 'pr-8' : 'pr-3'} py-2 rounded-lg border text-sm font-semibold ${
          startDate || endDate ? 'bg-primary/10 border-primary/40 text-primary' : 'bg-surface border-border text-text hover:border-primary/50'}`}>
        <Calendar className="w-4 h-4 shrink-0" /> <span className="font-mono">{text}</span>
      </button>
      {(startDate || endDate) && (
        <button type="button" onClick={() => onChange('', '')} aria-label="Clear the dates" title="All dates"
          className="absolute right-2 p-0.5 rounded-full text-primary hover:text-error"><X className="w-3.5 h-3.5" /></button>)}

      {open && (
        <div role="dialog" aria-label="Choose the dates" className="absolute left-0 top-full mt-2 z-50 bg-surface border border-border rounded-xl shadow-2xl p-3 flex gap-3">
          {presets.length > 0 && (
            <div className="flex flex-col gap-1 pr-3 border-r border-border min-w-[120px]">
              {presets.map(([name, f, t]) => (
                <button key={name} type="button" onClick={() => choose(f, t)} aria-pressed={startDate === f && endDate === t}
                  className={`text-left px-2.5 py-1.5 rounded-md text-xs font-semibold ${startDate === f && endDate === t ? 'bg-primary text-white' : 'text-text hover:bg-surface-raised'}`}>{name}</button>))}
              <button type="button" onClick={() => choose('', '')}
                className={`text-left px-2.5 py-1.5 rounded-md text-xs font-semibold ${!startDate && !endDate ? 'bg-primary text-white' : 'text-text hover:bg-surface-raised'}`}>All dates</button>
            </div>)}
          <div className="w-[252px]">
            <div className="flex items-center justify-between pb-2">
              <button type="button" onClick={() => setView(new Date(y, m - 1, 1))} aria-label="Previous month" className="p-1 rounded-md text-text-muted hover:text-text hover:bg-surface-raised"><ChevronLeft className="w-4 h-4" /></button>
              <div className="font-bold text-xs text-text">{MONTHS[m]} {y}</div>
              <button type="button" onClick={() => setView(new Date(y, m + 1, 1))} aria-label="Next month" className="p-1 rounded-md text-text-muted hover:text-text hover:bg-surface-raised"><ChevronRight className="w-4 h-4" /></button>
            </div>
            <div className="grid grid-cols-7 text-center text-3xs font-bold uppercase text-text-muted py-1">
              {['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'].map((d) => <span key={d}>{d}</span>)}
            </div>
            <div className="grid grid-cols-7 gap-y-1" onMouseLeave={() => setHover(null)}>
              {Array.from({ length: lead }).map((_, i) => <div key={`e${i}`} className="h-8" />)}
              {Array.from({ length: days }).map((_, i) => {
                const day = iso(y, m, i + 1);
                const edge = day === lo || day === hi;
                const inside = !!lo && !!hi && day > lo && day < hi;
                return (
                  <button key={day} type="button" onClick={() => pick(day)} onMouseEnter={() => first && setHover(day)} aria-label={dmy(day)}
                    className={`h-8 text-xs font-mono font-semibold ${edge ? 'bg-primary text-white rounded-lg' : inside ? 'bg-primary/15 text-primary' : 'text-text rounded-lg hover:bg-surface-raised'}`}>
                    {i + 1}</button>);
              })}
            </div>
            <div className="mt-2 pt-2 border-t border-border text-2xs text-text-muted">
              {first ? `From ${dmy(first)}: now click the last day.` : 'Click the first day, then the last day.'}
            </div>
          </div>
        </div>)}
    </div>
  );
};
