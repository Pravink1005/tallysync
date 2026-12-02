/** CGST and SGST of a GST amount, in whole paise: an odd paisa goes to CGST (571.43 -> 285.72 + 285.71).
 * The server uses the same rule (bill_gst.split_paise), so a preview always shows exactly what Tally gets. */
export function splitGst(gst: number): [number, number] {
  const p = Math.round((Number(gst) || 0) * 100);
  const c = Math.ceil(p / 2);
  return [c / 100, (p - c) / 100];
}

/** The GST inside an amount that includes it, at a rate: 1,20,000 at 18% -> 18,305.08. */
export function gstInside(amount: number, rate: number): number {
  return rate > 0 ? Math.round(((amount * rate) / (100 + rate)) * 100) / 100 : 0;
}
