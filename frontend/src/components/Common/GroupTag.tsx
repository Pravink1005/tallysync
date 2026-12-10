import React from 'react';

/** The Tally group of a ledger, shown beside its name in a voucher preview. */
export const GroupTag: React.FC<{ group: string }> = ({ group }) =>
  group ? <span className="shrink-0 text-3xs font-bold text-primary bg-primary/10 px-1.5 py-0.5 rounded" data-testid="group-tag">{group}</span> : null;

/** The group Tally has this ledger under (any spelling of the case), else `fallback`. */
export const groupFor = (groups: Record<string, string> | undefined, ledger: string, fallback = '') =>
  Object.entries(groups || {}).find(([n]) => n.toLowerCase() === ledger.trim().toLowerCase())?.[1] || fallback;
