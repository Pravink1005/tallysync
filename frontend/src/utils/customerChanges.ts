import { api } from '../services/api';
import type { ReceiptValues } from '../components/Customers/ReceiptEditModal';

/** The server's reason as plain text (a string, or the message inside an object). */
export const apiError = (e: any, fallback: string): string => {
  const d = e?.response?.data?.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) return d.map((x: { msg?: string }) => x.msg).filter(Boolean).join(' ') || fallback;
  return d?.message || fallback;
};

export const editInvoiceUrl = (company: string, customer: string, ref: string) =>
  `/add-invoice?edit=${encodeURIComponent(ref)}&customer=${encodeURIComponent(customer)}&company=${encodeURIComponent(company)}`;

export const deleteInvoice = async (company: string, customer: string, ref: string, reason: string) =>
  (await api.delete('/customers/invoices', { data: { company, customer, ref, reason } })).data;

export const deleteReceipt = async (company: string, customer: string, masterId: string, reason: string) =>
  (await api.delete('/customers/receipts', { data: { company, customer, master_id: masterId, reason } })).data;

export const deletePayment = async (company: string, vendor: string, masterId: string, reason: string) =>
  (await api.delete('/payments', { data: { company, vendor, master_id: masterId, reason } })).data;

/** Change a supplier payment in Tally (the supplier and the bill stay). */
export const editPayment = async (company: string, vendor: string, masterId: string, v: ReceiptValues, instrumentDate = '') =>
  (await api.put('/payments', {
    company, vendor, master_id: masterId, payment_mode: v.receipt_mode, payment_date: v.receipt_date,
    amount: parseFloat(v.amount), bank_account: v.receipt_mode === 'Cash' ? null : v.bank_account || null,
    instrument_ref: v.receipt_mode === 'Cash' ? null : v.instrument_ref || null,
    instrument_date: v.receipt_mode === 'Bank Cheque' ? instrumentDate || v.receipt_date : null,
  })).data;

/** Change a receipt in Tally (the customer and the invoice stay). */
export const editReceipt = async (company: string, customer: string, masterId: string, against: string, v: ReceiptValues) =>
  (await api.put('/customers/receipts', {
    company, customer, master_id: masterId, invoice_ref: against, receipt_mode: v.receipt_mode, receipt_date: v.receipt_date,
    amount: parseFloat(v.amount), bank_account: v.receipt_mode === 'Cash' ? null : v.bank_account || null,
    instrument_ref: v.receipt_mode === 'Cash' ? null : v.instrument_ref || null,
  })).data;
