/**
 * Formatting utilities for TallyFlow.
 * Handles Tally ERP dates (YYYYMMDD), ISO dates (YYYY-MM-DD), and Indian Rupee currency.
 */

/**
 * Converts raw Tally dates (e.g. "20260107") or ISO dates ("2026-01-07")
 * to standard Indian accounting format "DD-MM-YYYY" (e.g. "07-01-2026").
 */
export function formatTallyDate(dateStr?: any): string {
  if (dateStr === null || dateStr === undefined) {
    return 'N/A';
  }

  const clean = String(dateStr).trim();
  if (clean === '' || clean.toUpperCase() === 'N/A') {
    return 'N/A';
  }

  // Pattern 1: 8-digit compact Tally date YYYYMMDD (e.g. "20260107")
  if (/^\d{8}$/.test(clean)) {
    const y = clean.substring(0, 4);
    const m = clean.substring(4, 6);
    const d = clean.substring(6, 8);
    return `${d}-${m}-${y}`;
  }

  // Pattern 2: ISO date YYYY-MM-DD (e.g. "2026-01-07")
  if (/^\d{4}-\d{2}-\d{2}$/.test(clean)) {
    const [y, m, d] = clean.split('-');
    return `${d}-${m}-${y}`;
  }

  // Fallback: return as-is
  return clean;
}

/**
 * Formats a numeric value into standard Indian Currency string "₹XX,XX,XXX.XX"
 */
export function formatINR(amount: number | string | null | undefined): string {
  const num = typeof amount === 'number' ? amount : parseFloat(String(amount || 0));
  if (isNaN(num)) return '₹0.00';
  return '₹' + num.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}
