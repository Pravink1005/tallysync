/** Creating a bank ledger in Tally: an administrator (or a user given ALL), the same rule as the server. */
export const canAddBank = (user?: { role?: string; permissions?: string[] } | null): boolean =>
  user?.role === 'admin' || !!user?.permissions?.includes('ALL');
