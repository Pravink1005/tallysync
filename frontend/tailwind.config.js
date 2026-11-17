/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        // Controlled via CSS variables in src/theme.css derived from src/theme.py
        primary: {
          DEFAULT: 'var(--color-primary)',
          hover: 'var(--color-primary-hover)',
          light: 'var(--color-primary-light)',
          accent: 'var(--color-primary-accent)',
        },
        accent: {
          DEFAULT: 'var(--color-accent)',
        },
        success: {
          DEFAULT: 'var(--color-success)',
        },
        error: {
          DEFAULT: 'var(--color-error)',
        },
        background: 'var(--color-bg)',
        surface: {
          DEFAULT: 'var(--color-surface)',
          raised: 'var(--color-surface-raised)',
        },
        border: {
          DEFAULT: 'var(--color-border)',
          subtle: 'var(--color-border-subtle)',
        },
        text: {
          DEFAULT: 'var(--color-text)',
          muted: 'var(--color-text-muted)',
        },
      },
      // Readable type scale (was 10-13px for most UI text).
      // Smallest text is 12px (badges); labels/hints 13-14px; body & inputs 15px.
      fontSize: {
        '3xs': ['12px', { lineHeight: '16px' }],
        '2xs': ['13px', { lineHeight: '18px' }],
        xs: ['14px', { lineHeight: '20px' }],
        sm: ['15px', { lineHeight: '22px' }],
        base: ['16px', { lineHeight: '24px' }],
        lg: ['18px', { lineHeight: '26px' }],
        xl: ['21px', { lineHeight: '28px' }],
        '2xl': ['26px', { lineHeight: '32px' }],
        '3xl': ['30px', { lineHeight: '36px' }],
      },
    },
  },
  plugins: [],
}
