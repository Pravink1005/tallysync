import { LogoMark, BRAND_FLOW_TEAL } from '../components/Brand/Logo';
import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Lock, User, ArrowRight, ShieldCheck, AlertCircle, Eye, EyeOff } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const { login } = useAuth();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setIsLoading(true);

    try {
      const data = await login({ username, password });
      if (data.role === 'admin' || data.permissions.includes('add_bill')) {
        navigate('/add-bill');
      } else if (data.permissions.includes('unpaid_bills')) {
        navigate('/to-pay');
      } else if (data.permissions.includes('pay_bill')) {
        navigate('/pay-bill');
      } else if (data.permissions.includes('all_suppliers')) {
        navigate('/suppliers');
      } else if (data.permissions.includes('add_invoice')) {
        navigate('/add-invoice');
      } else if (data.permissions.includes('receive_payment')) {
        navigate('/receive-payment');
      } else if (data.permissions.includes('customers')) {
        navigate('/customers');
      } else if (data.permissions.includes('reports')) {
        navigate('/reports');
      } else if (data.permissions.includes('pending')) {
        navigate('/pending');
      } else {
        navigate('/suppliers');
      }
    } catch (err: any) {
      const msg = err.response?.data?.detail || 'Invalid credentials or connection failure';
      setErrorMessage(msg);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-background flex flex-col justify-center items-center p-4">
      <div className="max-w-md w-full bg-surface border border-border rounded-lg shadow-xl p-6 space-y-6">
        {/* Brand Lockup */}
        <div className="flex flex-col items-center text-center space-y-2">
          <LogoMark size={96} className="drop-shadow-lg" />
          <h1 className="text-3xl tracking-tight">
            <span className="font-extrabold text-text">Tally</span>
            <span className="font-normal" style={{ color: BRAND_FLOW_TEAL }}>Flow</span>
          </h1>
          <p className="text-sm text-text-muted pt-1">Post bills &amp; payments straight into Tally Prime</p>
        </div>

        {/* Error message */}
        {errorMessage && (
          <div className="p-3 bg-error/10 border border-error/30 rounded text-xs text-error flex items-start gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{errorMessage}</span>
          </div>
        )}

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-4" autoComplete="off">
          <div>
            <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
              Username
            </label>
            <div className="relative">
              <User className="w-4 h-4 text-text-muted absolute left-3 top-2.5" />
              <input
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Username"
                autoComplete="off"
                className="w-full bg-background border border-border text-text text-xs rounded pl-9 pr-3 py-2 focus:outline-none focus:border-primary transition-colors font-medium"
              />
            </div>
          </div>

          <div>
            <label className="block text-2xs uppercase tracking-wider text-text-muted font-bold mb-1">
              Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-text-muted absolute left-3 top-2.5" />
              <input
                type={showPassword ? 'text' : 'password'}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Password"
                autoComplete="new-password"
                className="w-full bg-background border border-border text-text text-xs rounded pl-9 pr-10 py-2 focus:outline-none focus:border-primary transition-colors font-mono"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-2.5 top-2 text-text-muted hover:text-text p-0.5 rounded transition-colors cursor-pointer"
                title={showPassword ? 'Hide password' : 'Show password'}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showPassword ? (
                  <EyeOff className="w-4 h-4 text-primary" />
                ) : (
                  <Eye className="w-4 h-4" />
                )}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={isLoading}
            className="w-full bg-primary hover:bg-primary-hover text-white font-bold text-xs py-2 px-4 rounded shadow flex items-center justify-center gap-2 transition-colors disabled:opacity-50"
          >
            <span>{isLoading ? 'Verifying...' : 'Sign In to TallyFlow'}</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </form>

        {/* Security Notice */}
        <div className="pt-2 border-t border-border flex items-center justify-between text-2xs text-text-muted">
          <div className="flex items-center gap-1">
            <ShieldCheck className="w-3.5 h-3.5 text-primary-light" />
            <span>MCA Rule 3(1) audit log</span>
          </div>
          <div>Works with Tally Prime</div>
        </div>
      </div>
    </div>
  );
};

