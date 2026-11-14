import React, { useState, useEffect, useRef } from 'react';
import { Calendar, ChevronLeft, ChevronRight, X, RotateCcw } from 'lucide-react';

interface DateRangePickerProps {
  startDate: string; // Format: "YYYY-MM-DD"
  endDate: string;   // Format: "YYYY-MM-DD"
  onChange: (start: string, end: string) => void;
  className?: string;
}

export const DateRangePicker: React.FC<DateRangePickerProps> = ({
  startDate,
  endDate,
  onChange,
  className = '',
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  // Parse initial view month from startDate, endDate, or current date
  const getInitialMonth = () => {
    const target = startDate || endDate;
    if (target && /^\d{4}-\d{2}-\d{2}$/.test(target)) {
      const [y, m] = target.split('-').map(Number);
      return new Date(y, m - 1, 1);
    }
    return new Date();
  };

  const [currentMonth, setCurrentMonth] = useState<Date>(getInitialMonth());
  const [tempStart, setTempStart] = useState<string | null>(startDate || null);
  const [tempEnd, setTempEnd] = useState<string | null>(endDate || null);
  const [hoverDate, setHoverDate] = useState<string | null>(null);

  // Sync with incoming props
  useEffect(() => {
    setTempStart(startDate || null);
    setTempEnd(endDate || null);
  }, [startDate, endDate]);

  // Close popover when clicking outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
        setHoverDate(null);
      }
    };
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [isOpen]);

  const year = currentMonth.getFullYear();
  const month = currentMonth.getMonth(); // 0-indexed

  const monthNames = [
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December',
  ];

  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const firstDayOfWeek = new Date(year, month, 1).getDay(); // 0 = Sunday

  const prevMonth = () => {
    setCurrentMonth(new Date(year, month - 1, 1));
  };

  const nextMonth = () => {
    setCurrentMonth(new Date(year, month + 1, 1));
  };

  const formatDateStr = (d: number): string => {
    const mm = String(month + 1).padStart(2, '0');
    const dd = String(d).padStart(2, '0');
    return `${year}-${mm}-${dd}`;
  };

  const handleDateClick = (dateStr: string) => {
    if (!tempStart || (tempStart && tempEnd)) {
      // First click: Pick Start Date (e.g. Day 1)
      setTempStart(dateStr);
      setTempEnd(null);
    } else {
      // Second click: Pick End Date (e.g. Day 14)
      if (dateStr < tempStart) {
        setTempStart(dateStr);
        setTempEnd(tempStart);
        onChange(dateStr, tempStart);
      } else {
        setTempEnd(dateStr);
        onChange(tempStart, dateStr);
      }
      setIsOpen(false);
      setHoverDate(null);
    }
  };

  const handleClear = (e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setTempStart(null);
    setTempEnd(null);
    setHoverDate(null);
    onChange('', '');
    setIsOpen(false);
  };

  // Preset buttons
  const applyPreset = (preset: 'today' | 'this_month' | 'last_7' | 'last_30') => {
    const today = new Date();
    const pad = (n: number) => String(n).padStart(2, '0');
    const todayStr = `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`;

    if (preset === 'today') {
      onChange(todayStr, todayStr);
      setCurrentMonth(new Date(today.getFullYear(), today.getMonth(), 1));
    } else if (preset === 'this_month') {
      const firstDay = `${today.getFullYear()}-${pad(today.getMonth() + 1)}-01`;
      onChange(firstDay, todayStr);
      setCurrentMonth(new Date(today.getFullYear(), today.getMonth(), 1));
    } else if (preset === 'last_7') {
      const past = new Date(today.getTime() - 6 * 24 * 60 * 60 * 1000);
      const pastStr = `${past.getFullYear()}-${pad(past.getMonth() + 1)}-${pad(past.getDate())}`;
      onChange(pastStr, todayStr);
      setCurrentMonth(new Date(past.getFullYear(), past.getMonth(), 1));
    } else if (preset === 'last_30') {
      const past = new Date(today.getTime() - 29 * 24 * 60 * 60 * 1000);
      const pastStr = `${past.getFullYear()}-${pad(past.getMonth() + 1)}-${pad(past.getDate())}`;
      onChange(pastStr, todayStr);
      setCurrentMonth(new Date(past.getFullYear(), past.getMonth(), 1));
    }
    setIsOpen(false);
  };

  // Display label on the single button
  const formatDisplayDate = (dStr: string) => {
    const parts = dStr.split('-');
    if (parts.length !== 3) return dStr;
    const monthsShort = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const mIdx = parseInt(parts[1], 10) - 1;
    return `${parts[2]} ${monthsShort[mIdx] || ''}`;
  };

  const getButtonLabel = () => {
    if (startDate && endDate) {
      if (startDate === endDate) {
        return `${formatDisplayDate(startDate)} ${startDate.slice(0, 4)}`;
      }
      return `${formatDisplayDate(startDate)} – ${formatDisplayDate(endDate)} ${endDate.slice(0, 4)}`;
    }
    if (startDate) {
      return `From ${formatDisplayDate(startDate)}`;
    }
    return 'Select Date Range';
  };

  // Check if a date falls in the range
  const isSelectedStart = (dateStr: string) => tempStart === dateStr;
  const isSelectedEnd = (dateStr: string) => tempEnd === dateStr;

  const isInRange = (dateStr: string) => {
    const end = tempEnd || hoverDate;
    if (!tempStart || !end) return false;
    const start = tempStart;
    const minD = start < end ? start : end;
    const maxD = start < end ? end : start;
    return dateStr > minD && dateStr < maxD;
  };

  return (
    <div ref={containerRef} className={`relative inline-block ${className}`}>
      {/* Single Pill Button */}
      <div
        role="button"
        tabIndex={0}
        onClick={() => setIsOpen(!isOpen)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            setIsOpen(!isOpen);
          }
        }}
        className={`flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-bold transition-all shadow-2xs cursor-pointer select-none ${
          startDate || endDate
            ? 'bg-primary/10 border-primary/40 text-primary hover:bg-primary/15'
            : 'bg-surface-raised border-border text-text hover:bg-border/20'
        }`}
        title="Filter bills by date range"
      >
        <Calendar className="w-3.5 h-3.5 text-primary shrink-0" />
        <span className="font-mono text-2xs sm:text-xs tracking-tight">
          {getButtonLabel()}
        </span>
        {(startDate || endDate) ? (
          <button
            type="button"
            onClick={handleClear}
            className="p-0.5 hover:bg-primary/20 rounded-full text-primary hover:text-rose-400 transition-colors ml-0.5 cursor-pointer"
            title="Clear date filter"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        ) : (
          <span className="text-3xs text-text-muted font-normal ml-0.5">▾</span>
        )}
      </div>

      {/* Popover Calendar Dropdown */}
      {isOpen && (
        <div className="absolute right-0 sm:left-0 top-full mt-2 z-50 bg-surface border border-border rounded-xl shadow-2xl p-4 w-[320px] animate-in fade-in zoom-in-95 duration-150">
          {/* Header Controls: Presets */}
          <div className="flex items-center justify-between gap-1.5 pb-3 border-b border-border/80">
            <span className="text-2xs font-extrabold uppercase tracking-wider text-text-muted">
              Quick Ranges:
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => applyPreset('this_month')}
                className="px-2 py-0.5 rounded text-3xs font-bold bg-surface-raised hover:bg-primary/15 text-text hover:text-primary border border-border transition-colors cursor-pointer"
              >
                This Month
              </button>
              <button
                type="button"
                onClick={() => applyPreset('last_7')}
                className="px-2 py-0.5 rounded text-3xs font-bold bg-surface-raised hover:bg-primary/15 text-text hover:text-primary border border-border transition-colors cursor-pointer"
              >
                7 Days
              </button>
              <button
                type="button"
                onClick={() => applyPreset('today')}
                className="px-2 py-0.5 rounded text-3xs font-bold bg-surface-raised hover:bg-primary/15 text-text hover:text-primary border border-border transition-colors cursor-pointer"
              >
                Today
              </button>
            </div>
          </div>

          {/* Month / Year Navigator */}
          <div className="flex items-center justify-between pt-3 pb-2 px-1">
            <button
              type="button"
              onClick={prevMonth}
              className="p-1 text-text-muted hover:text-text hover:bg-surface-raised rounded-md transition-colors cursor-pointer"
              title="Previous Month"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <div className="font-extrabold text-xs text-text tracking-tight">
              {monthNames[month]} {year}
            </div>
            <button
              type="button"
              onClick={nextMonth}
              className="p-1 text-text-muted hover:text-text hover:bg-surface-raised rounded-md transition-colors cursor-pointer"
              title="Next Month"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          {/* Days of week header */}
          <div className="grid grid-cols-7 gap-1 text-center text-3xs font-bold uppercase tracking-wider text-text-muted py-1.5">
            <span>Su</span>
            <span>Mo</span>
            <span>Tu</span>
            <span>We</span>
            <span>Th</span>
            <span>Fr</span>
            <span>Sa</span>
          </div>

          {/* Days grid */}
          <div className="grid grid-cols-7 gap-1 pt-1">
            {/* Empty slots before first day */}
            {Array.from({ length: firstDayOfWeek }).map((_, idx) => (
              <div key={`empty-${idx}`} className="h-8" />
            ))}

            {/* Day buttons */}
            {Array.from({ length: daysInMonth }).map((_, idx) => {
              const day = idx + 1;
              const dateStr = formatDateStr(day);
              const isStart = isSelectedStart(dateStr);
              const isEnd = isSelectedEnd(dateStr);
              const inRange = isInRange(dateStr);

              return (
                <button
                  key={dateStr}
                  type="button"
                  onClick={() => handleDateClick(dateStr)}
                  onMouseEnter={() => {
                    if (tempStart && !tempEnd) {
                      setHoverDate(dateStr);
                    }
                  }}
                  className={`h-8 w-8 text-xs font-mono font-semibold rounded-lg flex items-center justify-center transition-all cursor-pointer relative ${
                    isStart || isEnd
                      ? 'bg-primary text-white font-extrabold shadow-sm scale-105 z-10'
                      : inRange
                      ? 'bg-primary/20 text-primary font-bold rounded-none'
                      : 'text-text hover:bg-surface-raised hover:text-primary'
                  }`}
                >
                  {day}
                </button>
              );
            })}
          </div>

          {/* Instructions & Reset Footer */}
          <div className="mt-4 pt-3 border-t border-border flex items-center justify-between text-2xs">
            <span className="text-text-muted">
              {!tempStart
                ? '1. Click start date'
                : !tempEnd
                ? '2. Click end date (e.g. 14)'
                : 'Range active'}
            </span>
            <div className="flex items-center gap-2">
              {(startDate || endDate || tempStart || tempEnd) && (
                <button
                  type="button"
                  onClick={handleClear}
                  className="flex items-center gap-1 text-rose-400 hover:text-rose-300 font-bold transition-colors cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>Reset</span>
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
