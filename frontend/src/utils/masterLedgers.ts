/** Tally groups and their usual ledgers, from the accountant's list (Master Split.xlsx).
 *  Not here: banks and cash (Add Bank), customers and suppliers (paid against their invoice / bill). */
export const MASTER_LEDGERS: Record<string, string[]> = {
  'Branch / Divisions': ['Head Office', 'Branch - Mumbai', 'Branch - Delhi', 'Division - Retail', 'Division - Wholesale'],
  'Capital Account': ['Proprietor\'s Capital', 'Partner A Capital', 'Partner B Capital', 'Drawings', 'Share Capital'],
  'Reserves & Surplus': ['General Reserve', 'Retained Earnings', 'Profit & Loss A/c', 'Capital Reserve', 'Share Premium'],
  'Current Assets': ['Prepaid Expenses', 'Advance Tax', 'TDS Receivable', 'GST Input Credit', 'Accrued Income'],
  'Deposits (Asset)': ['Security Deposit - Rent', 'Electricity Deposit', 'Telephone Deposit', 'Fixed Deposit'],
  'Loans & Advances (Asset)': ['Staff Advances', 'Advance to Suppliers', 'Loan to Employees', 'Loan to Related Party'],
  'Stock-in-Hand': ['Raw Materials', 'Work-in-Progress', 'Finished Goods', 'Closing Stock'],
  'Current Liabilities': ['Outstanding Expenses', 'Salary Payable', 'Audit Fee Payable', 'Advances from Customers'],
  'Duties & Taxes': ['CGST Payable', 'SGST Payable', 'IGST Payable', 'TDS Payable', 'Input CGST', 'Input SGST', 'Input IGST', 'Professional Tax'],
  'Provisions': ['Provision for Income Tax', 'Provision for Gratuity', 'Provision for Bonus', 'Provision for Audit Fees'],
  'Direct Expenses': ['Freight Inward', 'Carriage Inward', 'Wages', 'Factory Power & Fuel', 'Import Duty'],
  'Direct Incomes': ['Commission Received (Direct)', 'Job Work Income', 'Service Income'],
  'Fixed Assets': ['Land & Building', 'Plant & Machinery', 'Furniture & Fixtures', 'Computers', 'Vehicles', 'Office Equipment'],
  'Indirect Expenses': ['Salaries', 'Rent', 'Electricity', 'Telephone', 'Office Expenses', 'Printing & Stationery', 'Depreciation', 'Bank Charges', 'Audit Fees', 'Travelling Expenses'],
  'Indirect Incomes': ['Interest Received', 'Discount Received', 'Rent Received', 'Commission Received', 'Misc. Income'],
  'Investments': ['Mutual Funds', 'Shares - Listed', 'Government Bonds', 'Fixed Deposits (Long-term)'],
  'Loans (Liability)': ['Term Loan', 'Vehicle Loan', 'Loan from Directors'],
  'Secured Loans': ['Term Loan - HDFC', 'Home Loan', 'Vehicle Loan - Axis'],
  'Unsecured Loans': ['Loan from Director', 'Loan from Relatives', 'Inter-Corporate Loan'],
  'Misc. Expenses (ASSET)': ['Preliminary Expenses', 'Preoperative Expenses', 'Deferred Revenue Expenditure'],
  'Purchase Accounts': ['Purchase - Local', 'Purchase - Interstate', 'Purchase - Imports', 'Purchase Returns'],
  'Sales Accounts': ['Sales - Local', 'Sales - Interstate', 'Sales - Exports', 'Sales Returns'],
  'Suspense A/c': ['Suspense A/c', 'Opening Difference'],
};

export const MASTER_GROUPS = Object.keys(MASTER_LEDGERS);

import { groupFor } from '../components/Common/GroupTag';

/** Groups managed by dedicated controls (Add Bank, Contra, Customer/Supplier bills) — never created under direct/bank posting. */
export const BLOCKED_ENTRY_GROUPS = new Set([
  'bank accounts', 'bank od a/c', 'bank occ a/c', 'cash-in-hand', 'sundry debtors', 'sundry creditors',
]);

export const sameMasterName = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** Shared group/ledger resolution, filtering and new-group validation for DirectEntryForm and BankReconcile PostModal. */
export function resolveEntryGroupState(opts: {
  ledger: string;
  group: string;
  allLedgers?: string[];
  ledgerGroups?: Record<string, string>;
  entryGroups?: string[];
  allGroups?: string[];
  excludedLedgers?: Set<string>;
  fallbackLedger?: string;
}) {
  const skip = opts.excludedLedgers || new Set<string>();
  const ledgers = (opts.allLedgers || []).filter((n) => !skip.has(n.toLowerCase()));
  const typedName = opts.ledger.trim();
  const effectiveName = typedName || (opts.fallbackLedger || '').trim();
  const mastersLoaded = opts.allLedgers !== undefined;
  const have = new Set((opts.allLedgers || []).map((n) => n.toLowerCase()));
  const isNew = !!effectiveName && mastersLoaded && !have.has(effectiveName.toLowerCase());
  const inTally = effectiveName && !isNew ? groupFor(opts.ledgerGroups, effectiveName) : '';
  const groups = [
    ...MASTER_GROUPS,
    ...(opts.entryGroups || []).filter((g) => !MASTER_GROUPS.some((x) => sameMasterName(x, g))),
  ];
  const shownGroup = opts.group.trim();
  const knownGroup = groups.find((g) => sameMasterName(g, shownGroup)) || '';
  const blockedGroup = isNew && !!shownGroup && (
    BLOCKED_ENTRY_GROUPS.has(shownGroup.toLowerCase())
    || ((opts.allGroups || []).some((g) => sameMasterName(g, shownGroup)) && !knownGroup)
  );
  const finalGroup = knownGroup || shownGroup;
  const effectiveGroup = inTally || finalGroup;
  const making = !!finalGroup && !knownGroup && !inTally && !blockedGroup;
  const usual = (knownGroup ? MASTER_LEDGERS[knownGroup] || [] : MASTER_GROUPS.flatMap((g) => MASTER_LEDGERS[g]))
    .filter((n) => !have.has(n.toLowerCase()) && !skip.has(n.toLowerCase()));
  const offered = [
    ...new Set([
      ...(knownGroup ? ledgers.filter((n) => sameMasterName(groupFor(opts.ledgerGroups, n), knownGroup)) : ledgers),
      ...usual,
    ]),
  ];
  return {
    name: effectiveName,
    typedName,
    isNew,
    inTally,
    groups,
    knownGroup,
    blockedGroup,
    finalGroup,
    effectiveGroup,
    making,
    offered,
  };
}

/** The group a ledger of the list belongs to ('' when it is not in the list). */
export const masterGroupOf = (ledger: string) => {
  const q = ledger.trim().toLowerCase();
  return MASTER_GROUPS.find((g) => MASTER_LEDGERS[g].some((l) => l.toLowerCase() === q)) || '';
};
