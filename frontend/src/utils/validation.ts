/**
 * TallyFlow validation and smart split calculation utilities.
 * Mirrors exact backend and Streamlit business rules.
 */

export interface SmartSplitResult {
  cleared: number;
  advance: number;
  hasAdvance: boolean;
}

export function computeSmartSplit(paymentAmount: number, dueAmount: number): SmartSplitResult {
  const pay = Number(paymentAmount) || 0;
  const due = Number(dueAmount) || 0;

  if (pay <= 0 || due <= 0) {
    return {
      cleared: Math.max(0, pay),
      advance: 0,
      hasAdvance: false,
    };
  }

  const cleared = Math.min(pay, due);
  const advance = Math.max(0, pay - due);

  return {
    cleared,
    advance,
    hasAdvance: advance > 0,
  };
}

export interface ValidationResult {
  valid: boolean;
  error?: string;
}

export function validateBillInput(
  vendor: string,
  item: string,
  amount: number | string
): ValidationResult {
  if (!vendor || !vendor.trim()) {
    return { valid: false, error: 'Supplier / Vendor is required.' };
  }
  if (!item || item.trim().length < 2) {
    return { valid: false, error: 'Item description must be at least 2 characters.' };
  }
  const numAmt = typeof amount === 'number' ? amount : parseFloat(amount);
  if (isNaN(numAmt) || numAmt <= 0) {
    return { valid: false, error: 'Bill amount must be greater than ₹0.' };
  }
  return { valid: true };
}

export type PaymentMode = 'Cash' | 'UPI' | 'Bank Cheque' | 'Net Banking (NEFT)';

export function validatePaymentInstrument(
  mode: PaymentMode,
  instrumentRef: string
): ValidationResult {
  const ref = instrumentRef.trim();

  if (mode === 'UPI') {
    if (!ref) {
      return { valid: false, error: 'UPI 12-digit UTR reference is mandatory.' };
    }
    if (ref.length !== 12 || !/^[A-Za-z0-9]{12}$/.test(ref)) {
      return { valid: false, error: 'UPI UTR must be exactly 12 alphanumeric characters.' };
    }
  } else if (mode === 'Bank Cheque') {
    if (!ref) {
      return { valid: false, error: 'Cheque number or instrument reference is mandatory.' };
    }
    if (ref.length < 3) {
      return { valid: false, error: 'Cheque number must be at least 3 digits.' };
    }
  } else if (mode === 'Net Banking (NEFT)') {
    if (!ref) {
      return { valid: false, error: 'NEFT / RTGS reference number is mandatory.' };
    }
    if (ref.length < 8 || !/^[A-Za-z0-9]{8,}$/.test(ref)) {
      return { valid: false, error: 'NEFT UTR must be at least 8 alphanumeric characters.' };
    }
  }

  return { valid: true };
}
