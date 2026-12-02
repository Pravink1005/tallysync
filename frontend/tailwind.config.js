/** @type {import('tailwindcss').Config} */
/** A theme colour that also works with a tint: tf('--c') gives var(--c), and bg-x/10 gives 10% of it. */
const tf = (name) => ({ opacityValue }) =>
  opacityValue === undefined || Number.isNaN(Number(opacityValue))
    ? `var(${name})`
    : `color-mix(in srgb, var(${name}) ${Math.round(Number(opacityValue) * 1000) / 10}%, transparent)`;

export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        // Controlled via CSS variables in src/theme.css. Each one also takes a tint (bg-primary/10, border-error/30):
        // a plain var() colour cannot, so those classes used to produce no CSS at all.
        primary: {
          DEFAULT: tf('--color-primary'),
          hover: tf('--color-primary-hover'),
          light: tf('--color-primary-light'),
          accent: tf('--color-primary-accent'),
        },
        accent: { DEFAULT: tf('--color-accent') },
        // status colours: error = late / failed, success = paid / ok, warn = due soon / check, info = notes
        success: { DEFAULT: tf('--color-success') },
        error: { DEFAULT: tf('--color-error') },
        warn: { DEFAULT: tf('--color-warn') },
        info: { DEFAULT: tf('--color-info') },
        background: tf('--color-bg'),
        surface: {
          DEFAULT: tf('--color-surface'),
          raised: tf('--color-surface-raised'),
        },
        border: {
          DEFAULT: tf('--color-border'),
          subtle: tf('--color-border-subtle'),
        },
        text: {
          DEFAULT: tf('--color-text'),
          muted: tf('--color-text-muted'),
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
