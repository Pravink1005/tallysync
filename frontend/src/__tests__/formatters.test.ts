import { describe, it, expect } from 'vitest';
import { formatTallyDate, formatDisplayDate, formatINR, toInputDateFormat, calculateDaysElapsed } from '../utils/formatters';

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

describe('formatDisplayDate', () => {
  it('converts compact Tally dates (YYYYMMDD) to readable DD-MMM-YYYY', () => {
    expect(formatDisplayDate('20261101')).toBe('01-Nov-2026');
    expect(formatDisplayDate('20260415')).toBe('15-Apr-2026');
  });

  it('converts ISO dates (YYYY-MM-DD) to readable DD-MMM-YYYY', () => {
    expect(formatDisplayDate('2026-11-14')).toBe('14-Nov-2026');
  });

  it('handles empty or null values', () => {
    expect(formatDisplayDate('')).toBe('N/A');
    expect(formatDisplayDate(null)).toBe('N/A');
  });
});

describe('toInputDateFormat', () => {
  it('converts Tally YYYYMMDD to HTML5 date YYYY-MM-DD', () => {
    expect(toInputDateFormat('20261114')).toBe('2026-11-14');
  });

  it('converts DD-MM-YYYY to YYYY-MM-DD', () => {
    expect(toInputDateFormat('14-11-2026')).toBe('2026-11-14');
  });

  it('preserves existing YYYY-MM-DD', () => {
    expect(toInputDateFormat('2026-11-14')).toBe('2026-11-14');
  });
});

describe('calculateDaysElapsed', () => {
  it('calculates days between bill date and today', () => {
    const todayStr = new Date().toISOString().split('T')[0];
    expect(calculateDaysElapsed(todayStr)).toBe(0);
    expect(calculateDaysElapsed('2026-01-01')).toBeGreaterThanOrEqual(10);
  });
});

describe('formatINR', () => {
  it('formats numeric values into Indian Rupee strings with commas', () => {
    expect(formatINR(0)).toBe('₹0.00');
    expect(formatINR(-0.001)).toBe('₹0.00');   // a zero balance read back as -0.00
    expect(formatINR(1500)).toBe('₹1,500.00');
    expect(formatINR(243700)).toBe('₹2,43,700.00');
    expect(formatINR('271454')).toBe('₹2,71,454.00');
  });
});
