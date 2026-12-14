import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, act, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../components/Layout/Header', () => ({ Header: () => null }));
vi.mock('../components/Layout/Sidebar', () => ({
  Sidebar: ({ rail, onToggle }: { rail: boolean; onToggle: () => void }) => <button onClick={onToggle}>{rail ? 'icons' : 'full'}</button>,
}));
vi.mock('../components/Modals/SettingsModal', () => ({ SettingsModal: () => null }));
vi.mock('../components/Modals/UserManagementModal', () => ({ UserManagementModal: () => null }));
vi.mock('../components/Modals/TallyChooserModal', () => ({ TallyChooserModal: () => null }));
vi.mock('../components/Tally/CompanyNotice', () => ({ CompanyNotice: () => null }));
vi.mock('../keyboard/KeyboardShortcuts', () => ({ KeyboardShortcuts: () => null }));
vi.mock('../components/Pending/PendingBanner', () => ({ PendingBanner: () => null }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ user: {} }) }));

import { AppLayout } from '../components/Layout/AppLayout';

const resize = (w: number) => act(() => { window.innerWidth = w; window.dispatchEvent(new Event('resize')); });
const menu = () => screen.getByRole('button').textContent;
const open = (w: number) => { window.innerWidth = w; render(<MemoryRouter><AppLayout /></MemoryRouter>); };

describe('the menu width follows the window', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => { cleanup(); window.innerWidth = 1024; });

  it('shrinks to icons when a wide window becomes phone width, and opens again when it is wide', () => {
    open(1920);
    expect(menu()).toBe('full');
    resize(390);
    expect(menu()).toBe('icons');
    resize(1920);
    expect(menu()).toBe('full');
  });

  it('opening it on a phone does not overwrite the choice saved on a wide screen', () => {
    localStorage.setItem('tallyflow_menu', 'open');
    open(390);
    expect(menu()).toBe('icons');
    fireEvent.click(screen.getByRole('button'));
    expect(menu()).toBe('full');
    fireEvent.click(screen.getByRole('button'));
    expect(localStorage.getItem('tallyflow_menu')).toBe('open');
    resize(1920);
    expect(menu()).toBe('full');
  });

  it('keeps the saved choice on a wide screen', () => {
    open(1920);
    fireEvent.click(screen.getByRole('button'));
    expect(menu()).toBe('icons');
    expect(localStorage.getItem('tallyflow_menu')).toBe('rail');
  });
});
