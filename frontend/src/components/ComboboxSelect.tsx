import React, { useState, useRef, useEffect } from 'react';
import { ChevronDown, Plus, Check, X, Search, Sparkles } from 'lucide-react';
import { focusSibling } from '../keyboard/keyboard';

interface ComboboxSelectProps {
  label: string;
  value: string;
  onChange: (val: string) => void;
  options: string[];
  placeholder: string;
  addNewPrompt: string;
  helperText?: string;
  icon?: React.ReactNode;
  required?: boolean;
}

export const ComboboxSelect: React.FC<ComboboxSelectProps> = ({
  label,
  value,
  onChange,
  options,
  placeholder,
  addNewPrompt,
  helperText,
  icon,
  required = false,
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [highlight, setHighlight] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const filteredOptions = options.filter((opt) =>
    opt.toLowerCase().includes(search.toLowerCase())
  );

  const isExactMatch = options.some(
    (opt) => opt.toLowerCase() === (search.trim() || value.trim()).toLowerCase()
  );

  const isNewCustomValue =
    Boolean(value.trim()) &&
    !options.some((opt) => opt.toLowerCase() === value.trim().toLowerCase());

  const handleSelect = (selectedVal: string) => {
    onChange(selectedVal);
    setSearch('');
    setIsOpen(false);
  };

  // Keyboard: items are ["+ add typed value" (when no exact match)] + matching options.
  const showAddNew = search.trim().length > 0 && !isExactMatch;
  const items: string[] = [...(showAddNew ? [search.trim()] : []), ...filteredOptions];
  // Highlight the first real match by default (Tally-style); the add-new row only when nothing matches.
  useEffect(() => {
    setHighlight(showAddNew && filteredOptions.length > 0 ? 1 : 0);
  }, [search, isOpen]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    listRef.current?.querySelector(`[data-idx="${highlight}"]`)?.scrollIntoView({ block: 'nearest' });
  }, [highlight]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!isOpen) {
        setIsOpen(true);
        return;
      }
      const n = items.length;
      if (n) setHighlight((h) => (e.key === 'ArrowDown' ? (h + 1) % n : (h - 1 + n) % n));
    } else if (e.key === 'Enter' && !e.shiftKey) {
      if (!isOpen) return; // closed: global Enter moves to the next field
      e.preventDefault();
      if (!search.trim() && !value.trim()) {
        setIsOpen(false); // nothing typed: never auto-pick the first entry
      } else if (items.length && items[highlight] !== undefined) {
        handleSelect(items[highlight]);
      } else {
        setIsOpen(false); // keep the typed value as-is
      }
      const input = e.currentTarget;
      window.setTimeout(() => focusSibling(input, 1), 0);
    } else if (e.key === 'Escape' && isOpen) {
      e.preventDefault();
      e.stopPropagation();
      setSearch('');
      setIsOpen(false);
    } else if (e.key === 'Tab') {
      setIsOpen(false);
    }
  };

  const handleClear = (e: React.MouseEvent) => {
    e.stopPropagation();
    onChange('');
    setSearch('');
    if (inputRef.current) inputRef.current.focus();
  };

  return (
    <div className="relative space-y-1" ref={containerRef}>
      <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold">
        {label} {required && <span className="text-error">*</span>}
      </label>

      {/* Main Trigger Input */}
      <div
        className={`relative flex items-center bg-background border rounded transition-all cursor-pointer ${
          isOpen ? 'border-primary ring-1 ring-primary/30' : 'border-border hover:border-text-muted'
        }`}
        onClick={() => {
          setIsOpen(!isOpen);
        }}
      >
        {icon && <div className="pl-3 text-text-muted shrink-0 pointer-events-none">{icon}</div>}

        <input
          ref={inputRef}
          type="text"
          value={isOpen ? search : value}
          onChange={(e) => {
            setSearch(e.target.value);
            onChange(e.target.value);
            if (!isOpen) setIsOpen(true);
          }}
          onFocus={() => {
            setIsOpen(true);
            setSearch(value);
          }}
          onKeyDown={handleKeyDown}
          role="combobox"
          aria-expanded={isOpen}
          aria-autocomplete="list"
          placeholder={placeholder}
          className={`w-full bg-transparent text-text text-xs py-2 px-3 focus:outline-none cursor-pointer ${
            icon ? 'pl-2' : ''
          }`}
        />

        <div className="flex items-center pr-2 gap-1 shrink-0">
          {value && (
            <button
              type="button"
              tabIndex={-1}
              onClick={handleClear}
              className="p-1 text-text-muted hover:text-text rounded-full hover:bg-surface-raised transition-colors"
              title="Clear selection"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
          <div className="p-1 text-text-muted pointer-events-none">
            <ChevronDown
              className={`w-3.5 h-3.5 transition-transform duration-200 ${
                isOpen ? 'rotate-180 text-primary' : ''
              }`}
            />
          </div>
        </div>
      </div>

      {/* Dynamic Status Badges */}
      <div className="flex items-center justify-between text-2xs min-h-[16px]">
        {isNewCustomValue ? (
          <span className="text-primary flex items-center gap-1 font-medium animate-in fade-in">
            <Sparkles className="w-3 h-3 text-accent" />
            <span>New Ledger: will be auto-created in Tally Prime</span>
          </span>
        ) : value ? (
          <span className="text-success flex items-center gap-1 font-medium animate-in fade-in">
            <Check className="w-3 h-3" />
            <span>Existing ledger in Tally Prime</span>
          </span>
        ) : (
          <span className="text-text-muted">{helperText}</span>
        )}
      </div>

      {/* Popover Dropdown */}
      {isOpen && (
        <div className="absolute left-0 right-0 top-full mt-1 z-50 bg-surface border border-border rounded-lg shadow-xl max-h-60 overflow-y-auto animate-in fade-in zoom-in-95 duration-100">
          {/* Header search info */}
          <div className="p-2 border-b border-border bg-surface-raised flex items-center justify-between text-2xs text-text-muted">
            <div className="flex items-center gap-1.5">
              <Search className="w-3 h-3" />
              <span>
                {filteredOptions.length} matching &middot; ↑↓ to choose, Enter to pick
              </span>
            </div>
            {search && (
              <span className="font-mono text-primary font-semibold">
                Filter: &quot;{search}&quot;
              </span>
            )}
          </div>

          {/* Option: Add New Custom Value */}
          {search.trim().length > 0 && !isExactMatch && (
            <div
              data-idx={0}
              className={`p-2.5 border-b border-primary/20 cursor-pointer flex items-center justify-between text-xs text-primary font-bold transition-colors ${
                highlight === 0 ? 'bg-primary/25 ring-1 ring-inset ring-primary' : 'bg-primary/10 hover:bg-primary/20'
              }`}
              onMouseEnter={() => setHighlight(0)}
              onClick={() => handleSelect(search.trim())}
            >
              <div className="flex items-center gap-2">
                <Plus className="w-4 h-4 shrink-0 text-primary" />
                <span>
                  {addNewPrompt}: &quot;{search.trim()}&quot;
                </span>
              </div>
              <span className="text-2xs uppercase tracking-wider bg-primary/20 px-1.5 py-0.5 rounded font-mono">
                + Add New
              </span>
            </div>
          )}

          {/* List of existing options */}
          <div className="py-1" ref={listRef}>
            {filteredOptions.length > 0 ? (
              filteredOptions.map((opt, i) => {
                const isSelected = opt.toLowerCase() === value.trim().toLowerCase();
                const idx = i + (showAddNew ? 1 : 0);
                const isHighlighted = idx === highlight;
                return (
                  <div
                    key={opt}
                    data-idx={idx}
                    onMouseEnter={() => setHighlight(idx)}
                    onClick={() => handleSelect(opt)}
                    className={`px-3 py-2 text-xs flex items-center justify-between cursor-pointer transition-colors ${
                      isHighlighted
                        ? 'bg-primary text-white font-semibold'
                        : isSelected
                        ? 'bg-primary/15 text-primary font-bold'
                        : 'text-text hover:bg-surface-raised'
                    }`}
                  >
                    <span>{opt}</span>
                    {isSelected && <Check className={`w-4 h-4 shrink-0 ${isHighlighted ? 'text-white' : 'text-primary'}`} />}
                  </div>
                );
              })
            ) : (
              <div className="px-3 py-4 text-center text-xs text-text-muted space-y-2">
                <p>No matching ledgers found in Tally Prime.</p>
                {search.trim() ? (
                  <button
                    type="button"
                    onClick={() => handleSelect(search.trim())}
                    className="inline-flex items-center gap-1.5 px-3 py-1 bg-primary text-white rounded text-xs font-semibold hover:bg-primary-hover transition-colors"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Create &quot;{search.trim()}&quot;</span>
                  </button>
                ) : (
                  <p className="text-2xs">Type a name above to add a new ledger.</p>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
