import React from 'react';
import type { LucideIcon } from 'lucide-react';

const ICON: Record<string, string> = { primary: 'text-primary', info: 'text-info', warn: 'text-warn', success: 'text-success', error: 'text-error' };

/** The title row of every page: icon, title, one line of help, and (on the right) the page's company drop-down or buttons. */
export const PageHeader: React.FC<{
  icon: LucideIcon;
  title: string;
  subtitle?: React.ReactNode;
  tone?: 'primary' | 'info' | 'warn' | 'success' | 'error';
  actions?: React.ReactNode;
  /** For the entry screens, where every row of height counts. */
  compact?: boolean;
}> = ({ icon: Icon, title, subtitle, tone = 'primary', actions, compact }) => (
  <div className={`flex flex-wrap items-end justify-between ${compact ? 'gap-2' : 'gap-3'}`}>
    <div className="min-w-0">
      <h2 className={`${compact ? 'text-lg' : 'text-xl'} font-bold text-text flex items-center gap-2`}>
        <Icon className={`${compact ? 'w-5 h-5' : 'w-6 h-6'} shrink-0 ${ICON[tone]}`} aria-hidden="true" /> {title}
      </h2>
      {subtitle && <p className={`${compact ? 'text-xs mt-0.5' : 'text-sm mt-1'} text-text-muted max-w-3xl`}>{subtitle}</p>}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);
