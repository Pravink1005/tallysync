import React from 'react';
import { Plus, Trash2 } from 'lucide-react';

/** One line of a bill with several items / GST rates. The amount is BEFORE GST. */
export interface BillLineDraft { item: string; group: string; amount: string; rate: string }

export const GST_RATES = ['0', '5', '12', '18', '28'];
export const emptyLine = (group = 'Fixed Assets'): BillLineDraft => ({ item: '', group, amount: '', rate: '18' });
const money2 = (n: number) => Math.round(n * 100) / 100;
export const lineGst = (l: BillLineDraft) => money2(((parseFloat(l.amount) || 0) * (parseFloat(l.rate) || 0)) / 100);

/** Before GST, GST and total of the lines. */
export function lineTotals(lines: BillLineDraft[]) {
  const base = money2(lines.reduce((s, l) => s + (parseFloat(l.amount) || 0), 0));
  const gst = money2(lines.reduce((s, l) => s + lineGst(l), 0));
  return { base, gst, total: money2(base + gst) };
}

/** What is wrong with the lines, '' when they can be posted. */
export function linesProblem(lines: BillLineDraft[]): string {
  if (lines.length < 2) return 'Add at least two lines, or switch back to one item.';
  for (const [i, l] of lines.entries()) {
    if (l.item.trim().length < 2) return `Line ${i + 1}: type the item (at least 2 letters).`;
    if (!l.group.trim()) return `Line ${i + 1}: choose the Tally group.`;
    if (!((parseFloat(l.amount) || 0) > 0)) return `Line ${i + 1}: type the amount before GST.`;
  }
  return '';
}

export const toPayload = (lines: BillLineDraft[]) =>
  lines.map((l) => ({ item: l.item.trim(), group: l.group.trim() || 'Fixed Assets', amount: parseFloat(l.amount), gst_rate: parseFloat(l.rate) || 0 }));

interface Props { lines: BillLineDraft[]; onChange: (l: BillLineDraft[]) => void; items: string[]; groups: string[] }

const cell = 'w-full bg-background border border-border text-text text-xs rounded py-2 px-2 focus:outline-none focus:border-primary';
const inr = (n: number) => `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** The lines of a bill: item, Tally group, amount before GST and GST rate, with the totals under them. */
export const BillLines: React.FC<Props> = ({ lines, onChange, items, groups }) => {
  const set = (i: number, k: keyof BillLineDraft, v: string) => onChange(lines.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
  const t = lineTotals(lines);
  return (
    <div className="space-y-2" data-testid="bill-lines">
      <datalist id="bill-line-items">{items.map((x) => <option key={x} value={x} />)}</datalist>
      <datalist id="bill-line-groups">{groups.map((x) => <option key={x} value={x} />)}</datalist>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="text-2xs uppercase tracking-wider text-text-muted">
            <tr><th className="text-left font-bold pb-1 pr-2">Item / expense</th><th className="text-left font-bold pb-1 pr-2">Tally group</th>
              <th className="text-right font-bold pb-1 pr-2">Amount before GST</th><th className="text-left font-bold pb-1 pr-2">GST</th>
              <th className="text-right font-bold pb-1 pr-2">GST ₹</th><th /></tr>
          </thead>
          <tbody>
            {lines.map((l, i) => (
              <tr key={i} data-testid="bill-line">
                <td className="pr-2 py-1 min-w-[140px]"><input list="bill-line-items" aria-label={`Line ${i + 1} item`} value={l.item} onChange={(e) => set(i, 'item', e.target.value)} placeholder="e.g. Steel rods" className={cell} /></td>
                <td className="pr-2 py-1 min-w-[130px]"><input list="bill-line-groups" aria-label={`Line ${i + 1} group`} value={l.group} onChange={(e) => set(i, 'group', e.target.value)} className={cell} /></td>
                <td className="pr-2 py-1 w-32"><input type="number" min="0.01" step="0.01" aria-label={`Line ${i + 1} amount`} value={l.amount} onChange={(e) => set(i, 'amount', e.target.value)} placeholder="0.00" className={`${cell} text-right font-mono font-bold`} /></td>
                <td className="pr-2 py-1 w-20">
                  <select aria-label={`Line ${i + 1} GST`} value={l.rate} onChange={(e) => set(i, 'rate', e.target.value)} className={cell}>
                    {GST_RATES.map((r) => <option key={r} value={r}>{r === '0' ? 'None' : `${r}%`}</option>)}
                  </select></td>
                <td className="pr-2 py-1 text-right font-mono text-text-muted whitespace-nowrap">{inr(lineGst(l))}</td>
                <td className="py-1 w-8">
                  <button type="button" onClick={() => onChange(lines.filter((_, j) => j !== i))} disabled={lines.length <= 2} aria-label={`Remove line ${i + 1}`}
                    className="p-1.5 rounded text-text-muted hover:text-error hover:bg-surface-raised disabled:opacity-30"><Trash2 className="w-3.5 h-3.5" /></button></td>
              </tr>))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" onClick={() => onChange([...lines, emptyLine(lines[lines.length - 1]?.group)])} disabled={lines.length >= 50}
          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-primary/40 text-primary text-xs font-bold hover:bg-primary/10 disabled:opacity-50">
          <Plus className="w-3.5 h-3.5" /> Add a line</button>
        <div className="text-xs text-text-muted" data-testid="bill-lines-total">
          {inr(t.base)} + GST {inr(t.gst)} = <b className="text-text font-mono">{inr(t.total)}</b></div>
      </div>
    </div>
  );
};
