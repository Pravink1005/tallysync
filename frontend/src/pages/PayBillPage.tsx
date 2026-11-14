import React, { useState, useEffect, useMemo, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  IndianRupee,
  CreditCard,
  Building2,
  Calendar,
  Layers,
  PlusCircle,
  CheckCircle2,
  X,
  Search,
  Check,
  ChevronDown,
  Sparkles,
  FileText,
  Clock,
  ArrowRight,
  ShieldCheck,
  Zap,
  GitCommit,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import api from '../services/api';
import { MastersData, PagedBillsResponse, BillItem } from '../types';

export const PayBillPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { selectedCompany, setSelectedCompany } = useAuth();
  const { success, error } = useToast();

  const todayStr = new Date().toISOString().split('T')[0];

  // Helper to normalize invoice references for robust fuzzy matching (strips leading # and whitespace)
  const normalizeRef = (r: string) => r.trim().replace(/^#+/, '').trim().toLowerCase();

  // Form states
  const [selectedBillRef, setSelectedBillRef] = useState(
    searchParams.get('ref')?.replace(/^#+/, '').trim() || ''
  );
  const [billSearchInput, setBillSearchInput] = useState(
    searchParams.get('ref')?.replace(/^#+/, '').trim() || ''
  );
  const [vendor, setVendor] = useState(searchParams.get('vendor') || '');
  const [amount, setAmount] = useState(searchParams.get('amount') || '');
  const [paymentMode, setPaymentMode] = useState<'Cash' | 'UPI' | 'Bank Cheque' | 'Net Banking (NEFT)'>('UPI');
  const [bankAccount, setBankAccount] = useState('Canara Bank');
  const [instrumentRef, setInstrumentRef] = useState('');
  const [paymentDate, setPaymentDate] = useState(todayStr);

  // Auto-detection flag
  const [autoDetectedCompany, setAutoDetectedCompany] = useState<string | null>(null);

  // Bill dropdown suggestion open state
  const [isBillDropdownOpen, setIsBillDropdownOpen] = useState(false);
  const billDropdownRef = useRef<HTMLDivElement>(null);

  // React to URL search parameter changes (e.g. clicking 'Settle' from Unpaid Bills)
  useEffect(() => {
    const qRef = searchParams.get('ref');
    const qVendor = searchParams.get('vendor');
    const qAmount = searchParams.get('amount');
    const qCompany = searchParams.get('company');

    if (qRef) {
      const clean = qRef.trim().replace(/^#+/, '');
      setSelectedBillRef(clean);
      setBillSearchInput(clean);
    }
    if (qVendor) setVendor(qVendor);
    if (qAmount) setAmount(qAmount);
    if (qCompany) {
      setSelectedCompany(qCompany);
      setAutoDetectedCompany(qCompany);
    }
  }, [searchParams, setSelectedCompany]);

  // Add Bank Modal state
  const [isAddBankOpen, setIsAddBankOpen] = useState(false);
  const [newBankName, setNewBankName] = useState('');
  const [isAddingBank, setIsAddingBank] = useState(false);

  // Payment Success Dialog state
  const [paymentResult, setPaymentResult] = useState<{
    vendor: string;
    ref: string;
    amount: number;
    mode: string;
    clearedAmount: number;
    advanceAmount: number;
    company: string;
    voucherNo?: string;
  } | null>(null);

  // Close bill dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (billDropdownRef.current && !billDropdownRef.current.contains(e.target as Node)) {
        setIsBillDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // URL query parameter for company
  const queryCompany = searchParams.get('company');
  useEffect(() => {
    if (queryCompany && queryCompany !== selectedCompany) {
      setSelectedCompany(queryCompany);
    }
  }, [queryCompany]);

  // Fetch loaded companies for selector
  const { data: companiesData } = useQuery<string[]>({
    queryKey: ['companies'],
    queryFn: async () => {
      const res = await api.get<any>('/companies');
      if (Array.isArray(res.data)) return res.data;
      if (res.data && Array.isArray(res.data.companies)) return res.data.companies;
      return [];
    },
    staleTime: 10000,
  });
  const companies: string[] = Array.isArray(companiesData)
    ? companiesData
    : (companiesData && Array.isArray((companiesData as any).companies)
        ? (companiesData as any).companies
        : []);

  // Automatically sync selectedCompany with first valid company on this PC
  useEffect(() => {
    if (companies && companies.length > 0) {
      if (!selectedCompany || !companies.includes(selectedCompany)) {
        setSelectedCompany(companies[0]);
      }
    }
  }, [companies, selectedCompany, setSelectedCompany]);

  // Fetch unpaid bills ACROSS ALL OPEN COMPANIES (No company filter = multi-company scan)
  const { data: allUnpaidData, isLoading: isBillsLoading } = useQuery<PagedBillsResponse>({
    queryKey: ['unpaid_bills', 'ALL_OPEN_COMPANIES'],
    queryFn: async () => {
      const res = await api.get<PagedBillsResponse>('/bills/unpaid?page=1&page_size=1000');
      return res.data;
    },
    staleTime: 15000,
  });
  const allBills = allUnpaidData?.items || [];

  // Fetch masters (banks) for selected company
  const { data: masters } = useQuery<MastersData>({
    queryKey: ['masters', selectedCompany],
    queryFn: async () => {
      const res = await api.get<MastersData>(`/masters?company=${encodeURIComponent(selectedCompany)}`);
      return res.data;
    },
    staleTime: 20000,
  });

  // Filter bills matching the typed bill search input
  const matchingBills = useMemo(() => {
    const q = normalizeRef(billSearchInput);
    if (!q) return allBills.slice(0, 10);
    return allBills.filter(
      (b) =>
        normalizeRef(b.ref).includes(q) ||
        b.vendor.toLowerCase().includes(q) ||
        (b.company && b.company.toLowerCase().includes(q))
    );
  }, [allBills, billSearchInput]);

  // Exact matched bill
  const matchedBill = useMemo<BillItem | undefined>(() => {
    const q = normalizeRef(selectedBillRef || billSearchInput);
    if (!q) return undefined;
    return allBills.find(
      (b) => normalizeRef(b.ref) === q
    );
  }, [selectedBillRef, billSearchInput, allBills]);

  // When matchedBill is found (upon typing, allBills load, or settle click), auto-fill vendor, amount, company!
  useEffect(() => {
    if (matchedBill) {
      if (!vendor || vendor !== matchedBill.vendor) {
        setVendor(matchedBill.vendor);
      }
      if (!amount || parseFloat(amount) === 0) {
        setAmount(matchedBill.amount.toString());
      }
      if (matchedBill.company && matchedBill.company !== selectedCompany) {
        setSelectedCompany(matchedBill.company);
        setAutoDetectedCompany(matchedBill.company);
      } else if (matchedBill.company) {
        setAutoDetectedCompany(matchedBill.company);
      }
    }
  }, [matchedBill]);

  // Function to select and auto-fill a bill
  const handleSelectBill = (b: BillItem) => {
    const cleanRef = b.ref.replace(/^#+/, '').trim();
    setSelectedBillRef(cleanRef);
    setBillSearchInput(cleanRef);
    setVendor(b.vendor);
    setAmount(b.amount.toString());
    setIsBillDropdownOpen(false);

    // Auto-detect and switch target company!
    if (b.company && b.company !== selectedCompany) {
      setSelectedCompany(b.company);
      setAutoDetectedCompany(b.company);
      success('Company Auto-Detected', `Switched target company to '${b.company}' for Bill #${cleanRef}.`);
    } else {
      setAutoDetectedCompany(b.company || selectedCompany);
    }
  };

  // Function when user types directly into bill number box
  const handleBillInputChange = (val: string) => {
    setBillSearchInput(val);
    setIsBillDropdownOpen(true);

    const norm = normalizeRef(val);
    if (!norm) {
      setSelectedBillRef('');
      setAutoDetectedCompany(null);
      return;
    }

    // Check if what they typed matches an unpaid bill ref
    const exactMatch = allBills.find(
      (b) => normalizeRef(b.ref) === norm
    );
    if (exactMatch) {
      handleSelectBill(exactMatch);
    } else {
      // Keep typed bill ref active so payment is disbursed against this invoice number
      setSelectedBillRef(val.trim().replace(/^#+/, ''));
    }
  };

  // Clear bill selection
  const handleClearBill = () => {
    setSelectedBillRef('');
    setBillSearchInput('');
    setVendor('');
    setAmount('');
    setAutoDetectedCompany(null);
    setIsBillDropdownOpen(false);
  };

  // Live Smart Split calculations
  const splitPreview = useMemo(() => {
    const payAmt = parseFloat(amount) || 0;
    if (!matchedBill || payAmt <= 0) {
      return null;
    }
    const dueAmt = matchedBill.amount;
    const cleared = Math.min(payAmt, dueAmt);
    const advance = Math.max(0, payAmt - dueAmt);
    return {
      cleared,
      advance,
      hasAdvance: advance > 0,
    };
  }, [matchedBill, amount]);

  // Record Payment Mutation
  const recordPaymentMutation = useMutation({
    mutationFn: async () => {
      return api.post('/payments', {
        company: selectedCompany,
        ref: selectedBillRef || undefined,
        vendor: vendor.trim(),
        payment_mode: paymentMode,
        payment_date: paymentDate,
        amount: parseFloat(amount),
        bank_account: paymentMode !== 'Cash' ? bankAccount : undefined,
        instrument_ref: paymentMode !== 'Cash' ? instrumentRef.trim() : undefined,
      });
    },
    onSuccess: (res) => {
      const data = res.data;
      setPaymentResult({
        vendor: vendor.trim(),
        ref: selectedBillRef || 'General Advance',
        amount: parseFloat(amount),
        mode: paymentMode,
        clearedAmount: data.smart_split?.bill_amount_cleared ?? parseFloat(amount),
        advanceAmount: data.smart_split?.advance_amount ?? 0,
        company: selectedCompany,
        voucherNo: data.voucher_no,
      });
      // Invalidate cache
      queryClient.invalidateQueries({ queryKey: ['unpaid_bills'] });
      queryClient.invalidateQueries({ queryKey: ['statement'] });
      queryClient.invalidateQueries({ queryKey: ['audit_logs'] });
      // Reset form
      setSelectedBillRef('');
      setBillSearchInput('');
      setVendor('');
      setAmount('');
      setInstrumentRef('');
      setAutoDetectedCompany(null);
      success('Payment Recorded', `Payment recorded in ${selectedCompany} in Tally Prime!`);
    },
    onError: (err: any) => {
      const msg = err.response?.data?.detail || 'Failed to record payment in Tally Prime.';
      error('Payment Failed', msg);
    },
  });

  // Handle Add Bank Ledger
  const handleAddBank = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newBankName.trim()) return;

    setIsAddingBank(true);
    try {
      await api.post('/masters/banks', {
        company: selectedCompany,
        bank_name: newBankName.trim(),
      });
      success('Bank Ledger Created', `Bank '${newBankName}' created in Tally Prime.`);
      queryClient.invalidateQueries({ queryKey: ['masters'] });
      setBankAccount(newBankName.trim());
      setNewBankName('');
      setIsAddBankOpen(false);
    } catch {
      // Toast handled by api interceptor
    } finally {
      setIsAddingBank(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();

    if (!vendor.trim()) {
      error('Vendor Required', 'Please enter or select the payee vendor.');
      return;
    }
    const numAmt = parseFloat(amount);
    if (isNaN(numAmt) || numAmt <= 0) {
      error('Invalid Amount', 'Please enter a valid disbursement amount greater than ₹0.');
      return;
    }

    // Backend-matching instrument validations
    const inst = instrumentRef.trim();
    if (paymentMode === 'UPI') {
      if (!inst) {
        error('UTR Mandatory', 'UPI Reference / UTR Number is mandatory.');
        return;
      }
      if (inst.length !== 12 || !/^[A-Za-z0-9]+$/.test(inst)) {
        error('Invalid UPI UTR', `UPI UTR must be exactly 12 alphanumeric characters (received ${inst.length}).`);
        return;
      }
    } else if (paymentMode === 'Net Banking (NEFT)') {
      if (!inst) {
        error('UTR Mandatory', 'NEFT/RTGS Bank Reference is mandatory.');
        return;
      }
      if (inst.length < 8) {
        error('Invalid NEFT Ref', `NEFT Reference must be at least 8 alphanumeric characters.`);
        return;
      }
    } else if (paymentMode === 'Bank Cheque') {
      if (!inst) {
        error('Cheque Number Mandatory', 'Please provide the Cheque Number.');
        return;
      }
    }

    recordPaymentMutation.mutate();
  };

  const parsedAmount = parseFloat(amount) || 0;

  // Other unpaid bills for the active vendor
  const vendorOtherBills = useMemo(() => {
    if (!vendor.trim()) return [];
    return allBills.filter(
      (b) =>
        b.vendor.toLowerCase() === vendor.trim().toLowerCase() &&
        b.ref.toLowerCase() !== selectedBillRef.toLowerCase()
    );
  }, [allBills, vendor, selectedBillRef]);

  return (
    <div className="w-full space-y-6">
      {/* Page Title & Status */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-border gap-3">
        <div>
          <h2 className="text-lg font-bold text-text flex items-center gap-2">
            <IndianRupee className="w-5 h-5 text-success" />
            <span>Record Payment &amp; Bill Settlement</span>
          </h2>
          <p className="text-xs text-text-muted mt-0.5">
            Disburse payment via UPI, NEFT, Cheque, or Cash with real-time Tally Prime synchronization.
          </p>
        </div>

        <div className="inline-flex items-center gap-2 px-3 py-1.5 bg-surface rounded-lg border border-border text-xs font-semibold text-text shadow-xs">
          <span className="w-2 h-2 rounded-full bg-success animate-pulse" />
          <span>Tally Gateway Ready</span>
        </div>
      </div>

      {/* 2-Column Balanced Accounting Layout (Eliminates Right Gap) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 w-full">
        {/* Left Column (7/12): Payment Form */}
        <div className="xl:col-span-7 space-y-5">
          {/* Target Company Selector Bar with Auto-Detection Indicator */}
          <div className="bg-surface border border-border rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-xs">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center text-primary shrink-0">
                <Building2 className="w-5 h-5" />
              </div>
              <div>
                <div className="text-2xs font-bold uppercase tracking-wider text-text-muted">
                  Target Company Books *
                </div>
                <div className="flex items-center gap-2 mt-1">
                  <select
                    value={selectedCompany}
                    onChange={(e) => {
                      setSelectedCompany(e.target.value);
                      setAutoDetectedCompany(null);
                    }}
                    className="bg-background border border-border text-text font-bold text-xs rounded-md px-3 py-1.5 focus:outline-none focus:border-primary transition-colors cursor-pointer"
                  >
                    {companies.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                  {autoDetectedCompany ? (
                    <span className="text-2xs font-semibold px-2 py-0.5 rounded-full bg-primary/15 text-primary border border-primary/30 flex items-center gap-1">
                      <Zap className="w-3 h-3 text-accent" /> Auto-Detected from Bill
                    </span>
                  ) : (
                    <span className="text-2xs font-semibold px-2 py-0.5 rounded-full bg-success/15 text-success border border-success/30">
                      Active Books
                    </span>
                  )}
                </div>
              </div>
            </div>
            <div className="text-2xs text-text-muted sm:text-right">
              Posting payment vouchers to <strong className="text-text">{selectedCompany}</strong>.
            </div>
          </div>

          {/* Main Payment Form Card */}
          <div className="bg-surface border border-border rounded-xl shadow-xs p-6">
            <form onSubmit={handleSubmit} className="space-y-5">
              {/* Smart Bill Number Entry with Multi-Company Auto-Detection */}
              <div className="relative space-y-1" ref={billDropdownRef}>
                <div className="flex items-center justify-between">
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold">
                    Bill / Invoice Number (Optional - for settlement)
                  </label>
                  {selectedBillRef && (
                    <button
                      type="button"
                      onClick={handleClearBill}
                      className="text-2xs text-primary hover:underline flex items-center gap-1"
                    >
                      <X className="w-3 h-3" /> Clear bill (Advance mode)
                    </button>
                  )}
                </div>

                <div className="relative flex items-center">
                  <div className="absolute left-3 text-text-muted pointer-events-none">
                    <Search className="w-4 h-4" />
                  </div>

                  <input
                    type="text"
                    value={billSearchInput}
                    onChange={(e) => handleBillInputChange(e.target.value)}
                    onFocus={() => setIsBillDropdownOpen(true)}
                    placeholder="Type bill number (e.g. 32642, INV-001) or leave empty for advance"
                    className="w-full bg-background border border-border text-text text-xs rounded py-2.5 pl-9 pr-8 focus:outline-none focus:border-primary transition-colors"
                  />

                  <div className="absolute right-2 flex items-center gap-1">
                    {billSearchInput && (
                      <button
                        type="button"
                        onClick={handleClearBill}
                        className="p-1 text-text-muted hover:text-text rounded-full transition-colors"
                        title="Clear"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setIsBillDropdownOpen(!isBillDropdownOpen)}
                      className="p-1 text-text-muted hover:text-text transition-colors"
                    >
                      <ChevronDown
                        className={`w-3.5 h-3.5 transition-transform duration-150 ${
                          isBillDropdownOpen ? 'rotate-180 text-primary' : ''
                        }`}
                      />
                    </button>
                  </div>
                </div>

                {/* Auto-fill confirmation notification */}
                <div className="flex items-center justify-between text-2xs min-h-[16px]">
                  {matchedBill ? (
                    <span className="text-success flex items-center gap-1 font-semibold">
                      <Check className="w-3.5 h-3.5" />
                      Matched Unpaid Bill #{matchedBill.ref} in {matchedBill.company} (Pending Due: ₹
                      {matchedBill.amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })})
                    </span>
                  ) : selectedBillRef ? (
                    <span className="text-primary flex items-center gap-1 font-medium">
                      <Check className="w-3.5 h-3.5" />
                      Disbursing against Bill #{selectedBillRef} (General / On-Demand Reference)
                    </span>
                  ) : billSearchInput.trim() ? (
                    <span className="text-text-muted">
                      No matching unpaid bill found. You can still record an advance or general payment.
                    </span>
                  ) : (
                    <span className="text-text-muted">
                      Type any bill number to auto-detect company, vendor, and amount automatically.
                    </span>
                  )}
                </div>

                {/* Dropdown Suggestions */}
                {isBillDropdownOpen && (
                  <div className="absolute left-0 right-0 top-full mt-1 z-40 bg-surface border border-border rounded-lg shadow-xl max-h-56 overflow-y-auto">
                    <div className="px-3 py-1.5 bg-surface-raised border-b border-border text-2xs text-text-muted font-semibold flex justify-between">
                      <span>Unpaid Bills ({matchingBills.length})</span>
                      <span className="text-primary-light">Type to filter or click to auto-fill</span>
                    </div>

                    <div
                      onMouseDown={() => {
                        handleClearBill();
                      }}
                      className="px-3 py-2 text-xs text-text-muted hover:bg-surface-raised cursor-pointer border-b border-border flex items-center justify-between font-medium"
                    >
                      <span>-- General Payment / Advance (No specific bill) --</span>
                      {!selectedBillRef && <Check className="w-3.5 h-3.5 text-primary shrink-0" />}
                    </div>

                    {matchingBills.length > 0 ? (
                      matchingBills.map((b) => {
                        const isSelected =
                          selectedBillRef.toLowerCase() === b.ref.toLowerCase();
                        return (
                          <div
                            key={`${b.company}-${b.ref}-${b.vendor}`}
                            onMouseDown={() => handleSelectBill(b)}
                            className={`px-3 py-2 text-xs cursor-pointer flex items-center justify-between border-b border-border/50 transition-colors ${
                              isSelected
                                ? 'bg-primary/15 text-primary font-bold'
                                : 'text-text hover:bg-surface-raised'
                            }`}
                          >
                            <div>
                              <div className="flex items-center gap-2">
                                <span className="font-mono font-bold text-text">#{b.ref}</span>
                                <span className="text-text-muted">&bull;</span>
                                <span className="font-semibold text-text">{b.vendor}</span>
                              </div>
                              <div className="text-2xs text-text-muted flex items-center gap-2 mt-0.5">
                                <span className="px-1.5 py-0.2 rounded bg-surface-raised border border-border">
                                  {b.company}
                                </span>
                                <span>{b.item}</span>
                              </div>
                            </div>
                            <div className="text-right">
                              <span className="font-mono font-bold text-success text-xs">
                                ₹{b.amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                              </span>
                              {isSelected && (
                                <span className="text-2xs text-primary block">Selected</span>
                              )}
                            </div>
                          </div>
                        );
                      })
                    ) : (
                      <div>
                        {billSearchInput.trim() && (
                          <div
                            onMouseDown={() => {
                              setSelectedBillRef(billSearchInput.trim());
                              setIsBillDropdownOpen(false);
                            }}
                            className="px-3 py-2 text-xs text-primary hover:bg-primary/10 cursor-pointer flex items-center justify-between font-semibold border-b border-border/50"
                          >
                            <span>Disburse against Bill #{billSearchInput.trim()}</span>
                            <Check className="w-3.5 h-3.5" />
                          </div>
                        )}
                        <div className="px-3 py-3 text-center text-xs text-text-muted">
                          No unpaid bills found matching &quot;{billSearchInput}&quot;. (Invoice may already be fully settled in Tally Prime).
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Row: Payee Vendor & Payment Date */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {/* Payee Vendor */}
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Payee Vendor / Supplier <span className="text-error">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    value={vendor}
                    onChange={(e) => setVendor(e.target.value)}
                    placeholder="Enter payee vendor"
                    className="w-full bg-background border border-border text-text text-xs rounded py-2.5 px-3 focus:outline-none focus:border-primary transition-colors"
                  />
                  <span className="text-2xs text-text-muted mt-1 block">
                    Supplier receiving disbursement.
                  </span>
                </div>

                {/* Payment Date */}
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Payment Date <span className="text-error">*</span>
                  </label>
                  <div
                    className="relative cursor-pointer"
                    onClick={(e) => {
                      const input = e.currentTarget.querySelector('input');
                      try {
                        input?.showPicker();
                      } catch {
                        input?.focus();
                      }
                    }}
                  >
                    <Calendar className="w-3.5 h-3.5 text-primary absolute left-2.5 top-3 pointer-events-none" />
                    <input
                      type="date"
                      required
                      value={paymentDate}
                      onChange={(e) => setPaymentDate(e.target.value)}
                      onClick={(e) => {
                        try {
                          e.currentTarget.showPicker();
                        } catch {
                          // Fallback
                        }
                      }}
                      className="w-full bg-background border border-border text-text text-xs rounded py-2.5 pl-8 pr-3 focus:outline-none focus:border-primary transition-colors cursor-pointer"
                      title="Click anywhere to open calendar"
                    />
                  </div>
                  <span className="text-2xs text-text-muted mt-1 block">
                    Voucher settlement date.
                  </span>
                </div>
              </div>

              {/* Payment Mode Selector Tabs */}
              <div>
                <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1.5">
                  Payment Method <span className="text-error">*</span>
                </label>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 p-1 bg-surface-raised rounded-lg border border-border">
                  {(['Cash', 'UPI', 'Bank Cheque', 'Net Banking (NEFT)'] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setPaymentMode(mode)}
                      className={`py-2 text-2xs font-bold rounded-md transition-all cursor-pointer ${
                        paymentMode === mode
                          ? 'bg-primary text-white shadow-sm'
                          : 'text-text-muted hover:text-text hover:bg-surface'
                      }`}
                    >
                      {mode}
                    </button>
                  ))}
                </div>
              </div>

              {/* Row: Bank Account & Instrument / UTR */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {/* Bank Ledger Selection */}
                {paymentMode !== 'Cash' ? (
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="text-2xs uppercase tracking-wider text-text-muted font-bold">
                        Disbursement Bank Ledger <span className="text-error">*</span>
                      </label>
                      <button
                        type="button"
                        onClick={() => setIsAddBankOpen(true)}
                        className="text-primary hover:text-primary-hover flex items-center gap-1 text-2xs font-semibold cursor-pointer"
                      >
                        <PlusCircle className="w-3 h-3" />
                        <span>Add Bank</span>
                      </button>
                    </div>
                    <select
                      value={bankAccount}
                      onChange={(e) => setBankAccount(e.target.value)}
                      className="w-full bg-background border border-border text-text text-xs rounded py-2.5 px-3 focus:outline-none focus:border-primary cursor-pointer"
                    >
                      {masters?.banks.map((b) => (
                        <option key={b} value={b}>
                          {b}
                        </option>
                      )) || <option value="Canara Bank">Canara Bank</option>}
                    </select>
                  </div>
                ) : (
                  <div>
                    <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                      Cash Account
                    </label>
                    <input
                      type="text"
                      disabled
                      value="Cash (In Hand)"
                      className="w-full bg-surface-raised border border-border text-text-muted text-xs rounded py-2.5 px-3"
                    />
                  </div>
                )}

                {/* Instrument / UTR Reference */}
                {paymentMode !== 'Cash' && (
                  <div>
                    <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                      {paymentMode === 'UPI' && 'UPI Reference / UTR (12 Alphanumeric) *'}
                      {paymentMode === 'Net Banking (NEFT)' && 'NEFT / RTGS Bank UTR (min 8 chars) *'}
                      {paymentMode === 'Bank Cheque' && 'Cheque / Instrument Number *'}
                    </label>
                    <div className="relative">
                      <CreditCard className="w-3.5 h-3.5 text-text-muted absolute left-2.5 top-3 pointer-events-none" />
                      <input
                        type="text"
                        required
                        value={instrumentRef}
                        onChange={(e) => setInstrumentRef(e.target.value)}
                        placeholder={
                          paymentMode === 'UPI'
                            ? '12-char UTR (e.g. 512345678901)'
                            : paymentMode === 'Net Banking (NEFT)'
                            ? 'Bank UTR (e.g. HDFCN12345678)'
                            : 'Cheque No (e.g. 004521)'
                        }
                        className="w-full bg-background border border-border text-text text-xs font-mono rounded py-2.5 pl-8 pr-3 focus:outline-none focus:border-primary"
                      />
                    </div>
                  </div>
                )}
              </div>

              {/* Disbursement Amount */}
              <div>
                <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                  Disbursement Amount (₹) <span className="text-error">*</span>
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  placeholder="0.00"
                  className="w-full bg-background border border-border text-text text-base font-mono font-bold rounded py-2.5 px-3 focus:outline-none focus:border-primary transition-colors"
                />
                <span className="text-2xs text-text-muted mt-1 block">
                  Total disbursement amount to post into Tally Prime.
                </span>
              </div>

              {/* Submit CTA */}
              <div className="pt-4 border-t border-border flex justify-end">
                <button
                  type="submit"
                  disabled={recordPaymentMutation.isPending}
                  className="w-full sm:w-auto bg-primary hover:bg-primary-hover text-white font-bold text-xs px-7 py-3 rounded-lg shadow-sm hover:shadow transition-all flex items-center justify-center gap-2 disabled:opacity-50 cursor-pointer"
                >
                  <IndianRupee className="w-4 h-4" />
                  <span>
                    {recordPaymentMutation.isPending
                      ? `Recording in ${selectedCompany}...`
                      : `Post Payment to ${selectedCompany} in Tally Prime`}
                  </span>
                </button>
              </div>
            </form>
          </div>
        </div>

        {/* Right Column (5/12): Live Voucher Preview & Supplier Pending Invoices */}
        <div className="xl:col-span-5 space-y-5">
          {/* Live Digital Voucher Preview Card */}
          <div className="bg-surface border border-border rounded-xl p-5 shadow-xs space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-border">
              <div className="flex items-center gap-2">
                <FileText className="w-4 h-4 text-success" />
                <h3 className="font-bold text-xs uppercase tracking-wider text-text">
                  Payment Voucher Preview
                </h3>
              </div>
              <span className="text-2xs font-mono uppercase bg-success/10 text-success px-2 py-0.5 rounded font-bold">
                Payment Vch
              </span>
            </div>

            {/* Voucher Body */}
            <div className="bg-surface-raised rounded-lg p-4 border border-border space-y-3">
              <div className="flex justify-between items-center text-xs">
                <span className="text-text-muted">Target Company:</span>
                <span className="font-bold text-text flex items-center gap-1.5">
                  <span>{selectedCompany}</span>
                  {autoDetectedCompany && (
                    <span className="text-2xs text-primary font-normal bg-primary/10 px-1.5 py-0.2 rounded">
                      Auto-detected
                    </span>
                  )}
                </span>
              </div>
              <div className="flex justify-between items-center text-xs">
                <span className="text-text-muted">Voucher Date:</span>
                <span className="font-semibold text-text">{paymentDate || 'N/A'}</span>
              </div>
              <div className="flex justify-between items-center text-xs">
                <span className="text-text-muted">Against Bill #:</span>
                <span className="font-mono font-bold text-primary">
                  {selectedBillRef ? `#${selectedBillRef}` : 'General Advance (On Account)'}
                </span>
              </div>

              <div className="border-t border-border pt-3 space-y-2 text-xs">
                {/* Debit Line (Vendor) */}
                <div className="flex justify-between items-center">
                  <div className="flex items-center gap-1.5">
                    <span className="text-2xs font-bold text-primary bg-primary/10 px-1 rounded">Dr</span>
                    <span className="text-text">{vendor || 'Payee Vendor (Sundry Creditor)'}</span>
                  </div>
                  <span className="font-mono font-bold text-text">
                    ₹{parsedAmount > 0 ? parsedAmount.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : '0.00'}
                  </span>
                </div>

                {/* Credit Line (Bank/Cash) */}
                <div className="flex justify-between items-center">
                  <div className="flex items-center gap-1.5">
                    <span className="text-2xs font-bold text-success bg-success/10 px-1 rounded">Cr</span>
                    <span className="text-text">{paymentMode === 'Cash' ? 'Cash Account' : bankAccount}</span>
                  </div>
                  <span className="font-mono font-bold text-text">
                    ₹{parsedAmount > 0 ? parsedAmount.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : '0.00'}
                  </span>
                </div>

                {/* Method / Instrument */}
                <div className="flex justify-between items-center text-2xs text-text-muted pt-1">
                  <span>Instrument Ref:</span>
                  <span className="font-mono font-medium text-text">
                    {instrumentRef ? `${paymentMode} • ${instrumentRef}` : paymentMode}
                  </span>
                </div>
              </div>

              {/* Live Smart Split Preview Breakdown */}
              {splitPreview && (
                <div className="border-t border-border pt-3 space-y-2">
                  <div className="flex items-center gap-1 text-2xs font-bold text-primary uppercase tracking-wider">
                    <Layers className="w-3.5 h-3.5" />
                    <span>Smart Split Allocation:</span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="p-2 bg-background rounded border border-border">
                      <span className="text-2xs text-text-muted block">Settling Bill:</span>
                      <span className="font-mono font-bold text-success">
                        ₹{splitPreview.cleared.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </span>
                    </div>
                    <div className={`p-2 bg-background rounded border ${splitPreview.hasAdvance ? 'border-accent bg-accent/5' : 'border-border'}`}>
                      <span className="text-2xs text-text-muted block">Advance / Overpay:</span>
                      <span className={`font-mono font-bold ${splitPreview.hasAdvance ? 'text-accent' : 'text-text-muted'}`}>
                        ₹{splitPreview.advance.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </span>
                    </div>
                  </div>
                </div>
              )}

              {/* Total Payable */}
              <div className="border-t border-border pt-3 flex justify-between items-baseline">
                <span className="text-xs uppercase font-bold text-text-muted">Total Disbursed:</span>
                <span className="text-lg font-mono font-bold text-success">
                  ₹{parsedAmount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                </span>
              </div>
            </div>

            {/* Live Bill Settlement Timeline Card */}
            {matchedBill && (
              <div className="bg-surface-raised rounded-lg p-4 border border-border space-y-3 shadow-2xs">
                <div className="flex items-center justify-between pb-2 border-b border-border/80">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-text">
                    <GitCommit className="w-4 h-4 text-primary" />
                    <span>Live Settlement Timeline</span>
                  </div>
                  <span className="text-3xs font-mono font-bold px-2 py-0.5 rounded bg-primary/10 text-primary border border-primary/20">
                    Bill #{matchedBill.ref}
                  </span>
                </div>

                {/* Timeline Stepper */}
                <div className="relative pl-5 space-y-3 border-l-2 border-border/80 ml-2 py-1 text-xs">
                  {/* Step 1: Invoiced */}
                  <div className="relative">
                    <span className="absolute -left-[27px] top-0.5 w-3.5 h-3.5 rounded-full bg-primary/20 border-2 border-primary flex items-center justify-center text-3xs text-primary font-bold">
                      1
                    </span>
                    <div className="flex items-baseline justify-between">
                      <span className="font-semibold text-text">Bill Invoiced</span>
                      <span className="font-mono font-bold text-primary">
                        +₹{(matchedBill.original_amount || matchedBill.amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </span>
                    </div>
                    <div className="text-3xs text-text-muted">Recorded: {matchedBill.date} • {matchedBill.item}</div>
                  </div>

                  {/* Step 2: Past Payments */}
                  {matchedBill.original_amount && matchedBill.original_amount > matchedBill.amount && (
                    <div className="relative">
                      <span className="absolute -left-[27px] top-0.5 w-3.5 h-3.5 rounded-full bg-emerald-500/20 border-2 border-emerald-500 flex items-center justify-center text-3xs text-emerald-400 font-bold">
                        2
                      </span>
                      <div className="flex items-baseline justify-between">
                        <span className="font-semibold text-text">Prior Payments Cleared</span>
                        <span className="font-mono font-bold text-emerald-400">
                          -₹{(matchedBill.original_amount - matchedBill.amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                      <div className="text-3xs text-text-muted">Verified in Tally General Ledger</div>
                    </div>
                  )}

                  {/* Step 3: Current Payment */}
                  <div className="relative">
                    <span className="absolute -left-[27px] top-0.5 w-3.5 h-3.5 rounded-full bg-emerald-500 text-white flex items-center justify-center text-3xs font-bold animate-pulse">
                      3
                    </span>
                    <div className="flex items-baseline justify-between">
                      <span className="font-bold text-text">This Disbursement</span>
                      <span className="font-mono font-extrabold text-emerald-400">
                        -₹{parsedAmount > 0 ? parsedAmount.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : '0.00'}
                      </span>
                    </div>
                    <div className="text-3xs text-text-muted">
                      Mode: {paymentMode} {instrumentRef ? `• Ref: ${instrumentRef}` : ''}
                    </div>
                  </div>

                  {/* Step 4: Projected Outcome */}
                  <div className="relative pt-1 border-t border-border/50">
                    <span className={`absolute -left-[27px] top-1.5 w-3.5 h-3.5 rounded-full flex items-center justify-center text-3xs font-bold ${
                      matchedBill.amount - parsedAmount <= 0.01
                        ? 'bg-emerald-500 text-white shadow-xs'
                        : 'bg-amber-500/20 border-2 border-amber-500 text-amber-400'
                    }`}>
                      ✓
                    </span>
                    <div className="flex items-baseline justify-between">
                      <span className="font-bold text-text">Projected Balance</span>
                      <span className={`font-mono font-bold ${
                        matchedBill.amount - parsedAmount <= 0.01 ? 'text-emerald-400' : 'text-amber-400'
                      }`}>
                        ₹{Math.max(0, matchedBill.amount - parsedAmount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </span>
                    </div>
                    <div className="text-3xs font-semibold mt-0.5">
                      {matchedBill.amount - parsedAmount <= 0.01 ? (
                        <span className="text-emerald-400 font-bold">✨ Bill will be FULLY SETTLED</span>
                      ) : (
                        <span className="text-amber-400">⏳ Partially settled, balance remains in Tally</span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Supplier Pending Invoices / Quick Settle Card - Only displayed when no bill is entered */}
          {!selectedBillRef && !billSearchInput.trim() && (
            <div className="bg-surface border border-border rounded-xl p-5 shadow-xs space-y-3">
              <div className="flex items-center justify-between pb-2 border-b border-border">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-text">
                  <Clock className="w-4 h-4 text-text-muted" />
                  <span>
                    {vendor.trim()
                      ? `Other Unpaid Invoices for ${vendor}`
                      : `Pending Invoices in ${selectedCompany}`}
                  </span>
                </div>
                <span className="text-2xs text-text-muted">Quick Settle</span>
              </div>

              <div className="space-y-2">
                {(vendor.trim() && vendorOtherBills.length > 0
                  ? vendorOtherBills.slice(0, 4)
                  : allBills.filter((b) => b.company === selectedCompany).slice(0, 4)
                ).map((b) => (
                  <div
                    key={`${b.company}-${b.ref}`}
                    className="p-2.5 bg-surface-raised rounded-lg border border-border flex items-center justify-between text-xs"
                  >
                    <div>
                      <div className="font-bold text-text">{b.vendor}</div>
                      <div className="text-2xs text-text-muted flex items-center gap-1 mt-0.5">
                        <span className="font-mono">#{b.ref}</span>
                        <span>&bull;</span>
                        <span>{b.item}</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-mono font-bold text-text">
                        ₹{b.amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleSelectBill(b)}
                        className="px-2.5 py-1 bg-primary/10 hover:bg-primary text-primary hover:text-white rounded text-2xs font-bold transition-colors cursor-pointer"
                      >
                        Settle
                      </button>
                    </div>
                  </div>
                ))}

                {((vendor.trim() && vendorOtherBills.length === 0) || allBills.length === 0) && (
                  <div className="py-5 text-center text-xs text-text-muted">
                    No other pending invoices found for this supplier.
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Add Bank Modal */}
      {isAddBankOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-surface border border-border rounded-xl shadow-2xl max-w-sm w-full p-5 space-y-4">
            <div className="flex items-center justify-between pb-2 border-b border-border">
              <h3 className="font-bold text-xs text-text">Create New Bank Ledger</h3>
              <button
                onClick={() => setIsAddBankOpen(false)}
                className="text-text-muted hover:text-text cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleAddBank} className="space-y-4">
              <div>
                <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                  Bank Name *
                </label>
                <input
                  type="text"
                  required
                  value={newBankName}
                  onChange={(e) => setNewBankName(e.target.value)}
                  placeholder="e.g. State Bank of India"
                  className="w-full bg-background border border-border text-text text-xs rounded py-2 px-3 focus:outline-none focus:border-primary"
                />
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setIsAddBankOpen(false)}
                  className="px-4 py-1.5 text-xs text-text-muted rounded border border-border hover:bg-surface-raised cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isAddingBank}
                  className="px-4 py-1.5 text-xs font-bold text-white bg-primary hover:bg-primary-hover rounded shadow disabled:opacity-50 cursor-pointer"
                >
                  {isAddingBank ? 'Creating...' : 'Create Bank'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Payment Success Dialog */}
      {paymentResult && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-surface border border-border rounded-xl shadow-2xl max-w-md w-full p-6 space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center justify-between pb-3 border-b border-border">
              <div className="flex items-center gap-2 text-success">
                <CheckCircle2 className="w-5 h-5" />
                <h3 className="font-bold text-sm text-text">Payment Recorded in Tally Prime!</h3>
              </div>
              <button
                onClick={() => setPaymentResult(null)}
                className="text-text-muted hover:text-text p-1 transition-colors rounded cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-4 bg-surface-raised rounded-lg border border-border space-y-2.5 text-xs">
              <div className="flex justify-between">
                <span className="text-text-muted">Target Company:</span>
                <span className="font-bold text-primary">{paymentResult.company}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-muted">Payee Vendor:</span>
                <span className="font-bold text-text">{paymentResult.vendor}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-muted">Payment Mode:</span>
                <span className="font-semibold text-text">{paymentResult.mode}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-muted">Cleared Against Bill:</span>
                <span className="font-mono font-bold text-success">
                  #{paymentResult.ref} (₹{paymentResult.clearedAmount.toLocaleString('en-IN', { minimumFractionDigits: 2 })})
                </span>
              </div>
              {paymentResult.advanceAmount > 0 && (
                <div className="flex justify-between text-accent border-t border-border pt-1.5">
                  <span>Advance Recorded (On Account):</span>
                  <span className="font-mono font-bold">
                    ₹{paymentResult.advanceAmount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                  </span>
                </div>
              )}
              <div className="flex justify-between border-t border-border pt-2">
                <span className="text-text-muted font-bold">Total Payment:</span>
                <span className="font-mono font-bold text-success text-base">
                  ₹{paymentResult.amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                </span>
              </div>
            </div>

            <div className="flex justify-end pt-2">
              <button
                onClick={() => setPaymentResult(null)}
                className="px-6 py-2 bg-primary text-white text-xs font-bold rounded-lg shadow hover:bg-primary-hover transition-colors cursor-pointer"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
