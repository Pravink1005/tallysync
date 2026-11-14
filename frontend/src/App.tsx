import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from './context/ThemeContext';
import { ToastProvider } from './context/ToastContext';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ErrorBoundary } from './components/Common/ErrorBoundary';

import { AppLayout } from './components/Layout/AppLayout';
import { LoginPage } from './pages/LoginPage';
import { AddBillPage } from './pages/AddBillPage';
import { PayBillPage } from './pages/PayBillPage';
import { UnpaidBillsPage } from './pages/UnpaidBillsPage';
import { SupplierStatementsPage } from './pages/SupplierStatementsPage';
import { AuditLogsPage } from './pages/AuditLogsPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
      staleTime: 5000,
    },
  },
});

interface ProtectedRouteProps {
  children: React.ReactNode;
}

const ProtectedRoute: React.FC<ProtectedRouteProps> = ({ children }) => {
  const { isAuthenticated, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background text-text">
        <div className="flex items-center gap-2 text-sm font-medium">
          <div className="w-4 h-4 border-2 border-primary border-t-transparent rounded-full animate-spin" />
          <span>Verifying TallyFlow session...</span>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return <>{children}</>;
};

const DefaultRedirect: React.FC = () => {
  const { hasPermission } = useAuth();
  if (hasPermission('unpaid_bills')) {
    return <Navigate to="/unpaid-bills" replace />;
  }
  if (hasPermission('add_bill')) {
    return <Navigate to="/add-bill" replace />;
  }
  if (hasPermission('pay_bill')) {
    return <Navigate to="/pay-bill" replace />;
  }
  if (hasPermission('all_suppliers')) {
    return <Navigate to="/suppliers" replace />;
  }
  return <Navigate to="/unpaid-bills" replace />;
};

export default function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider>
              <BrowserRouter>
                <Routes>
                  <Route path="/login" element={<LoginPage />} />

                  <Route
                    path="/"
                    element={
                      <ProtectedRoute>
                        <AppLayout />
                      </ProtectedRoute>
                    }
                  >
                    <Route index element={<DefaultRedirect />} />
                    <Route path="add-bill" element={<AddBillPage />} />
                    <Route path="pay-bill" element={<PayBillPage />} />
                    <Route path="unpaid-bills" element={<UnpaidBillsPage />} />
                    <Route path="suppliers" element={<SupplierStatementsPage />} />
                    <Route path="audit-logs" element={<AuditLogsPage />} />
                  </Route>

                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </BrowserRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
