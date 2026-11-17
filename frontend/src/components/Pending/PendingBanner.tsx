import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { CloudUpload } from 'lucide-react';
import { usePendingSummary, usePostPending } from './usePending';

/**
 * When Tally is back and entries saved offline are waiting, ask once:
 * "Post all to Tally" or "Review first". Never posts on its own.
 */
export const PendingBanner: React.FC = () => {
  const { data } = usePendingSummary();
  const post = usePostPending();
  const navigate = useNavigate();
  const location = useLocation();
  const [dismissedAt, setDismissedAt] = useState<number | null>(null);

  const open = data?.total_open ?? 0;
  if (!data || !data.tally_online || open === 0) return null;
  if (location.pathname === '/pending') return null; // the screen itself has the buttons
  if (dismissedAt !== null && dismissedAt >= open) return null; // hidden until more are saved

  return (
    <div className="bg-primary/10 border-b border-primary/30 px-4 py-2 flex flex-wrap items-center justify-between gap-2 text-xs text-text" role="status">
      <div className="flex items-center gap-2">
        <CloudUpload className="w-4 h-4 text-primary shrink-0" />
        <span>
          <strong>Tally Prime is back.</strong> {open} {open === 1 ? 'entry' : 'entries'} saved while it was offline{' '}
          {open === 1 ? 'is' : 'are'} waiting to be posted
          {data.failed ? ` (${data.failed} need${data.failed === 1 ? 's' : ''} attention)` : ''}.
        </span>
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => post.mutate(undefined)}
          disabled={post.isPending}
          className="px-3 py-1 rounded bg-primary text-white font-bold hover:bg-primary-hover disabled:opacity-50"
        >
          {post.isPending ? 'Posting...' : 'Post all to Tally'}
        </button>
        <button
          type="button"
          onClick={() => navigate('/pending')}
          className="px-3 py-1 rounded border border-border text-text hover:bg-surface-raised"
        >
          Review first
        </button>
        <button
          type="button"
          onClick={() => setDismissedAt(open)}
          className="px-2 py-1 text-text-muted hover:text-text"
          title="Hide until more entries are saved"
        >
          Later
        </button>
      </div>
    </div>
  );
};
