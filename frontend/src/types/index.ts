export type Role = 'admin' | 'customer';

export type Permission = 'add_bill' | 'pay_bill' | 'unpaid_bills' | 'all_suppliers' | 'pending' | 'reports' | 'receive_payment' | 'customers' | 'add_invoice';

export interface User {
  id?: number;
  username: string;
  role: Role;
  full_name: string;
  email?: string | null;
  assigned_companies: string[];
  permissions: string[];
  is_active: boolean;
  must_change_password: boolean;
  created_at?: string | null;
  created_by?: string | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  role: Role;
  permissions: string[];
  assigned_companies: string[];
  full_name: string;
  username: string;
  must_change_password: boolean;
}

export interface HealthStatus {
  status: string;
  tally_online: boolean;
  tally_host: string;
  tally_port: number;
  environment: string;
}

/** A Tally Prime instance found running on this PC. */
export interface TallyInstance {
  port: number;
  pid: number | null;
  exe: string;
  companies: string[];
}

/** GET/PUT /api/tally/connection */
export interface TallyConnectionStatus {
  host: string;
  port: number;
  online: boolean;
  user_chosen: boolean;
  /** 2+ Tally instances running and none chosen yet: ask the user. */
  needs_choice: boolean;
  instances: TallyInstance[];
  /** Tally running but without a usable XML port (e.g. two Tallys set to the same port). */
  blocked: { pid: number; exe: string }[];
}

export interface DebitLedgerItem {
  name: string;
  group: string;
  balance?: number;
}

export interface MastersData {
  company: string;
  vendors: string[];
  items: string[];
  banks: string[];
  cash_ledgers: string[];
  groups?: string[];
  fixed_assets?: string[];
  direct_expenses?: string[];
  indirect_expenses?: string[];
  duties_and_taxes?: string[];
  debit_ledgers?: DebitLedgerItem[];
  /** Set when Tally is offline: these are the ledgers last seen at this time. */
  as_of?: string | null;
}

export interface BillItem {
  company: string;
  vendor: string;
  ref: string;
  date: string;
  amount: number;
  original_amount: number;
  item: string;
  group?: string;
  partially_paid: boolean;
  created_at?: string;
  time?: string;
  /** Saved while Tally was offline; not in Tally yet. */
  pending?: boolean;
  /** Tally Vch No. of the bill (Journal). */
  voucher_no?: string | null;
  due_date?: string | null;
  overdue_days?: number | null;
  days_to_due?: number | null;
  is_opening?: boolean;
  billwise_off?: boolean;
}

export interface PagedBillsResponse {
  items: BillItem[];
  total: number;
  page: number;
  pages: number;
  page_size: number;
  total_amount: number;
  as_of?: string | null;
}

export interface SmartSplitInfo {
  bill_amount_cleared: number;
  advance_amount: number;
  advance_ref?: string | null;
}

export interface PaymentResponse {
  success: boolean;
  message: string;
  voucher_no?: string | null;
  smart_split: SmartSplitInfo;
  /** Saved while Tally was offline (or its bill is still waiting); posted later. */
  queued?: boolean;
  pending_id?: string | null;
  vch_type?: string | null;
  folder?: string | null;
  tally_id?: string | null;
}

export interface PaymentDisbursementDetail {
  voucher_no: string;
  date: string;
  amount: number;
  instrument: string;
  bank_account?: string | null;
  reference?: string | null;
  narration?: string | null;
  /** Payment / Receipt, or Debit Note / Credit Note (a return: settles the bill but is not money) */
  voucher_type?: string;
  is_note?: boolean;
}

export interface BillJourneyItem {
  bill_id: string;
  voucher_no: string;
  voucher_type: string;
  bill_date: string;
  bill_ref?: string | null;
  item_description: string;
  bill_amount: number;
  paid_amount: number;
  balance_amount: number;
  status: 'SETTLED' | 'PARTIALLY_PAID' | 'UNPAID';
  settled_date?: string | null;
  settlement_days?: number | null;
  payments: PaymentDisbursementDetail[];
  /** opening-balance bill, entered in the ledger in Tally */
  is_opening?: boolean;
}

export interface VendorStatementItem {
  date: string;
  voucher_type: string;
  voucher_no: string;
  reference: string;
  amount: number;
  instrument: string;
}

export interface VendorStatementResponse {
  company: string;
  vendor: string;
  total_paid: number;
  total_notes?: number;
  billwise_off?: boolean;
  total_bills?: number;
  closing_balance?: number;
  invoices?: BillJourneyItem[];
  unlinked_payments?: PaymentDisbursementDetail[];
  vouchers: VendorStatementItem[];
}

export interface AuditLogItem {
  log_id: string;
  timestamp: string;
  username: string;
  role: string;
  action: string;
  company: string;
  target_ref?: string | null;
  diff_summary?: string | null;
  status: string;
}

export interface PagedAuditLogsResponse {
  items: AuditLogItem[];
  total: number;
  page: number;
  pages: number;
  page_size: number;
}

// ---- Saved while Tally was offline (Pending screen) ----
export type PendingStatus = 'waiting' | 'posting' | 'posted' | 'failed' | 'cancelled';

export interface PendingEntry {
  id: string;
  tag: string;
  kind: 'bill' | 'payment' | 'invoice' | 'receipt';
  company: string;
  status: PendingStatus;
  error?: string | null;
  attempts: number;
  vendor: string;
  ref: string;
  date: string;
  amount: number;
  item?: string | null;
  payment_mode?: string | null;
  payload: Record<string, any>;
  tally: string;
  created_by: string;
  created_at?: string | null;
  posted_at?: string | null;
  posted_by?: string | null;
  result_message?: string | null;
}

export interface PendingSummary {
  waiting: number;
  failed: number;
  total_open: number;
  tally_online: boolean;
}

export interface PendingPostResult {
  posted: number;
  failed: number;
  remaining: number;
  stopped_offline: boolean;
  results: PendingEntry[];
}
