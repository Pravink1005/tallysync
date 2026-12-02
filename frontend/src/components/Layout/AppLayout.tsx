import React, { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { Header } from './Header';
import { Sidebar } from './Sidebar';
import { SettingsModal } from '../Modals/SettingsModal';
import { UserManagementModal } from '../Modals/UserManagementModal';
import { TallyChooserModal } from '../Modals/TallyChooserModal';
import { CompanyNotice } from '../Tally/CompanyNotice';
import { KeyboardShortcuts } from '../../keyboard/KeyboardShortcuts';
import { PendingBanner } from '../Pending/PendingBanner';
import { useAuth } from '../../context/AuthContext';
import { ShieldAlert } from 'lucide-react';

export const AppLayout: React.FC = () => {
  const { user } = useAuth();
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [isUserMgmtOpen, setIsUserMgmtOpen] = useState(false);
  // The menu is open on a wide screen and a narrow strip of icons on a small one; the button remembers the choice
  const [rail, setRail] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem('tallyflow_menu');
      if (saved === 'rail' || saved === 'open') return saved === 'rail';
    } catch { /* not important */ }
    return typeof window !== 'undefined' && window.innerWidth < 1400;
  });
  const toggleRail = () => setRail((r) => { try { localStorage.setItem('tallyflow_menu', r ? 'open' : 'rail'); } catch { /* ok */ } return !r; });

  return (
    <div className="min-h-screen flex flex-col bg-background text-text">
      {/* Top Header */}
      <Header
        onOpenSettings={() => setIsSettingsOpen(true)}
        onOpenUserManagement={() => setIsUserMgmtOpen(true)}
      />

      {/* Must Change Password Banner */}
      {user?.must_change_password && (
        <div className="bg-accent/20 border-b border-accent/40 px-4 py-2 flex items-center justify-between text-xs text-text font-medium">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-accent shrink-0" />
            <span>
              <strong>Security Action Required:</strong> You are using the default admin password. Access to Tally Prime workflows is blocked until you change your password.
            </span>
          </div>
          <button
            onClick={() => setIsSettingsOpen(true)}
            className="px-2.5 py-1 bg-accent text-black font-bold text-2xs rounded shadow hover:brightness-105 shrink-0"
          >
            Change Password Now
          </button>
        </div>
      )}

      <div className="flex flex-1 min-h-0">
        <Sidebar rail={rail} onToggle={toggleRail} />
        <div className="flex-1 min-w-0 flex flex-col">
          <PendingBanner />
          <CompanyNotice />

          {/* Main Content Area */}
          <main className="flex-1 p-4 md:p-5 max-w-[1800px] w-full mx-auto">
            <Outlet />
          </main>

          {/* Footer */}
          <footer className="border-t border-border bg-surface px-4 py-2 text-2xs text-text-muted flex items-center justify-between">
            <div>TallyFlow &bull; Bills &amp; payments into Tally Prime</div>
            <div className="flex items-center gap-4">
              <span>Audit log as per MCA Companies (Accounts) Rules, 2014, Rule 3(1)</span>
              <span id="shortcuts-slot" />
            </div>
          </footer>
        </div>
      </div>

      {/* Modals */}
      <SettingsModal isOpen={isSettingsOpen} onClose={() => setIsSettingsOpen(false)} />
      <UserManagementModal isOpen={isUserMgmtOpen} onClose={() => setIsUserMgmtOpen(false)} />
      <TallyChooserModal />
      <KeyboardShortcuts />
    </div>
  );
};
