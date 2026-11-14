import React, { useState, useRef, useEffect } from 'react';
import { Palette, Check, RotateCcw, Sparkles, Moon, Sun } from 'lucide-react';
import { useTheme, ACCENT_PALETTES } from '../../context/ThemeContext';

export const PaletteCustomizer: React.FC = () => {
  const {
    resolvedTheme,
    toggleTheme,
    accentPalette,
    customHex,
    setAccentPalette,
    setCustomColor,
    resetTheme,
  } = useTheme();

  const [isOpen, setIsOpen] = useState(false);
  const [hexInput, setHexInput] = useState(customHex);
  const dropdownRef = useRef<HTMLDivElement>(null);

  // Close on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleCustomHexChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value;
    setHexInput(val);
    if (/^#[0-9A-Fa-f]{6}$/.test(val)) {
      setCustomColor(val);
    }
  };

  const handleColorPickerChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value;
    setHexInput(val);
    setCustomColor(val);
  };

  return (
    <div className="relative" ref={dropdownRef}>
      {/* Palette Trigger Button */}
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className={`flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-semibold rounded-lg border transition-all cursor-pointer shadow-2xs ${
          isOpen
            ? 'bg-primary/10 border-primary text-primary'
            : 'bg-surface hover:bg-surface-raised text-text-muted hover:text-text border-border'
        }`}
        title="Live Color Customizer & Theme Palettes"
      >
        <Palette className="w-3.5 h-3.5 text-primary" />
        <span className="hidden md:inline">Theme</span>
        <span
          className="w-2.5 h-2.5 rounded-full border border-white/30 shadow-xs"
          style={{
            backgroundColor:
              accentPalette === 'custom'
                ? customHex
                : (ACCENT_PALETTES.find((p) => p.id === accentPalette)?.primary || '#2563EB'),
          }}
        />
      </button>

      {/* Flyout Customizer Menu */}
      {isOpen && (
        <div className="absolute right-0 mt-2 w-72 bg-surface border border-border rounded-xl shadow-2xl p-4 z-50 space-y-4 animate-in fade-in zoom-in-95 duration-100">
          {/* Header */}
          <div className="flex items-center justify-between pb-2 border-b border-border/80">
            <div className="flex items-center gap-1.5">
              <Sparkles className="w-4 h-4 text-primary" />
              <span className="text-xs font-bold text-text uppercase tracking-wider">
                Color Customizer
              </span>
            </div>
            <button
              type="button"
              onClick={resetTheme}
              className="text-3xs text-text-muted hover:text-primary flex items-center gap-1 transition-colors cursor-pointer"
              title="Reset to default Sapphire Blue"
            >
              <RotateCcw className="w-3 h-3" />
              <span>Reset</span>
            </button>
          </div>

          {/* Mode Switcher */}
          <div>
            <label className="block text-3xs font-bold text-text-muted uppercase tracking-wider mb-1.5">
              Appearance Mode
            </label>
            <div className="grid grid-cols-2 gap-1.5 p-1 bg-surface-raised rounded-lg border border-border">
              <button
                type="button"
                onClick={() => resolvedTheme !== 'dark' && toggleTheme()}
                className={`flex items-center justify-center gap-1.5 py-1.5 text-xs font-semibold rounded-md transition-all cursor-pointer ${
                  resolvedTheme === 'dark'
                    ? 'bg-primary text-white shadow-xs'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                <Moon className="w-3.5 h-3.5" />
                <span>Executive Dark</span>
              </button>
              <button
                type="button"
                onClick={() => resolvedTheme !== 'light' && toggleTheme()}
                className={`flex items-center justify-center gap-1.5 py-1.5 text-xs font-semibold rounded-md transition-all cursor-pointer ${
                  resolvedTheme === 'light'
                    ? 'bg-primary text-white shadow-xs'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                <Sun className="w-3.5 h-3.5" />
                <span>Porcelain Light</span>
              </button>
            </div>
          </div>

          {/* Preset Palettes */}
          <div>
            <label className="block text-3xs font-bold text-text-muted uppercase tracking-wider mb-1.5">
              Curated Financial Palettes
            </label>
            <div className="space-y-1.5">
              {ACCENT_PALETTES.map((p) => {
                const isSelected = accentPalette === p.id;
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setAccentPalette(p.id)}
                    className={`w-full flex items-center justify-between p-2 rounded-lg border text-xs font-semibold transition-all cursor-pointer ${
                      isSelected
                        ? 'border-primary bg-primary/10 text-text shadow-2xs'
                        : 'border-border/60 hover:border-border bg-surface-raised/40 hover:bg-surface-raised text-text-muted hover:text-text'
                    }`}
                  >
                    <div className="flex items-center gap-2.5">
                      <span
                        className="w-4 h-4 rounded-full shadow-xs shrink-0 flex items-center justify-center"
                        style={{ backgroundColor: p.primary }}
                      >
                        {isSelected && <Check className="w-2.5 h-2.5 text-white" />}
                      </span>
                      <span>{p.name}</span>
                    </div>
                    <span className="font-mono text-3xs text-text-muted">{p.primary}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Custom Brand Color */}
          <div className="pt-2 border-t border-border/80">
            <label className="block text-3xs font-bold text-text-muted uppercase tracking-wider mb-1.5">
              Custom Brand Hex Color
            </label>
            <div className="flex items-center gap-2">
              <input
                type="color"
                value={customHex}
                onChange={handleColorPickerChange}
                className="w-8 h-8 rounded-lg border border-border cursor-pointer p-0.5 bg-surface-raised"
                title="Pick custom color"
              />
              <input
                type="text"
                value={hexInput}
                onChange={handleCustomHexChange}
                placeholder="#2563EB"
                maxLength={7}
                className="flex-1 bg-surface-raised border border-border rounded-lg px-2.5 py-1.5 text-xs font-mono font-bold text-text focus:outline-none focus:border-primary transition-colors"
              />
              <button
                type="button"
                onClick={() => setCustomColor(hexInput)}
                className="px-2.5 py-1.5 bg-primary hover:bg-primary-hover text-white text-xs font-bold rounded-lg transition-colors cursor-pointer shadow-xs"
              >
                Apply
              </button>
            </div>
            <p className="text-3xs text-text-muted mt-1">
              Changes apply instantly across all buttons, cards, badges, and headers.
            </p>
          </div>
        </div>
      )}
    </div>
  );
};
