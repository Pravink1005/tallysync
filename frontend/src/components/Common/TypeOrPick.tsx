import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Plus } from 'lucide-react';
import { focusSibling } from '../../keyboard/keyboard';

type Props = Omit<React.InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange'> & {
  value: string;
  onChange: (v: string) => void;
  options: string[];
};

const LIST_HEIGHT = 300;

/** One box to pick from a list or to type a new name. Opening it shows the whole list; typing narrows it.
 *  The list floats over the page (fixed), so a table or card never cuts it off. */
export const TypeOrPick: React.FC<Props> = ({ value, onChange, options, className = '', onFocus, onBlur, ...rest }) => {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState(false);   // since it opened: only then is the list narrowed
  const [hi, setHi] = useState(-1);
  const [place, setPlace] = useState<React.CSSProperties>({});
  const box = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);

  const q = value.trim().toLowerCase();
  const shown = typed && q ? options.filter((o) => o.toLowerCase().includes(q)) : options;
  const isNew = !!q && !options.some((o) => o.toLowerCase() === q);

  const show = () => { if (!open) { setOpen(true); setTyped(false); setHi(-1); } };
  const pick = (o: string) => { onChange(o); setOpen(false); };

  useLayoutEffect(() => {
    if (!open) return;
    const move = () => {
      const r = box.current?.getBoundingClientRect();
      if (!r) return;
      const below = window.innerHeight - r.bottom - 8;
      const up = below < 220 && r.top > below;
      const w = Math.min(Math.max(r.width, 240), window.innerWidth - 16);
      const left = Math.max(8, Math.min(r.left, window.innerWidth - w - 8));
      setPlace({
        position: 'fixed', left, width: w, maxHeight: Math.max(120, Math.min(LIST_HEIGHT, up ? r.top - 8 : below)),
        ...(up ? { bottom: window.innerHeight - r.top + 4 } : { top: r.bottom + 4 }),
      });
    };
    move();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(move) : null;
    if (ro) {
      if (box.current) ro.observe(box.current);
      const modalCard = box.current?.closest('[role="dialog"]')?.firstElementChild;
      if (modalCard) ro.observe(modalCard);
    }
    window.addEventListener('scroll', move, true);
    window.addEventListener('resize', move);
    return () => { ro?.disconnect(); window.removeEventListener('scroll', move, true); window.removeEventListener('resize', move); };
  }, [open, value, shown.length, isNew]);

  useEffect(() => { list.current?.querySelector('[data-hi="true"]')?.scrollIntoView?.({ block: 'nearest' }); }, [hi]);

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!open) { show(); return; }
      if (shown.length) setHi((h) => (e.key === 'ArrowDown' ? (h + 1) % shown.length : (h <= 0 ? shown.length : h) - 1));
    } else if (e.key === 'Enter' && open) {
      e.preventDefault();
      // the highlighted one; or, after typing part of a name, nothing is forced: what was typed stays
      if (hi >= 0 && shown[hi]) onChange(shown[hi]);
      setOpen(false);
      const input = e.currentTarget;
      window.setTimeout(() => focusSibling(input, e.shiftKey ? -1 : 1), 0);
    } else if (e.key === 'Escape' && open) {
      e.preventDefault();
      setOpen(false);
    }
  };

  return (
    <div className="relative">
      <input {...rest} ref={box} type="text" role="combobox" aria-expanded={open} aria-autocomplete="list" autoComplete="off" value={value}
        className={`${className} pr-8`}
        onChange={(e) => { onChange(e.target.value); setOpen(true); setTyped(true); setHi(-1); }}
        onFocus={(e) => { show(); e.target.select(); onFocus?.(e); }}
        onClick={show}
        onBlur={(e) => { setOpen(false); onBlur?.(e); }}
        onKeyDown={onKeyDown} />
      <ChevronDown aria-hidden className={`w-4 h-4 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none text-text-muted ${open ? 'rotate-180' : ''}`} />
      {open && (shown.length > 0 || isNew) && (
        <ul ref={list} role="listbox" style={place} className="z-[80] overflow-y-auto rounded-lg border border-border bg-surface shadow-2xl py-1 text-sm text-left normal-case tracking-normal font-normal">
          {isNew && (
            <li className="flex items-center gap-2 px-3 py-2 text-xs text-primary font-semibold border-b border-border">
              <Plus className="w-3.5 h-3.5 shrink-0" /> New: "{value.trim()}"
            </li>)}
          {shown.map((o, i) => {
            const chosen = o.toLowerCase() === q;
            return (
              <li key={o} role="option" aria-selected={chosen} data-hi={i === hi}
                onMouseDown={(e) => { e.preventDefault(); pick(o); }} onMouseEnter={() => setHi(i)}
                className={`flex items-center justify-between gap-2 px-3 py-2 cursor-pointer ${i === hi ? 'bg-primary/15 text-text' : chosen ? 'text-primary font-semibold' : 'text-text'}`}>
                <span>{o}</span>{chosen && <Check className="w-4 h-4 shrink-0 text-primary" />}
              </li>);
          })}
        </ul>)}
    </div>
  );
};
