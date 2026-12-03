import React, { createContext, useContext, useState, useCallback } from 'react';
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';

export type ToastType = 'success' | 'error' | 'info';

export interface ToastMessage {
  id: string;
  type: ToastType;
  title: string;
  message?: string;
}

export interface ToastOptions {
  type: ToastType;
  title: string;
  message?: string;
}

interface ToastContextType {
  toast: (type: ToastType, title: string, message?: string) => void;
  addToast: (optionsOrType: ToastOptions | ToastType, title?: string, message?: string) => void;
  success: (title: string, message?: string) => void;
  error: (title: string, message?: string) => void;
  info: (title: string, message?: string) => void;
}

const ToastContext = createContext<ToastContextType | undefined>(undefined);

let globalToastHandler: ((type: ToastType, title: string, message?: string) => void) | null = null;

export const showGlobalToast = (type: ToastType, title: string, message?: string) => {
  if (globalToastHandler) {
    globalToastHandler(type, title, message);
  }
};

const formatMessage = (msg: any): string => {
  if (typeof msg === 'string') return msg;
  if (!msg) return '';
  if (Array.isArray(msg)) {
    return msg.map((item) => (typeof item === 'object' ? item.msg || JSON.stringify(item) : String(item))).join('; ');
  }
  if (typeof msg === 'object') {
    return msg.msg || msg.detail || JSON.stringify(msg);
  }
  return String(msg);
};

export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const addToast = useCallback((optionsOrType: ToastOptions | ToastType, title?: string, message?: any) => {
    const id = Math.random().toString(36).substring(2, 9);
    let item: ToastMessage;
    if (typeof optionsOrType === 'object') {
      item = {
        id,
        type: optionsOrType.type,
        title: String(optionsOrType.title || ''),
        message: formatMessage(optionsOrType.message),
      };
    } else {
      item = {
        id,
        type: optionsOrType,
        title: String(title || ''),
        message: formatMessage(message),
      };
    }
    let duplicate = false;
    setToasts((prev) => {
      // Several screens often fail at once with the same error (e.g. Tally
      // offline), and a failed request is reported both by the API layer and by
      // the screen with different titles: show each message only once.
      duplicate = prev.some(
        (t) => t.type === item.type && (item.message ? t.message === item.message : t.title === item.title),
      );
      return duplicate ? prev : [...prev, item];
    });
    setTimeout(() => {
      if (!duplicate) removeToast(id);
    }, 4500);
  }, [removeToast]);

  globalToastHandler = addToast;

  const success = useCallback((title: string, message?: string) => addToast('success', title, message), [addToast]);
  const error = useCallback((title: string, message?: string) => addToast('error', title, message), [addToast]);
  const info = useCallback((title: string, message?: string) => addToast('info', title, message), [addToast]);

  return (
    <ToastContext.Provider value={{ toast: addToast, addToast, success, error, info }}>
      {children}
      {/* Toast Container */}
      <div className="fixed bottom-12 right-4 z-50 flex flex-col-reverse gap-2 max-w-sm w-full pointer-events-none">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`pointer-events-auto flex items-start gap-3 p-3 rounded border shadow-lg transition-all duration-200 ${
              t.type === 'success'
                ? 'bg-surface border-success text-text'
                : t.type === 'error'
                ? 'bg-surface border-error text-text'
                : 'bg-surface border-primary text-text'
            }`}
          >
            {t.type === 'success' && <CheckCircle2 className="w-5 h-5 text-success shrink-0 mt-0.5" />}
            {t.type === 'error' && <AlertCircle className="w-5 h-5 text-error shrink-0 mt-0.5" />}
            {t.type === 'info' && <Info className="w-5 h-5 text-primary-light shrink-0 mt-0.5" />}
            <div className="flex-1">
              <div className="font-semibold text-xs text-text">{t.title}</div>
              {t.message && <div className="text-2xs text-text-muted mt-0.5">{t.message}</div>}
            </div>
            <button
              onClick={() => removeToast(t.id)}
              className="text-text-muted hover:text-text p-1 transition-colors"
              aria-label="Dismiss toast"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
};

export const useToast = () => {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast must be used within ToastProvider');
  return ctx;
};

