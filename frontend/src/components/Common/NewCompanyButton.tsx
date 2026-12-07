import React, { useState } from 'react';
import { Plus } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { CreateCompanyModal } from '../Modals/CreateCompanyModal';

/** "New company": TallyFlow fills Tally's own Company Creation screen (admin only; Tally must be open on this PC). */
export const NewCompanyButton: React.FC = () => {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  if (user?.role !== 'admin') return null;
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} title="Create a new company in Tally Prime"
        className="inline-flex items-center gap-1 px-3 py-2 text-xs font-bold text-primary bg-primary/10 hover:bg-primary/20 border border-primary/30 rounded-lg transition">
        <Plus className="w-3.5 h-3.5" /> New company
      </button>
      <CreateCompanyModal isOpen={open} onClose={() => setOpen(false)} />
    </>
  );
};
