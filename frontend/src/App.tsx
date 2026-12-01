import React, { Suspense, lazy, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from './context/ThemeContext';
import { ToastProvider } from './context/ToastContext';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ErrorBoundary } from './components/Common/ErrorBoundary';

import { AppLayout } from './components/Layout/AppLayout';
import { handleEnterKey } from './keyboard/keyboard';

// Each screen is its own chunk, loaded when first opened (smaller first load).
const LoginPage = lazy(() => import('./pages/LoginPage').then((m) => ({ default: m.LoginPage })));
const AddBillPage = lazy(() => import('./pages/AddBillPage').then((m) => ({ default: m.AddBillPage })));
const PayBillPage = lazy(() => import('./pages/PayBillPage').then((m) => ({ default: m.PayBillPage })));
const SupplierStatementsPage = lazy(() =>
  import('./pages/SupplierStatementsPage').then((m) => ({ default: m.SupplierStatementsPage })),
);
const AuditLogsPage = lazy(() => import('./pages/AuditLogsPage').then((m) => ({ default: m.AuditLogsPage })));
const AddInvoicePage = lazy(() => import('./pages/AddInvoicePage').then((m) => ({ default: m.AddInvoicePage })));
const ReceivePaymentPage = lazy(() => import('./pages/ReceivePaymentPage').then((m) => ({ default: m.ReceivePaymentPage })));
const UnpaidInvoicesPage = lazy(() => import('./pages/UnpaidInvoicesPage').then((m) => ({ default: m.UnpaidInvoicesPage })));
const CustomerStatementsPage = lazy(() => import('./pages/CustomerStatementsPage').then((m) => ({ default: m.CustomerStatementsPage })));
const ToPayPage = lazy(() => import('./pages/ToPayPage').then((m) => ({ default: m.ToPayPage })));
const ReportsPage = lazy(() => import('./pages/ReportsPage').then((m) => ({ default: m.ReportsPage })));
const TdsHubPage = lazy(() => import('./pages/TdsHubPage').then((m) => ({ default: m.TdsHubPage })));
const PendingPage = lazy(() => import('./pages/PendingPage').then((m) => ({ default: m.PendingPage })));

const PageLoading: React.FC = () => (
  <div className="min-h-[40vh] flex items-center justify-center text-sm text-text-muted gap-2">
    <div className="w-4 h-4 border-2 border-primary border-t-transparent rounded-full animate-spin" />
    Loading...
  </div>
);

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
    return <Navigate to="/to-pay" replace />;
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
  if (hasPermission('add_invoice')) {
    return <Navigate to="/add-invoice" replace />;
  }
  if (hasPermission('receive_payment')) {
    return <Navigate to="/receive-payment" replace />;
  }
  if (hasPermission('customers')) {
    return <Navigate to="/customers" replace />;
  }
  if (hasPermission('reports')) {
    return <Navigate to="/reports" replace />;
  }
  if (hasPermission('pending')) {
    return <Navigate to="/pending" replace />;
  }
  return <Navigate to="/to-pay" replace />;
};

export default function App() {
  // Tally-style Enter = next field, everywhere (login, forms, dialogs).
  useEffect(() => {
    document.addEventListener('keydown', handleEnterKey);
    return () => document.removeEventListener('keydown', handleEnterKey);
  }, []);

  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider>
              <BrowserRouter>
                <Suspense fallback={<PageLoading />}>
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
                    <Route path="unpaid-bills" element={<Navigate to="/to-pay" replace />} />   {/* Unpaid Bills is now What to Pay */}
                    <Route path="suppliers" element={<SupplierStatementsPage />} />
                    <Route path="supplier-tax" element={<Navigate to="/tds?tab=pan" replace />} />   {/* Supplier PAN is a tab of TDS */}
                    <Route path="tds" element={<TdsHubPage />} />
                    <Route path="audit-logs" element={<AuditLogsPage />} />
                    <Route path="pending" element={<PendingPage />} />
                    <Route path="reports" element={<ReportsPage />} />
                    <Route path="to-pay" element={<ToPayPage />} />
                    <Route path="dashboard" element={<Navigate to="/reports" replace />} />
                    <Route path="add-invoice" element={<AddInvoicePage />} />
                    <Route path="receive-payment" element={<ReceivePaymentPage />} />
                    <Route path="unpaid-invoices" element={<UnpaidInvoicesPage />} />
                    <Route path="customers" element={<CustomerStatementsPage />} />
                  </Route>

                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
                </Suspense>
              </BrowserRouter>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
