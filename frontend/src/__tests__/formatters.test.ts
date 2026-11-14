import { describe, it, expect } from 'vitest';
import { formatTallyDate, formatINR } from '../utils/formatters';

describe('formatTallyDate', () => {
  it('converts compact Tally ERP dates (YYYYMMDD) to DD-MM-YYYY', () => {
    expect(formatTallyDate('20260107')).toBe('07-01-2026');
    expect(formatTallyDate('20261110')).toBe('10-11-2026');
    expect(formatTallyDate('20251231')).toBe('31-12-2025');
  });

  it('converts ISO dates (YYYY-MM-DD) to DD-MM-YYYY', () => {
    expect(formatTallyDate('2026-01-07')).toBe('07-01-2026');
    expect(formatTallyDate('2026-11-13')).toBe('13-11-2026');
  });

  it('handles empty, null, or N/A values safely', () => {
    expect(formatTallyDate('')).toBe('N/A');
    expect(formatTallyDate(null)).toBe('N/A');
    expect(formatTallyDate('N/A')).toBe('N/A');
  });
});

describe('formatINR', () => {
  it('formats numeric values into Indian Rupee strings with commas', () => {
    expect(formatINR(0)).toBe('₹0.00');
    expect(formatINR(1500)).toBe('₹1,500.00');
    expect(formatINR(243700)).toBe('₹2,43,700.00');
    expect(formatINR('271454')).toBe('₹2,71,454.00');
  });
});
