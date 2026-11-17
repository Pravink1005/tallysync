import React, { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { X, Building2, Loader2, Sparkles } from 'lucide-react';
import { useToast } from '../../context/ToastContext';
import { useAuth } from '../../context/AuthContext';
import api from '../../services/api';

interface CreateCompanyModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: (newCompany: string) => void;
}

const INDIAN_STATES = [
  'Andaman and Nicobar Islands',
  'Andhra Pradesh',
  'Arunachal Pradesh',
  'Assam',
  'Bihar',
  'Chandigarh',
  'Chhattisgarh',
  'Dadra and Nagar Haveli and Daman and Diu',
  'Delhi',
  'Goa',
  'Gujarat',
  'Haryana',
  'Himachal Pradesh',
  'Jammu and Kashmir',
  'Jharkhand',
  'Karnataka',
  'Kerala',
  'Ladakh',
  'Lakshadweep',
  'Madhya Pradesh',
  'Maharashtra',
  'Manipur',
  'Meghalaya',
  'Mizoram',
  'Nagaland',
  'Odisha',
  'Puducherry',
  'Punjab',
  'Rajasthan',
  'Sikkim',
  'Tamil Nadu',
  'Telangana',
  'Tripura',
  'Uttar Pradesh',
  'Uttarakhand',
  'West Bengal',
];

export const CreateCompanyModal: React.FC<CreateCompanyModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
}) => {
  const { setSelectedCompany } = useAuth();
  const { success, error } = useToast();
  const queryClient = useQueryClient();

  const [companyName, setCompanyName] = useState('');
  const [stateName, setStateName] = useState('Tamil Nadu');
  const [pincode, setPincode] = useState('');
  const [address, setAddress] = useState('');

  const createCompanyMutation = useMutation({
    mutationFn: async (payload: {
      company_name: string;
      state?: string;
      pincode?: string;
      address?: string;
    }) => {
      const res = await api.post<any>('/companies', payload);
      return res.data;
    },
    onSuccess: (data) => {
      const created = data?.company || companyName.trim();
      queryClient.invalidateQueries({ queryKey: ['companies'] });
      queryClient.invalidateQueries({ queryKey: ['masters'] });
      setSelectedCompany(created);
      success('Company Created', `Successfully provisioned and switched to '${created}' in Tally Prime!`);
      if (onSuccess) onSuccess(created);
      handleClose();
    },
    onError: (err: any) => {
      const msg = err.response?.data?.detail || 'Failed to create company in Tally Prime.';
      error('Creation Failed', msg);
    },
  });

  const handleClose = () => {
    setCompanyName('');
    setStateName('Tamil Nadu');
    setPincode('');
    setAddress('');
    onClose();
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = companyName.trim();
    if (!cleanName || cleanName.length < 2) {
      error('Validation Error', 'Company name must be at least 2 characters.');
      return;
    }
    createCompanyMutation.mutate({
      company_name: cleanName,
      state: stateName,
      pincode: pincode.trim() || undefined,
      address: address.trim() || undefined,
    });
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-150" role="dialog" aria-modal="true">
      <div className="bg-surface border border-border rounded-2xl w-full max-w-md shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="px-5 py-4 border-b border-border flex items-center justify-between bg-surface-raised/40">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center text-primary">
              <Building2 className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-extrabold text-text flex items-center gap-1.5">
                <span>Create New Company</span>
                <Sparkles className="w-3.5 h-3.5 text-primary" />
              </h2>
              <p className="text-3xs text-text-muted">
                Creates a new company in Tally Prime
              </p>
            </div>
          </div>
          <button
            type="button"
            data-dialog-close onClick={handleClose}
            disabled={createCompanyMutation.isPending}
            className="p-1 rounded-lg text-text-muted hover:text-text hover:bg-surface-raised transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div>
            <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
              Company Name <span className="text-rose-500">*</span>
            </label>
            <input
              type="text"
              required
              autoFocus
              value={companyName}
              onChange={(e) => setCompanyName(e.target.value)}
              placeholder="e.g. Demoo, Acme Industries, SK Enterprises"
              className="w-full bg-surface-raised border border-border text-text font-semibold text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-primary transition-colors shadow-2xs"
            />
          </div>

          <div>
            <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
              State / Region
            </label>
            <select
              value={stateName}
              onChange={(e) => setStateName(e.target.value)}
              className="w-full bg-surface-raised border border-border text-text font-semibold text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-primary transition-colors shadow-2xs cursor-pointer"
            >
              {INDIAN_STATES.map((s) => (
                <option key={s} value={s} className="bg-surface text-text">
                  {s}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                Pincode
              </label>
              <input
                type="text"
                maxLength={6}
                value={pincode}
                onChange={(e) => setPincode(e.target.value.replace(/\D/g, ''))}
                placeholder="6 digits"
                className="w-full bg-surface-raised border border-border text-text font-semibold text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-primary transition-colors shadow-2xs font-mono"
              />
            </div>
            <div>
              <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                Office / City
              </label>
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="City / Area"
                className="w-full bg-surface-raised border border-border text-text font-semibold text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-primary transition-colors shadow-2xs"
              />
            </div>
          </div>

          <div className="pt-2 flex items-center justify-end gap-2 border-t border-border">
            <button
              type="button"
              onClick={handleClose}
              disabled={createCompanyMutation.isPending}
              className="px-3 py-1.5 text-xs font-semibold text-text-muted hover:text-text rounded-lg border border-border hover:bg-surface-raised transition-colors cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={createCompanyMutation.isPending}
              className="flex items-center gap-1.5 px-4 py-1.5 text-xs font-bold text-white bg-primary hover:bg-primary-hover active:scale-[0.98] rounded-lg shadow-sm transition-all cursor-pointer disabled:opacity-50"
            >
              {createCompanyMutation.isPending ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Creating in Tally Prime...</span>
                </>
              ) : (
                <>
                  <Building2 className="w-3.5 h-3.5" />
                  <span>Create & Switch</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
