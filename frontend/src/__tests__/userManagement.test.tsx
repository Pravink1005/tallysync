import React from 'react';
import '@testing-library/jest-dom';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { UserManagementModal } from '../components/Modals/UserManagementModal';
import { AuthProvider } from '../context/AuthContext';
import { ToastProvider } from '../context/ToastContext';

// Mock api service
vi.mock('../services/api', () => ({
  default: {
    get: vi.fn((url: string) => {
      if (url === '/users') {
        return Promise.resolve({
          data: [
            {
              id: 1,
              username: 'admin',
              role: 'admin',
              full_name: 'System Administrator',
              assigned_companies: ['ALL'],
              permissions: ['ALL'],
              is_active: true,
            },
            {
              id: 2,
              username: 'pravin',
              role: 'customer',
              full_name: 'Pravin',
              assigned_companies: ['Demo_new'],
              permissions: ['add_bill', 'pay_bill', 'unpaid_bills'],
              is_active: true,
            },
          ],
        });
      }
      if (url === '/companies') {
        return Promise.resolve({ data: { companies: ['Demo', 'Demo_new', 'SK LLP'] } });
      }
      return Promise.resolve({ data: {} });
    }),
    post: vi.fn(() => Promise.resolve({ data: { success: true } })),
    patch: vi.fn(() => Promise.resolve({ data: { success: true } })),
    delete: vi.fn(() => Promise.resolve({ data: { success: true } })),
  },
}));

const renderWithProviders = (ui: React.ReactElement) => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>{ui}</AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
};

describe('UserManagementModal RBAC and Auto-fill Tests', () => {
  it('renders modal with registered users tab and displays edit button for admin and users', async () => {
    renderWithProviders(<UserManagementModal isOpen={true} onClose={() => {}} />);

    expect(screen.getByText(/User Administration & RBAC/i)).toBeDefined();
    expect(screen.getByText(/Provision New User/i)).toBeDefined();

    // Wait for users to load
    const adminElements = await screen.findAllByText('admin');
    expect(adminElements.length).toBeGreaterThanOrEqual(1);

    const pravinUser = await screen.findByText('pravin');
    expect(pravinUser).toBeDefined();

    // Check that Edit buttons exist
    const editButtons = screen.getAllByRole('button', { name: /Edit/i });
    expect(editButtons.length).toBeGreaterThanOrEqual(2);
  });

  it('clicking Edit on a user opens the Edit view with full name editable', async () => {
    renderWithProviders(<UserManagementModal isOpen={true} onClose={() => {}} />);

    const editButtons = await screen.findAllByRole('button', { name: /Edit/i });
    fireEvent.click(editButtons[0]); // Edit admin

    expect(screen.getByText(/Edit User:/i)).toBeDefined();
    const fullNameInput = screen.getByPlaceholderText(/e.g. Ramesh Kumar or Administrator Name/i) as HTMLInputElement;
    expect(fullNameInput.value).toBe('System Administrator');

    // Admin should see administrator full access note and scope sections should not appear
    expect(screen.getByText(/Administrator Full System Access/i)).toBeDefined();
    expect(screen.queryByText(/1. Company Scope Assignment/i)).toBeNull();
    expect(screen.queryByText(/2. Feature Access Permissions/i)).toBeNull();
  });

  it('in Provision New User tab, switching role to admin hides sections 1 and 2', async () => {
    renderWithProviders(<UserManagementModal isOpen={true} onClose={() => {}} />);

    const provisionTab = screen.getByRole('button', { name: /Provision New User/i });
    fireEvent.click(provisionTab);

    // Initial state: customer role -> sections 1 and 2 are visible
    expect(screen.getByText(/1. Company Scope Assignment/i)).toBeDefined();
    expect(screen.getByText(/2. Feature Access Permissions/i)).toBeDefined();

    // Inputs have proper autoComplete attributes to prevent browser autofill
    const userInput = screen.getByPlaceholderText(/e.g. accountant1/i);
    expect(userInput.getAttribute('autocomplete')).toBe('off');

    const passInput = screen.getByPlaceholderText(/Min 8 characters/i);
    expect(passInput.getAttribute('autocomplete')).toBe('new-password');

    // Change role to Administrator
    const roleSelect = screen.getByDisplayValue(/Customer \/ Standard Operator/i);
    fireEvent.change(roleSelect, { target: { value: 'admin' } });

    // Now sections 1 & 2 must be hidden, and admin access message is shown
    expect(screen.queryByText(/1. Company Scope Assignment/i)).toBeNull();
    expect(screen.queryByText(/2. Feature Access Permissions/i)).toBeNull();
    expect(screen.getByText(/Administrator Full System Access/i)).toBeDefined();
  });
});
