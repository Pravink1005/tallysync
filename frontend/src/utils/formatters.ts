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
 * Formats any Tally (YYYYMMDD) or ISO (YYYY-MM-DD) date into readable "DD-MMM-YYYY" (e.g. "01-Nov-2026")
 */
export function formatDisplayDate(dateStr?: any): string {
  if (dateStr === null || dateStr === undefined) return 'N/A';
  const clean = String(dateStr).trim().replace(/-/g, '').replace(/\//g, '');
  if (/^\d{8}$/.test(clean)) {
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const y = clean.substring(0, 4);
    const m = parseInt(clean.substring(4, 6), 10) - 1;
    const d = clean.substring(6, 8);
    if (m >= 0 && m < 12) {
      return `${d}-${months[m]}-${y}`;
    }
  }
  return formatTallyDate(dateStr);
}

/**
 * Normalizes any Tally ERP date (YYYYMMDD) or Indian date (DD-MM-YYYY)
 * to standard HTML5 input date format "YYYY-MM-DD".
 */
export function toInputDateFormat(dateStr?: any): string {
  if (!dateStr) return '';
  const clean = String(dateStr).trim();
  if (!clean || clean.toUpperCase() === 'N/A') return '';

  // Pattern 1: ISO YYYY-MM-DD
  if (/^\d{4}-\d{2}-\d{2}$/.test(clean)) {
    return clean;
  }

  // Pattern 2: Tally compact YYYYMMDD
  if (/^\d{8}$/.test(clean)) {
    const y = clean.substring(0, 4);
    const m = clean.substring(4, 6);
    const d = clean.substring(6, 8);
    return `${y}-${m}-${d}`;
  }

  // Pattern 3: Indian format DD-MM-YYYY or DD/MM/YYYY
  const parts = clean.split(/[-/]/);
  if (parts.length === 3) {
    if (parts[0].length === 2 && parts[2].length === 4) {
      return `${parts[2]}-${parts[1].padStart(2, '0')}-${parts[0].padStart(2, '0')}`;
    }
  }

  return '';
}

/**
 * Calculates days elapsed between a bill date and today for aging calculation.
 */
export function calculateDaysElapsed(dateStr?: any): number | null {
  if (!dateStr) return null;
  const iso = toInputDateFormat(dateStr);
  if (!iso) return null;
  try {
    const [y, m, d] = iso.split('-').map(Number);
    const billDate = new Date(y, m - 1, d);
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    billDate.setHours(0, 0, 0, 0);
    const diffTime = today.getTime() - billDate.getTime();
    const diffDays = Math.round(diffTime / (1000 * 60 * 60 * 24));
    return diffDays >= 0 ? diffDays : 0;
  } catch {
    return null;
  }
}

/**
 * Formats a numeric value into standard Indian Currency string "₹XX,XX,XXX.XX"
 */
export function formatINR(amount: number | string | null | undefined): string {
  const num = typeof amount === 'number' ? amount : parseFloat(String(amount || 0));
  if (isNaN(num)) return '₹0.00';
  return '₹' + (Math.abs(num) < 0.005 ? 0 : num).toLocaleString('en-IN', {   // never '₹-0.00'
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}
