import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { User, AuthResponse, Permission } from '../types';
import api from '../services/api';

interface AuthContextType {
  user: User | null;
  token: string | null;
  isAuthenticated: boolean;
  loading: boolean;
  assignedCompanies: string[];
  selectedCompany: string;
  setSelectedCompany: (company: string) => void;
  login: (credentials: { username: string; password: string }) => Promise<AuthResponse>;
  logout: () => Promise<void>;
  updateUserPassword: (passwords: { old_password: string; new_password: string }) => Promise<void>;
  hasPermission: (permission: Permission) => boolean;
  isAdmin: () => boolean;
  canAccessCompany: (company: string) => boolean;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // Wipe out any legacy localStorage keys to ensure fresh session login
  try {
    localStorage.removeItem('tallyflow_token');
    localStorage.removeItem('tallyflow_user');
  } catch {}

  const [token, setToken] = useState<string | null>(() => sessionStorage.getItem('tallyflow_token'));
  const [user, setUser] = useState<User | null>(() => {
    const saved = sessionStorage.getItem('tallyflow_user');
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch {
        return null;
      }
    }
    return null;
  });

  const [selectedCompany, setSelectedCompanyState] = useState<string>(() => {
    return sessionStorage.getItem('tallyflow_selected_company') || localStorage.getItem('tallyflow_selected_company') || '';
  });

  const setSelectedCompany = useCallback((comp: string) => {
    setSelectedCompanyState(comp);
    sessionStorage.setItem('tallyflow_selected_company', comp);
    localStorage.setItem('tallyflow_selected_company', comp);
  }, []);

  const logout = useCallback(async () => {
    try {
      if (token) {
        await api.post('/auth/logout').catch(() => {});
      }
    } finally {
      sessionStorage.removeItem('tallyflow_token');
      sessionStorage.removeItem('tallyflow_user');
      localStorage.removeItem('tallyflow_token');
      localStorage.removeItem('tallyflow_user');
      setToken(null);
      setUser(null);
    }
  }, [token]);

  useEffect(() => {
    const handleAuthExpired = () => {
      sessionStorage.removeItem('tallyflow_token');
      sessionStorage.removeItem('tallyflow_user');
      setToken(null);
      setUser(null);
    };

    window.addEventListener('tallyflow_auth_expired', handleAuthExpired);
    return () => window.removeEventListener('tallyflow_auth_expired', handleAuthExpired);
  }, []);

  const login = async (credentials: { username: string; password: string }): Promise<AuthResponse> => {
    const res = await api.post<AuthResponse>('/auth/login', credentials);
    const data = res.data;

    const u: User = {
      username: data.username,
      role: data.role,
      full_name: data.full_name,
      assigned_companies: data.assigned_companies,
      permissions: data.permissions,
      is_active: true,
      must_change_password: data.must_change_password,
    };

    sessionStorage.setItem('tallyflow_token', data.access_token);
    sessionStorage.setItem('tallyflow_user', JSON.stringify(u));
    setToken(data.access_token);
    setUser(u);

    // Set default company
    if (data.assigned_companies && data.assigned_companies.length > 0) {
      if (data.assigned_companies[0] !== 'ALL') {
        setSelectedCompany(data.assigned_companies[0]);
      }
    }

    return data;
  };

  const refreshUser = async () => {
    if (!token) return;
    try {
      const res = await api.get<User>('/auth/me');
      setUser(res.data);
      sessionStorage.setItem('tallyflow_user', JSON.stringify(res.data));
    } catch {
      // Ignored if expired
    }
  };

  const updateUserPassword = async (passwords: { old_password: string; new_password: string }) => {
    await api.post('/auth/change-password', passwords);
    if (user) {
      const updated = { ...user, must_change_password: false };
      setUser(updated);
      sessionStorage.setItem('tallyflow_user', JSON.stringify(updated));
    }
  };

  const isAdmin = useCallback(() => {
    return user?.role === 'admin';
  }, [user]);

  const hasPermission = useCallback(
    (perm: Permission) => {
      if (!user) return false;
      if (user.role === 'admin') return true;
      if (user.permissions.includes('ALL')) return true;
      return user.permissions.includes(perm);
    },
    [user]
  );

  const canAccessCompany = useCallback(
    (comp: string) => {
      if (!user) return false;
      if (user.role === 'admin') return true;
      if (user.assigned_companies.includes('ALL')) return true;
      return user.assigned_companies.map((c) => c.toLowerCase()).includes(comp.toLowerCase());
    },
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!token && !!user,
        loading: false,
        assignedCompanies: user?.assigned_companies || [],
        selectedCompany,
        setSelectedCompany,
        login,
        logout,
        updateUserPassword,
        hasPermission,
        isAdmin,
        canAccessCompany,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
};

