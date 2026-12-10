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

/** The group a ledger of the list belongs to ('' when it is not in the list). */
export const masterGroupOf = (ledger: string) => {
  const q = ledger.trim().toLowerCase();
  return MASTER_GROUPS.find((g) => MASTER_LEDGERS[g].some((l) => l.toLowerCase() === q)) || '';
};
