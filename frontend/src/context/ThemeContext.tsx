import React, { createContext, useContext, useEffect, useState } from 'react';

export type ThemeMode = 'light' | 'dark' | 'system';

export interface AccentPalette {
  id: string;
  name: string;
  primary: string;
  hover: string;
  light: string;
  accent: string;
}

export const ACCENT_PALETTES: AccentPalette[] = [
  {
    id: 'sapphire',
    name: 'Executive Sapphire',
    primary: '#2563EB',
    hover: '#1D4ED8',
    light: '#60A5FA',
    accent: '#93C5FD',
  },
  {
    id: 'emerald',
    name: 'Emerald Finance',
    primary: '#059669',
    hover: '#047857',
    light: '#34D399',
    accent: '#A7F3D0',
  },
  {
    id: 'amber',
    name: 'Tally Gold',
    primary: '#D97706',
    hover: '#B45309',
    light: '#FBBF24',
    accent: '#FDE68A',
  },
  {
    id: 'indigo',
    name: 'Royal Indigo',
    primary: '#4F46E5',
    hover: '#4338CA',
    light: '#818CF8',
    accent: '#C7D2FE',
  },
  {
    id: 'crimson',
    name: 'Crimson Ruby',
    primary: '#E11D48',
    hover: '#BE123C',
    light: '#FB7185',
    accent: '#FECDD3',
  },
];

interface ThemeContextType {
  theme: ThemeMode;
  resolvedTheme: 'light' | 'dark';
  setTheme: (mode: ThemeMode) => void;
  toggleTheme: () => void;
  accentPalette: string;
  customHex: string;
  setAccentPalette: (paletteId: string) => void;
  setCustomColor: (hex: string) => void;
  resetTheme: () => void;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

// Helper to lighten/darken a hex color
function adjustColor(hex: string, percent: number): string {
  const num = parseInt(hex.replace('#', ''), 16);
  if (isNaN(num)) return hex;
  const amt = Math.round(2.55 * percent);
  const R = Math.min(255, Math.max(0, (num >> 16) + amt));
  const G = Math.min(255, Math.max(0, ((num >> 8) & 0x00ff) + amt));
  const B = Math.min(255, Math.max(0, (num & 0x0000ff) + amt));
  return `#${((1 << 24) + (R << 16) + (G << 8) + B).toString(16).slice(1)}`;
}

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setThemeState] = useState<ThemeMode>(() => {
    const saved = localStorage.getItem('tallyflow_theme');
    if (saved === 'light' || saved === 'dark' || saved === 'system') {
      return saved;
    }
    return 'dark'; // Executive Dark Mode by default
  });

  const [resolvedTheme, setResolvedTheme] = useState<'light' | 'dark'>('dark');

  const [accentPalette, setAccentPaletteState] = useState<string>(() => {
    return localStorage.getItem('tallyflow_accent_palette') || 'sapphire';
  });

  const [customHex, setCustomHexState] = useState<string>(() => {
    return localStorage.getItem('tallyflow_custom_hex') || '#2563EB';
  });

  // Apply dark/light class
  useEffect(() => {
    const updateTheme = () => {
      let isDark = false;
      if (theme === 'system') {
        isDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
      } else {
        isDark = theme === 'dark';
      }

      setResolvedTheme(isDark ? 'dark' : 'light');

      if (isDark) {
        document.documentElement.classList.add('dark');
      } else {
        document.documentElement.classList.remove('dark');
      }
    };

    updateTheme();

    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');
    const handleChange = () => {
      if (theme === 'system') {
        updateTheme();
      }
    };

    mediaQuery.addEventListener('change', handleChange);
    return () => mediaQuery.removeEventListener('change', handleChange);
  }, [theme]);

  // Apply accent colors dynamically via CSS variables
  useEffect(() => {
    const root = document.documentElement;

    if (accentPalette === 'custom' && customHex) {
      const primary = customHex;
      const hover = adjustColor(customHex, -15);
      const light = adjustColor(customHex, 35);
      const accent = adjustColor(customHex, 60);

      root.style.setProperty('--color-primary', primary);
      root.style.setProperty('--color-primary-hover', hover);
      root.style.setProperty('--color-primary-light', light);
      root.style.setProperty('--color-primary-accent', accent);
    } else {
      const found = ACCENT_PALETTES.find((p) => p.id === accentPalette) || ACCENT_PALETTES[0];
      root.style.setProperty('--color-primary', found.primary);
      root.style.setProperty('--color-primary-hover', found.hover);
      root.style.setProperty('--color-primary-light', found.light);
      root.style.setProperty('--color-primary-accent', found.accent);
    }
  }, [accentPalette, customHex]);

  const setTheme = (mode: ThemeMode) => {
    setThemeState(mode);
    localStorage.setItem('tallyflow_theme', mode);
  };

  const toggleTheme = () => {
    if (resolvedTheme === 'dark') {
      setTheme('light');
    } else {
      setTheme('dark');
    }
  };

  const setAccentPalette = (paletteId: string) => {
    setAccentPaletteState(paletteId);
    localStorage.setItem('tallyflow_accent_palette', paletteId);
  };

  const setCustomColor = (hex: string) => {
    if (!hex.startsWith('#')) hex = `#${hex}`;
    setCustomHexState(hex);
    setAccentPaletteState('custom');
    localStorage.setItem('tallyflow_accent_palette', 'custom');
    localStorage.setItem('tallyflow_custom_hex', hex);
  };

  const resetTheme = () => {
    setTheme('dark');
    setAccentPalette('sapphire');
    setCustomHexState('#2563EB');
    localStorage.removeItem('tallyflow_accent_palette');
    localStorage.removeItem('tallyflow_custom_hex');
  };

  return (
    <ThemeContext.Provider
      value={{
        theme,
        resolvedTheme,
        setTheme,
        toggleTheme,
        accentPalette,
        customHex,
        setAccentPalette,
        setCustomColor,
        resetTheme,
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
};

export const useTheme = () => {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error('useTheme must be used within ThemeProvider');
  return ctx;
};
