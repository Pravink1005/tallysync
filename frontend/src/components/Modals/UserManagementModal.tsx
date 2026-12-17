import React, { useState, useEffect } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  X,
  Users,
  UserPlus,
  Check,
  Trash2,
  Power,
  Pencil,
  ShieldCheck,
  ArrowLeft,
  Save,
  Lock,
} from 'lucide-react';
import api from '../../services/api';
import { User } from '../../types';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';

interface UserManagementModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const AVAILABLE_PERMISSIONS = [
  { id: 'add_bill', label: '📥 Add Bill' },
  { id: 'pay_bill', label: '₹ Pay Bill' },
  { id: 'unpaid_bills', label: '🔴 Unpaid Bills' },
  { id: 'all_suppliers', label: '🟢 All Suppliers' },
  { id: 'pending', label: '🕒 Pending (saved while Tally offline)' },
  { id: 'reports', label: '📊 Reports' },
  { id: 'add_invoice', label: '🧾 Add Invoice (customers)' },
  { id: 'receive_payment', label: '💰 Receive Payment (customers)' },
  { id: 'customers', label: '👥 Customers (unpaid invoices, statements)' },
  { id: 'bank_reconcile', label: '🏦 Bank reconciliation (bank statements)' },
  { id: 'journal', label: '📒 Journal (F7 adjustments)' },
];

