import { describe, it, expect } from 'vitest';
import {
  computeSmartSplit,
  validateBillInput,
  validatePaymentInstrument,
} from '../utils/validation';

describe('Smart Split Calculation Preview', () => {
  it('splits exact payment: cleared = due, advance = 0', () => {
    const split = computeSmartSplit(1500, 1500);
    expect(split.cleared).toBe(1500);
    expect(split.advance).toBe(0);
    expect(split.hasAdvance).toBe(false);
  });

  it('splits partial payment: cleared = paid, advance = 0', () => {
    const split = computeSmartSplit(750, 1000);
    expect(split.cleared).toBe(750);
    expect(split.advance).toBe(0);
    expect(split.hasAdvance).toBe(false);
  });

  it('splits overpayment into Agst Ref and Advance', () => {
    const split = computeSmartSplit(2500, 2000);
    expect(split.cleared).toBe(2000);
    expect(split.advance).toBe(500);
    expect(split.hasAdvance).toBe(true);
  });

  it('handles zero or negative payment gracefully', () => {
    const splitZero = computeSmartSplit(0, 1000);
    expect(splitZero.cleared).toBe(0);
    expect(splitZero.advance).toBe(0);
    expect(splitZero.hasAdvance).toBe(false);

    const splitNegative = computeSmartSplit(-500, 1000);
    expect(splitNegative.cleared).toBe(0);
    expect(splitNegative.advance).toBe(0);
    expect(splitNegative.hasAdvance).toBe(false);
  });
});

describe('Add Bill Form Validation', () => {
  it('accepts valid bill inputs', () => {
    const res = validateBillInput('QA-Vendor Corp', 'IT Hardware Services', 14500.5);
    expect(res.valid).toBe(true);
    expect(res.error).toBeUndefined();
  });

  it('rejects empty vendor', () => {
    const res = validateBillInput('   ', 'Consulting', 5000);
    expect(res.valid).toBe(false);
    expect(res.error).toMatch(/Supplier \/ Vendor is required/);
  });

  it('rejects single character item name', () => {
    const res = validateBillInput('QA-Vendor', 'A', 5000);
    expect(res.valid).toBe(false);
    expect(res.error).toMatch(/Item description must be at least 2 characters/);
  });

  it('rejects zero or negative amount', () => {
    const resZero = validateBillInput('QA-Vendor', 'Services', 0);
    expect(resZero.valid).toBe(false);

    const resNeg = validateBillInput('QA-Vendor', 'Services', -100);
    expect(resNeg.valid).toBe(false);

    const resNaN = validateBillInput('QA-Vendor', 'Services', 'invalid');
    expect(resNaN.valid).toBe(false);
  });
});

describe('Payment Instrument Validation (4 Modes)', () => {
  describe('Cash Mode', () => {
    it('accepts cash without instrument reference', () => {
      const res = validatePaymentInstrument('Cash', '');
      expect(res.valid).toBe(true);
    });
  });

  describe('UPI Mode', () => {
    it('accepts valid 12-character alphanumeric UTR', () => {
      const res = validatePaymentInstrument('UPI', 'UPI123456789');
      expect(res.valid).toBe(true);
    });

    it('rejects blank UPI UTR', () => {
      const res = validatePaymentInstrument('UPI', '');
      expect(res.valid).toBe(false);
      expect(res.error).toMatch(/mandatory/);
    });

    it('rejects UPI UTR shorter than 12 chars', () => {
      const res = validatePaymentInstrument('UPI', '12345');
      expect(res.valid).toBe(false);
      expect(res.error).toMatch(/exactly 12 alphanumeric/);
    });

    it('rejects UPI UTR longer than 12 chars', () => {
      const res = validatePaymentInstrument('UPI', '123456789012345');
      expect(res.valid).toBe(false);
      expect(res.error).toMatch(/exactly 12 alphanumeric/);
    });

    it('rejects UPI UTR with special characters', () => {
      const res = validatePaymentInstrument('UPI', 'UPI@98765432');
      expect(res.valid).toBe(false);
      expect(res.error).toMatch(/exactly 12 alphanumeric/);
    });
  });

  describe('Bank Cheque Mode', () => {
    it('accepts valid cheque number', () => {
      const res = validatePaymentInstrument('Bank Cheque', 'CHQ-889123');
      expect(res.valid).toBe(true);
    });

    it('rejects empty cheque reference', () => {
      const res = validatePaymentInstrument('Bank Cheque', '  ');
      expect(res.valid).toBe(false);
      expect(res.error).toMatch(/mandatory/);
    });

    it('rejects too short cheque number', () => {
      const res = validatePaymentInstrument('Bank Cheque', '12');
      expect(res.valid).toBe(false);
    });
  });

  describe('Net Banking (NEFT/RTGS) Mode', () => {
    it('accepts valid NEFT UTR with 8 or more characters', () => {
      const res8 = validatePaymentInstrument('Net Banking (NEFT)', 'NEFT1234');
      expect(res8.valid).toBe(true);

      const res16 = validatePaymentInstrument('Net Banking (NEFT)', 'AXISN00123456789');
      expect(res16.valid).toBe(true);
    });

    it('rejects blank NEFT reference', () => {
      const res = validatePaymentInstrument('Net Banking (NEFT)', '');
      expect(res.valid).toBe(false);
      expect(res.error).toMatch(/mandatory/);
    });

    it('rejects NEFT reference with less than 8 characters', () => {
      const res = validatePaymentInstrument('Net Banking (NEFT)', 'NEFT12');
      expect(res.valid).toBe(false);
      expect(res.error).toMatch(/at least 8 alphanumeric/);
    });

    it('rejects NEFT reference with invalid characters', () => {
      const res = validatePaymentInstrument('Net Banking (NEFT)', 'NEFT-12345');
      expect(res.valid).toBe(false);
    });
  });
});
