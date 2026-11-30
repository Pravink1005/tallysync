/**
 * PAN checks for the TDS screens. Mirrors backend/app/services/tds_pan.py:
 * AAAAA9999A with the 4th letter showing the holder type. Only format can be checked offline.
 */

export const HOLDER_TYPES: Record<string, string> = {
  P: 'Individual',
  C: 'Company',
  H: 'HUF',
  F: 'Firm / LLP',
  A: 'Association of Persons',
  B: 'Body of Individuals',
  G: 'Government',
  J: 'Artificial Juridical Person',
  L: 'Local Authority',
  T: 'Trust (AOP)',
};

export type PanStatus = 'missing' | 'invalid' | 'valid';
export type DeducteeType = 'INDIVIDUAL_HUF' | 'COMPANY_FIRM_OTHER';

export interface PanCheck {
  pan: string;
  status: PanStatus;
  holder: string;
  deducteeType: DeducteeType | null;
  message: string;
}

const PAN_RE = /^[A-Z]{3}[ABCFGHJLPT][A-Z][0-9]{4}[A-Z]$/;

export function normalizePan(pan: string | null | undefined): string {
  return String(pan ?? '').replace(/[\s-]/g, '').toUpperCase();
}

export function checkPan(input: string | null | undefined): PanCheck {
  const pan = normalizePan(input);
  if (!pan) {
    return { pan: '', status: 'missing', holder: '', deducteeType: null, message: 'No PAN. TDS is deducted at the higher rate for a payee without a PAN.' };
  }
  if (pan.length !== 10) {
    return { pan, status: 'invalid', holder: '', deducteeType: null, message: `A PAN has 10 characters; this has ${pan.length}.` };
  }
  if (!PAN_RE.test(pan)) {
    const shapeOk = /^[A-Z]{5}[0-9]{4}[A-Z]$/.test(pan);
    return {
      pan,
      status: 'invalid',
      holder: '',
      deducteeType: null,
      message: shapeOk
        ? `The 4th character '${pan[3]}' is not a valid PAN holder type (P, C, H, F, A, B, G, J, L or T).`
        : 'A PAN looks like AAAAA9999A: 5 letters, 4 digits, 1 letter.',
    };
  }
  const holder = HOLDER_TYPES[pan[3]];
  return {
    pan,
    status: 'valid',
    holder,
    deducteeType: pan[3] === 'P' || pan[3] === 'H' ? 'INDIVIDUAL_HUF' : 'COMPANY_FIRM_OTHER',
    message: `Format is valid. 4th letter '${pan[3]}': ${holder}.`,
  };
}