export const UserManagementModal: React.FC<UserManagementModalProps> = ({ isOpen, onClose }) => {
  const queryClient = useQueryClient();
  const { user: currentUser, refreshUser } = useAuth();
  const { success, error } = useToast();

  const [activeTab, setActiveTab] = useState<'list' | 'add'>('list');

  // Form states for provisioning
  const [username, setUsername] = useState('');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<'customer' | 'admin'>('customer');
  const [companyScopeMode, setCompanyScopeMode] = useState<'all' | 'specific'>('all');
  const [selectedCompanies, setSelectedCompanies] = useState<string[]>([]);
  const [featureAccessMode, setFeatureAccessMode] = useState<'all' | 'specific'>('all');
  const [selectedPermissions, setSelectedPermissions] = useState<string[]>([
    'add_bill',
    'pay_bill',
    'unpaid_bills',
  ]);

  // Edit user state
  const [editingUser, setEditingUser] = useState<User | null>(null);
  const [editFullName, setEditFullName] = useState('');
  const [editEmail, setEditEmail] = useState('');
  const [editRole, setEditRole] = useState<'customer' | 'admin'>('customer');
  const [editCompanyScopeMode, setEditCompanyScopeMode] = useState<'all' | 'specific'>('all');
  const [editSelectedCompanies, setEditSelectedCompanies] = useState<string[]>([]);
  const [editFeatureAccessMode, setEditFeatureAccessMode] = useState<'all' | 'specific'>('all');
  const [editSelectedPermissions, setEditSelectedPermissions] = useState<string[]>([]);

  // Reset provisioning inputs whenever switching to 'add' or when modal opens
  const resetProvisionForm = () => {
    setUsername('');
    setFullName('');
    setEmail('');
    setPassword('');
    setRole('customer');
    setCompanyScopeMode('all');
    setSelectedCompanies([]);
    setFeatureAccessMode('all');
    setSelectedPermissions(['add_bill', 'pay_bill', 'unpaid_bills', 'pending']);
  };

  useEffect(() => {
    if (isOpen) {
      resetProvisionForm();
      setEditingUser(null);
    }
  }, [isOpen]);

  // Query users
  const { data: users, isLoading } = useQuery<User[]>({
    queryKey: ['users'],
    queryFn: async () => {
      const res = await api.get<User[]>('/users');
      return res.data;
    },
    enabled: isOpen,
  });

  // Query companies for selector
  const { data: companiesData } = useQuery<string[]>({
    queryKey: ['companies'],
    queryFn: async () => {
      const res = await api.get<any>('/companies');
      if (Array.isArray(res.data)) return res.data;
      if (res.data && Array.isArray(res.data.companies)) return res.data.companies;
      return [];
    },
    enabled: isOpen,
  });

  const allCompanies: string[] = Array.isArray(companiesData)
    ? companiesData
    : (companiesData && Array.isArray((companiesData as any).companies)
        ? (companiesData as any).companies
        : []);

  // Start editing a user
  const handleStartEdit = (u: User) => {
    setEditingUser(u);
    setEditFullName(u.full_name || '');
    setEditEmail(u.email || '');
    setEditRole((u.role as 'customer' | 'admin') || 'customer');

    const comps = Array.isArray(u.assigned_companies) ? u.assigned_companies : [];
    const isGlobalComp = comps.includes('ALL') || comps.length === 0;
    setEditCompanyScopeMode(isGlobalComp ? 'all' : 'specific');
    setEditSelectedCompanies(isGlobalComp ? [] : comps);

    const perms = Array.isArray(u.permissions) ? u.permissions : [];
    const isGlobalPerm = perms.includes('ALL') || perms.length === 0;
    setEditFeatureAccessMode(isGlobalPerm ? 'all' : 'specific');
    setEditSelectedPermissions(isGlobalPerm ? ['add_bill', 'pay_bill', 'unpaid_bills'] : perms);
  };

  // Create User Mutation
  const createUserMutation = useMutation({
    mutationFn: async () => {
      const isAdminRole = role === 'admin';
      const payload = {
        username: username.trim().toLowerCase(),
        full_name: fullName.trim(),
        email: email.trim() || undefined,
        password,
        role,
        company_scope_mode: isAdminRole ? 'all' : companyScopeMode,
        assigned_companies: isAdminRole || companyScopeMode === 'all' ? [] : selectedCompanies,
        feature_access_mode: isAdminRole ? 'all' : featureAccessMode,
        permissions: isAdminRole || featureAccessMode === 'all' ? [] : selectedPermissions,
      };
      return api.post('/users', payload);
    },
    onSuccess: () => {
      success('User Provisioned', `User account '${username}' created successfully.`);
      queryClient.invalidateQueries({ queryKey: ['users'] });
      resetProvisionForm();
      setActiveTab('list');
    },
    onError: (err: any) => {
      error('Provision Failed', err?.response?.data?.detail || 'Failed to create user account.');
    },
  });

  // Update User Mutation
  const updateUserMutation = useMutation({
    mutationFn: async () => {
      if (!editingUser) return;
      const isAdminRole = editingUser.username === 'admin' ? true : editRole === 'admin';
      const payload = {
        full_name: editFullName.trim(),
        email: editEmail.trim() || undefined,
        role: editingUser.username === 'admin' ? 'admin' : editRole,
        company_scope_mode: isAdminRole ? 'all' : editCompanyScopeMode,
        assigned_companies: isAdminRole || editCompanyScopeMode === 'all' ? [] : editSelectedCompanies,
        feature_access_mode: isAdminRole ? 'all' : editFeatureAccessMode,
        permissions: isAdminRole || editFeatureAccessMode === 'all' ? [] : editSelectedPermissions,
      };
      return api.patch(`/users/${editingUser.username}`, payload);
    },
    onSuccess: async () => {
      success('User Updated', `Account details for '${editingUser?.username}' updated successfully.`);
      queryClient.invalidateQueries({ queryKey: ['users'] });
      if (editingUser?.username === currentUser?.username) {
        await refreshUser();
      }
      setEditingUser(null);
    },
    onError: (err: any) => {
      error('Update Failed', err?.response?.data?.detail || 'Failed to update user account.');
    },
  });

  // Toggle Status Mutation
  const toggleStatusMutation = useMutation({
    mutationFn: async (uname: string) => {
      return api.post(`/users/${uname}/toggle`);
    },
    onSuccess: (_, uname) => {
      success('Status Updated', `User status for '${uname}' toggled.`);
      queryClient.invalidateQueries({ queryKey: ['users'] });
    },
    onError: (err: any) => {
      error('Action Failed', err?.response?.data?.detail || 'Failed to update user status.');
    },
  });

  // Delete User Mutation
  const deleteUserMutation = useMutation({
    mutationFn: async (uname: string) => {
      return api.delete(`/users/${uname}`);
    },
    onSuccess: (_, uname) => {
      success('User Deleted', `User '${uname}' removed permanently.`);
      queryClient.invalidateQueries({ queryKey: ['users'] });
    },
    onError: (err: any) => {
      error('Delete Failed', err?.response?.data?.detail || 'Failed to delete user.');
    },
  });

  if (!isOpen) return null;

  const handleCreateSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (username.length < 3) {
      error('Invalid Username', 'Username must be at least 3 characters.');
      return;
    }
    if (password.length < 8) {
      error('Password Too Short', 'Password must be at least 8 characters.');
      return;
    }
    if (role === 'customer') {
      if (companyScopeMode === 'specific' && selectedCompanies.length === 0) {
        error('Company Required', 'Please select at least one company or choose All Companies.');
        return;
      }
      if (featureAccessMode === 'specific' && selectedPermissions.length === 0) {
        error('Permission Required', 'Please select at least one feature permission.');
        return;
      }
    }

    createUserMutation.mutate();
  };

  const handleEditSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!editFullName.trim()) {
      error('Name Required', 'Full Name cannot be empty.');
      return;
    }
    if (editRole === 'customer') {
      if (editCompanyScopeMode === 'specific' && editSelectedCompanies.length === 0) {
        error('Company Required', 'Please select at least one company or choose All Companies.');
        return;
      }
      if (editFeatureAccessMode === 'specific' && editSelectedPermissions.length === 0) {
        error('Permission Required', 'Please select at least one feature permission.');
        return;
      }
    }

    updateUserMutation.mutate();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4" role="dialog" aria-modal="true">
      <div className="bg-surface border border-border rounded-lg shadow-2xl max-w-2xl w-full max-h-[90vh] flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-surface-raised shrink-0">
          <div className="flex items-center gap-2">
            <Users className="w-4 h-4 text-primary" />
            <h3 className="font-bold text-sm text-text">User Administration &amp; RBAC</h3>
          </div>
          <button
            data-dialog-close onClick={onClose}
            className="text-text-muted hover:text-text p-1 transition-colors rounded cursor-pointer"
            title="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Tab switcher (hidden during active user editing to prevent accidental state loss) */}
        {!editingUser && (
          <div className="flex border-b border-border bg-surface shrink-0 px-4 pt-2 gap-2 text-xs font-semibold">
            <button
              onClick={() => {
                setActiveTab('list');
                setEditingUser(null);
              }}
              className={`pb-2 px-3 border-b-2 transition-colors cursor-pointer ${
                activeTab === 'list'
                  ? 'border-primary text-primary font-bold'
                  : 'border-transparent text-text-muted hover:text-text'
              }`}
            >
              Registered Users ({users?.length || 0})
            </button>
            <button
              onClick={() => {
                setActiveTab('add');
                resetProvisionForm();
                setEditingUser(null);
              }}
              className={`pb-2 px-3 border-b-2 transition-colors flex items-center gap-1.5 cursor-pointer ${
                activeTab === 'add'
                  ? 'border-primary text-primary font-bold'
                  : 'border-transparent text-text-muted hover:text-text'
              }`}
            >
              <UserPlus className="w-3.5 h-3.5" />
              <span>Add New User</span>
            </button>
          </div>
        )}

        {/* Content Body */}
        <div className="p-4 overflow-y-auto flex-1">
          {/* VIEW 1: EDIT USER DRAWER / FORM */}
          {editingUser ? (
            <form onSubmit={handleEditSubmit} className="space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-border">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setEditingUser(null)}
                    className="p-1 rounded text-text-muted hover:text-text hover:bg-surface-raised transition-colors cursor-pointer"
                    title="Back to list"
                  >
                    <ArrowLeft className="w-4 h-4" />
                  </button>
                  <div>
                    <h4 className="font-bold text-sm text-text flex items-center gap-2">
                      <span>Edit User:</span>
                      <span className="font-mono text-primary font-semibold">{editingUser.username}</span>
                    </h4>
                    <p className="text-2xs text-text-muted">
                      Update display name, administrative role, company scope, and granular feature permissions.
                    </p>
                  </div>
                </div>

                <span
                  className={`px-2 py-0.5 rounded text-2xs font-semibold uppercase ${
                    editingUser.role === 'admin'
                      ? 'bg-accent/15 text-accent border border-accent/30'
                      : 'bg-primary/15 text-primary border border-primary/30'
                  }`}
                >
                  {editingUser.role}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Username / Login ID
                  </label>
                  <input
                    type="text"
                    disabled
                    value={editingUser.username}
                    className="w-full bg-surface-raised border border-border text-text-muted text-xs rounded px-2.5 py-1.5 cursor-not-allowed opacity-80 font-mono"
                  />
                  <span className="text-3xs text-text-muted mt-0.5 block">Login identifier is immutable.</span>
                </div>
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Full Name / Display Name *
                  </label>
                  <input
                    type="text"
                    required
                    value={editFullName}
                    onChange={(e) => setEditFullName(e.target.value)}
                    placeholder="e.g. Ramesh Kumar or Administrator Name"
                    className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary"
                  />
                  <span className="text-3xs text-text-muted mt-0.5 block">Displayed across reports, audit logs, and top bar.</span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Email Address (Optional)
                  </label>
                  <input
                    type="email"
                    value={editEmail}
                    onChange={(e) => setEditEmail(e.target.value)}
                    placeholder="user@example.com"
                    className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary"
                  />
                </div>
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Account Role
                  </label>
                  {editingUser.username === 'admin' ? (
                    <div className="w-full bg-surface-raised border border-border text-text text-xs rounded px-2.5 py-1.5 flex items-center justify-between">
                      <span className="font-bold text-accent">Administrator (Full System Access)</span>
                      <Lock className="w-3.5 h-3.5 text-text-muted" />
                    </div>
                  ) : (
                    <select
                      value={editRole}
                      onChange={(e) => setEditRole(e.target.value as 'customer' | 'admin')}
                      className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary cursor-pointer"
                    >
                      <option value="customer">Customer / Standard Operator</option>
                      <option value="admin">Administrator (Full System Access)</option>
                    </select>
                  )}
                </div>
              </div>

              {/* Conditional RBAC: For Admin, show info card; For Customer, show Scope & Permissions */}
              {editRole === 'admin' || editingUser.username === 'admin' ? (
                <div className="p-3.5 bg-primary/10 border border-primary/20 rounded-lg text-xs flex items-start gap-2.5">
                  <ShieldCheck className="w-4 h-4 text-primary shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold text-text block">Administrator Full System Access</span>
                    <span className="text-text-muted text-2xs leading-relaxed">
                      Administrators can use every company and every screen, manage users and see the audit log. The company and screen settings below do not apply to them.
                    </span>
                  </div>
                </div>
              ) : (
                <>
                  {/* 1. Companies this user can access */}
                  <div className="p-3 bg-surface-raised rounded border border-border space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-text block">1. Companies this user can access</span>
                      <span className="text-2xs text-text-muted">Target Tally company access</span>
                    </div>
                    <div className="flex items-center gap-4 text-xs">
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="edit_comp_mode"
                          checked={editCompanyScopeMode === 'all'}
                          onChange={() => setEditCompanyScopeMode('all')}
                          className="accent-primary"
                        />
                        <span>🌐 All Companies</span>
                      </label>
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="edit_comp_mode"
                          checked={editCompanyScopeMode === 'specific'}
                          onChange={() => setEditCompanyScopeMode('specific')}
                          className="accent-primary"
                        />
                        <span>🏢 Specific Companies</span>
                      </label>
                    </div>

                    {editCompanyScopeMode === 'specific' && (
                      <div className="pt-2 flex flex-wrap gap-2">
                        {allCompanies.map((c) => {
                          const isSelected = editSelectedCompanies.includes(c);
                          return (
                            <button
                              key={c}
                              type="button"
                              onClick={() => {
                                setEditSelectedCompanies((prev) =>
                                  isSelected ? prev.filter((item) => item !== c) : [...prev, c]
                                );
                              }}
                              className={`px-2 py-1 rounded text-2xs font-semibold border flex items-center gap-1 transition-colors cursor-pointer ${
                                isSelected
                                  ? 'bg-primary/15 border-primary text-primary font-bold'
                                  : 'bg-background border-border text-text-muted hover:border-text-muted'
                              }`}
                            >
                              {isSelected && <Check className="w-3 h-3 text-primary" />}
                              <span>{c}</span>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* 2. Feature Access Permissions */}
                  <div className="p-3 bg-surface-raised rounded border border-border space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-text block">2. Feature Access Permissions</span>
                      <span className="text-2xs text-text-muted">Granular screen and capability permissions</span>
                    </div>
                    <div className="flex items-center gap-4 text-xs">
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="edit_feat_mode"
                          checked={editFeatureAccessMode === 'all'}
                          onChange={() => setEditFeatureAccessMode('all')}
                          className="accent-primary"
                        />
                        <span>⚡ Full Access (All Features)</span>
                      </label>
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="edit_feat_mode"
                          checked={editFeatureAccessMode === 'specific'}
                          onChange={() => setEditFeatureAccessMode('specific')}
                          className="accent-primary"
                        />
                        <span>🔒 Granular Permission Set</span>
                      </label>
                    </div>

                    {editFeatureAccessMode === 'specific' && (
                      <div className="pt-2 grid grid-cols-2 gap-2">
                        {AVAILABLE_PERMISSIONS.map((perm) => {
                          const isSelected = editSelectedPermissions.includes(perm.id);
                          return (
                            <label
                              key={perm.id}
                              className={`flex items-center gap-2 p-2 rounded border cursor-pointer transition-colors text-xs ${
                                isSelected
                                  ? 'bg-primary/10 border-primary text-text font-semibold'
                                  : 'bg-background border-border text-text-muted hover:border-primary/40'
                              }`}
                            >
                              <input
                                type="checkbox"
                                checked={isSelected}
                                onChange={(e) => {
                                  setEditSelectedPermissions((prev) =>
                                    e.target.checked
                                      ? [...prev, perm.id]
                                      : prev.filter((p) => p !== perm.id)
                                  );
                                }}
                                className="accent-primary"
                              />
                              <span>{perm.label}</span>
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </>
              )}

              <div className="pt-3 flex justify-end gap-2 border-t border-border">
                <button
                  type="button"
                  onClick={() => setEditingUser(null)}
                  className="px-3.5 py-1.5 text-xs text-text-muted rounded border border-border hover:bg-surface-raised cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={updateUserMutation.isPending}
                  className="px-4 py-1.5 text-xs font-bold text-white bg-primary hover:bg-primary-hover rounded shadow-sm disabled:opacity-50 flex items-center gap-1.5 cursor-pointer"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>{updateUserMutation.isPending ? 'Saving...' : 'Save Changes'}</span>
                </button>
              </div>
            </form>
          ) : activeTab === 'list' ? (
            /* VIEW 2: REGISTERED USERS LIST */
            <div className="space-y-3">
              {isLoading ? (
                <div className="text-center py-8 text-text-muted text-xs">Loading user registry...</div>
              ) : (
                <div className="divide-y divide-border border border-border rounded overflow-hidden">
                  {users?.map((u) => (
                    <div
                      key={u.id}
                      className="p-3 bg-surface hover:bg-surface-raised flex items-center justify-between gap-4 transition-colors"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-xs text-text font-mono">{u.username}</span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-2xs font-semibold uppercase ${
                              u.role === 'admin'
                                ? 'bg-accent/15 text-accent border border-accent/30'
                                : 'bg-primary/15 text-primary border border-primary/30'
                            }`}
                          >
                            {u.role}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-2xs font-bold ${
                              u.is_active ? 'bg-success/15 text-success' : 'bg-error/15 text-error'
                            }`}
                          >
                            {u.is_active ? 'Active' : 'Suspended'}
                          </span>
                        </div>
                        <div className="text-2xs text-text-muted">
                          <strong>Name:</strong> {u.full_name} &nbsp;|&nbsp; <strong>Companies:</strong>{' '}
                          {Array.isArray(u.assigned_companies)
                            ? u.assigned_companies.join(', ')
                            : u.assigned_companies}
                        </div>
                        <div className="text-2xs text-text-muted">
                          <strong>Permissions:</strong>{' '}
                          {Array.isArray(u.permissions) ? u.permissions.join(', ') : u.permissions}
                        </div>
                      </div>

                      {/* Action buttons: Edit for ALL users; Power & Delete for non-admin */}
                      <div className="flex items-center gap-1.5 shrink-0">
                        {/* Edit User Button (Available for Admin and Customers) */}
                        <button
                          type="button"
                          onClick={() => handleStartEdit(u)}
                          className="flex items-center gap-1 px-2.5 py-1 text-2xs font-semibold text-primary hover:text-white bg-primary/10 hover:bg-primary border border-primary/30 rounded transition-all cursor-pointer shadow-2xs"
                          title={`Edit ${u.username}'s permissions, name, or settings`}
                        >
                          <Pencil className="w-3 h-3" />
                          <span>Edit</span>
                        </button>

                        {u.username !== 'admin' && (
                          <>
                            <button
                              type="button"
                              onClick={() => toggleStatusMutation.mutate(u.username)}
                              className={`p-1.5 rounded border transition-colors cursor-pointer ${
                                u.is_active
                                  ? 'text-text-muted hover:text-warn hover:border-warn/50 hover:bg-warn/10'
                                  : 'text-success hover:bg-success/10 border-success/40'
                              }`}
                              title={u.is_active ? 'Suspend Account' : 'Activate Account'}
                            >
                              <Power className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                if (
                                  confirm(`Are you sure you want to permanently delete user '${u.username}'?`)
                                ) {
                                  deleteUserMutation.mutate(u.username);
                                }
                              }}
                              className="p-1.5 text-text-muted hover:text-error hover:border-error hover:bg-error/10 rounded border border-transparent transition-colors cursor-pointer"
                              title="Delete User"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            /* VIEW 3: PROVISION FORM (WITH AUTO-FILL SUPPRESSION & CONDITIONAL ADMIN SECTIONS) */
            <form onSubmit={handleCreateSubmit} className="space-y-4" autoComplete="off">
              {/* Dummy hidden inputs to defeat aggressive browser credential auto-fill */}
              <div style={{ display: 'none' }} aria-hidden="true">
                <input
                  type="text"
                  name="fake_tally_username_prevent_autofill"
                  tabIndex={-1}
                  autoComplete="off"
                />
                <input
                  type="password"
                  name="fake_tally_password_prevent_autofill"
                  tabIndex={-1}
                  autoComplete="new-password"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Username *
                  </label>
                  <input
                    type="text"
                    name="new_user_login_identity"
                    id="new_user_login_identity"
                    required
                    minLength={3}
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="e.g. accountant1"
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck="false"
                    className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary font-mono"
                  />
                  <span className="text-3xs text-text-muted mt-0.5 block">Unique system login ID</span>
                </div>
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Full Name *
                  </label>
                  <input
                    type="text"
                    name="new_user_display_name"
                    id="new_user_display_name"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Ramesh Kumar"
                    autoComplete="off"
                    className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary"
                  />
                  <span className="text-3xs text-text-muted mt-0.5 block">Operator legal or display name</span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Initial Password *
                  </label>
                  <input
                    type="password"
                    name="new_user_secure_secret"
                    id="new_user_secure_secret"
                    required
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Min 8 characters"
                    autoComplete="new-password"
                    className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary font-mono"
                  />
                  <span className="text-3xs text-text-muted mt-0.5 block">Requires 8+ characters</span>
                </div>
                <div>
                  <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
                    Account Role
                  </label>
                  <select
                    value={role}
                    onChange={(e) => setRole(e.target.value as 'customer' | 'admin')}
                    className="w-full bg-background border border-border text-text text-xs rounded px-2.5 py-1.5 focus:outline-none focus:border-primary cursor-pointer font-medium"
                  >
                    <option value="customer">Customer / Standard Operator</option>
                    <option value="admin">Administrator (Full System Access)</option>
                  </select>
                  <span className="text-3xs text-text-muted mt-0.5 block">Determines access privilege level</span>
                </div>
              </div>

              {/* Conditional RBAC: For Admin, HIDE Sections 1 & 2; For Customer, SHOW Sections 1 & 2 */}
              {role === 'admin' ? (
                <div className="p-3.5 bg-primary/10 border border-primary/20 rounded-lg text-xs flex items-start gap-2.5 animate-in fade-in duration-150">
                  <ShieldCheck className="w-4 h-4 text-primary shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold text-text block">Administrator Full System Access</span>
                    <span className="text-text-muted text-2xs leading-relaxed">
                      Administrators can use every company and every screen, manage users and see the audit log. Sections 1 &amp; 2 do not apply to them.
                    </span>
                  </div>
                </div>
              ) : (
                <>
                  {/* 1. Companies this user can access */}
                  <div className="p-3 bg-surface-raised rounded border border-border space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-text block">1. Companies this user can access</span>
                      <span className="text-2xs text-text-muted">Target Tally company access</span>
                    </div>
                    <div className="flex items-center gap-4 text-xs">
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="comp_mode"
                          checked={companyScopeMode === 'all'}
                          onChange={() => setCompanyScopeMode('all')}
                          className="accent-primary"
                        />
                        <span>🌐 All Companies</span>
                      </label>
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="comp_mode"
                          checked={companyScopeMode === 'specific'}
                          onChange={() => setCompanyScopeMode('specific')}
                          className="accent-primary"
                        />
                        <span>🏢 Specific Companies</span>
                      </label>
                    </div>

                    {companyScopeMode === 'specific' && (
                      <div className="pt-2 flex flex-wrap gap-2">
                        {allCompanies.map((c) => {
                          const isSelected = selectedCompanies.includes(c);
                          return (
                            <button
                              key={c}
                              type="button"
                              onClick={() => {
                                setSelectedCompanies((prev) =>
                                  isSelected ? prev.filter((item) => item !== c) : [...prev, c]
                                );
                              }}
                              className={`px-2 py-1 rounded text-2xs font-semibold border flex items-center gap-1 transition-colors cursor-pointer ${
                                isSelected
                                  ? 'bg-primary/15 border-primary text-primary font-bold'
                                  : 'bg-background border-border text-text-muted hover:border-text-muted'
                              }`}
                            >
                              {isSelected && <Check className="w-3 h-3 text-primary" />}
                              <span>{c}</span>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* 2. Feature Access Permissions */}
                  <div className="p-3 bg-surface-raised rounded border border-border space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-text block">2. Feature Access Permissions</span>
                      <span className="text-2xs text-text-muted">Screens this user can use</span>
                    </div>
                    <div className="flex items-center gap-4 text-xs">
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="feat_mode"
                          checked={featureAccessMode === 'all'}
                          onChange={() => setFeatureAccessMode('all')}
                          className="accent-primary"
                        />
                        <span>⚡ Full Access (All Features)</span>
                      </label>
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="feat_mode"
                          checked={featureAccessMode === 'specific'}
                          onChange={() => setFeatureAccessMode('specific')}
                          className="accent-primary"
                        />
                        <span>🔒 Granular Permission Set</span>
                      </label>
                    </div>

                    {featureAccessMode === 'specific' && (
                      <div className="pt-2 grid grid-cols-2 gap-2">
                        {AVAILABLE_PERMISSIONS.map((perm) => {
                          const isSelected = selectedPermissions.includes(perm.id);
                          return (
                            <label
                              key={perm.id}
                              className={`flex items-center gap-2 p-2 rounded border cursor-pointer transition-colors text-xs ${
                                isSelected
                                  ? 'bg-primary/10 border-primary text-text font-semibold'
                                  : 'bg-background border-border text-text-muted hover:border-primary/40'
                              }`}
                            >
                              <input
                                type="checkbox"
                                checked={isSelected}
                                onChange={(e) => {
                                  setSelectedPermissions((prev) =>
                                    e.target.checked
                                      ? [...prev, perm.id]
                                      : prev.filter((p) => p !== perm.id)
                                  );
                                }}
                                className="accent-primary"
                              />
                              <span>{perm.label}</span>
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </>
              )}

              <div className="pt-2 flex justify-end gap-2 border-t border-border">
                <button
                  type="button"
                  onClick={() => setActiveTab('list')}
                  className="px-3.5 py-1.5 text-xs text-text-muted rounded border border-border hover:bg-surface-raised cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={createUserMutation.isPending}
                  className="px-4 py-1.5 text-xs font-bold text-white bg-primary hover:bg-primary-hover rounded shadow-sm disabled:opacity-50 flex items-center gap-1.5 cursor-pointer"
                >
                  <UserPlus className="w-3.5 h-3.5" />
                  <span>{createUserMutation.isPending ? 'Provisioning...' : 'Provision User'}</span>
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};
