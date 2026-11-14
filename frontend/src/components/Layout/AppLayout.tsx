import React, { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { Header } from './Header';
import { Navbar } from './Navbar';
import { SettingsModal } from '../Modals/SettingsModal';
import { UserManagementModal } from '../Modals/UserManagementModal';
import { useAuth } from '../../context/AuthContext';
import { ShieldAlert } from 'lucide-react';

export const AppLayout: React.FC = () => {
  const { user } = useAuth();
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [isUserMgmtOpen, setIsUserMgmtOpen] = useState(false);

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

      {/* Navigation Tabs */}
      <Navbar />

      {/* Main Content Area */}
      <main className="flex-1 p-4 md:p-6 max-w-7xl w-full mx-auto">
        <Outlet />
      </main>

      {/* Footer */}
      <footer className="border-t border-border bg-surface px-4 py-2 text-2xs text-text-muted flex items-center justify-between">
        <div>TallyFlow 2.0 &bull; Statutory MCA-Compliant ERP Automation</div>
        <div>Tally Prime Port 9000 &bull; PostgreSQL / SQLite Enterprise Engine</div>
      </footer>

      {/* Modals */}
      <SettingsModal isOpen={isSettingsOpen} onClose={() => setIsSettingsOpen(false)} />
      <UserManagementModal isOpen={isUserMgmtOpen} onClose={() => setIsUserMgmtOpen(false)} />
    </div>
  );
};
