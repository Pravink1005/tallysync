import { describe, it, expect } from 'vitest';
import { checkPan, normalizePan } from '../utils/pan';

describe('checkPan (mirrors the backend rules)', () => {
  it.each([
    ['ABCPE1234F', 'valid', 'INDIVIDUAL_HUF'],
    ['abcpe1234f', 'valid', 'INDIVIDUAL_HUF'],
    [' AAACA 1234-B ', 'valid', 'COMPANY_FIRM_OTHER'],
    ['AAAHA1234B', 'valid', 'INDIVIDUAL_HUF'],
    ['AAAFA1234B', 'valid', 'COMPANY_FIRM_OTHER'],
    ['', 'missing', null],
    ['ABCDE1234', 'invalid', null],
    ['ABCDE12345F', 'invalid', null],
    ['ABCXE1234F', 'invalid', null],
    ['12345ABCDE', 'invalid', null],
    ['ABCPE12345', 'invalid', null],
  ])('%s -> %s', (input, status, deductee) => {
    const r = checkPan(input);
    expect(r.status).toBe(status);
    expect(r.deducteeType).toBe(deductee);
    expect(r.message.length).toBeGreaterThan(0);
  });

  it('normalises case, spaces and dashes, and copes with null / undefined', () => {
    expect(normalizePan(' ab-cp e1234f ')).toBe('ABCPE1234F');
    expect(checkPan(null).status).toBe('missing');
    expect(checkPan(undefined).status).toBe('missing');
    expect(checkPan('ABCPE1234F').holder).toBe('Individual');
  });

  it('says why a PAN is wrong', () => {
    expect(checkPan('ABCXE1234F').message).toContain('4th character');
    expect(checkPan('ABC').message).toContain('10 characters');
    expect(checkPan('12345ABCDE').message).toContain('AAAAA9999A');
  });
});
