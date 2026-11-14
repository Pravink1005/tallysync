import React from 'react';
import '@testing-library/jest-dom';
import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import { LoginPage } from '../pages/LoginPage';
import { AuthProvider } from '../context/AuthContext';
import { ToastProvider } from '../context/ToastContext';
import { ThemeProvider } from '../context/ThemeContext';

describe('LoginPage Component', () => {
  it('renders login form with blank username and password initially', () => {
    render(
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <BrowserRouter>
              <LoginPage />
            </BrowserRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    );

    const userInput = screen.getByPlaceholderText(/Username/i) as HTMLInputElement;
    const passInput = screen.getByPlaceholderText(/^Password$/i) as HTMLInputElement;

    expect(userInput.value).toBe('');
    expect(passInput.value).toBe('');
    expect(passInput.type).toBe('password');
    expect(screen.getByRole('button', { name: /sign in/i })).toBeDefined();
  });

  it('toggles password visibility when eye icon button is clicked', () => {
    render(
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <BrowserRouter>
              <LoginPage />
            </BrowserRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    );

    const passInput = screen.getByPlaceholderText(/^Password$/i) as HTMLInputElement;
    expect(passInput.type).toBe('password');

    const toggleBtn = screen.getByLabelText(/Show password/i);
    fireEvent.click(toggleBtn);
    expect(passInput.type).toBe('text');

    const hideBtn = screen.getByLabelText(/Hide password/i);
    fireEvent.click(hideBtn);
    expect(passInput.type).toBe('password');
  });

  it('updates input fields when typed into', () => {
    render(
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <BrowserRouter>
              <LoginPage />
            </BrowserRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    );

    const userInput = screen.getByPlaceholderText(/Username/i) as HTMLInputElement;
    fireEvent.change(userInput, { target: { value: 'testuser' } });
    expect(userInput.value).toBe('testuser');

    const passInput = screen.getByPlaceholderText(/^Password$/i) as HTMLInputElement;
    fireEvent.change(passInput, { target: { value: 'secretpass' } });
    expect(passInput.value).toBe('secretpass');
  });
});

import { ComboboxSelect } from '../components/ComboboxSelect';

describe('ComboboxSelect Component', () => {
  it('renders with placeholder and opens dropdown on click', () => {
    const handleChange = () => {};
    render(
      <ComboboxSelect
        label="Supplier / Vendor"
        value=""
        onChange={handleChange}
        options={['Pravin LLP', 'Blue Star']}
        placeholder="Type or select supplier"
        addNewPrompt="➕ Add New Supplier"
      />
    );

    expect(screen.getByPlaceholderText(/Type or select supplier/i)).toBeDefined();
    const input = screen.getByPlaceholderText(/Type or select supplier/i);
    fireEvent.focus(input);

    expect(screen.getByText('Pravin LLP')).toBeDefined();
    expect(screen.getByText('Blue Star')).toBeDefined();
  });

  it('filters options and shows add new custom option when typing', () => {
    let selected = '';
    const handleChange = (val: string) => {
      selected = val;
    };
    render(
      <ComboboxSelect
        label="Supplier / Vendor"
        value={selected}
        onChange={handleChange}
        options={['Pravin LLP', 'Blue Star']}
        placeholder="Type or select supplier"
        addNewPrompt="➕ Add New Supplier"
      />
    );

    const input = screen.getByPlaceholderText(/Type or select supplier/i);
    fireEvent.change(input, { target: { value: 'New Vendor XYZ' } });

    expect(screen.getByText(/➕ Add New Supplier/i)).toBeDefined();
  });
});
