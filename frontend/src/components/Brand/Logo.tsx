import React from 'react';
import markUrl from '../../assets/tallyflow-mark.png';

/** Brand colours taken from the TallyFlow logo artwork. */
export const BRAND_FLOW_TEAL = '#32C4CD';

/** The "TF" brand mark (transparent PNG, works on dark and light themes). `size` is its height. */
export const LogoMark: React.FC<{ size?: number; className?: string }> = ({ size = 36, className = '' }) => (
  <img
    src={markUrl}
    height={size}
    style={{ height: size, width: 'auto' }}
    alt="TallyFlow"
    draggable={false}
    className={`select-none object-contain ${className}`}
  />
);

/** Mark + "TallyFlow" wordmark (+ optional "ENTERPRISE GATEWAY" tagline), as in the logo artwork. */
export const Logo: React.FC<{ size?: number; showTagline?: boolean; className?: string }> = ({
  size = 36,
  showTagline = false,
  className = '',
}) => (
  <div className={`flex items-center gap-2.5 ${className}`}>
    <LogoMark size={size} />
    <div className="leading-none">
      <div className="tracking-tight" style={{ fontSize: Math.round(size * 0.6) }}>
        <span className="font-extrabold text-text">Tally</span>
        <span className="font-normal" style={{ color: BRAND_FLOW_TEAL }}>Flow</span>
      </div>
      {showTagline && (
        <div
          className="font-semibold uppercase text-text-muted mt-1"
          style={{ fontSize: Math.max(10, Math.round(size * 0.26)), letterSpacing: '0.22em' }}
        >
          Enterprise Gateway
        </div>
      )}
    </div>
  </div>
);
