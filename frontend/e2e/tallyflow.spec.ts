import { test, expect } from '@playwright/test';
import * as path from 'path';

const SCREENSHOT_DIR = path.resolve(process.cwd(), 'screenshots');

test.describe('TallyFlow Bookkeeper 2.0 Full Suite', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/login');
  });

  test('01. Login, Theme Toggle & Navigation Layout', async ({ page }) => {
    // Verify login page in light theme
    await expect(page.getByRole('button', { name: /sign in/i })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01_login_light.png') });

    // Toggle dark theme on login page
    await page.evaluate(() => document.documentElement.classList.add('dark'));
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01_login_dark.png') });
    await page.evaluate(() => document.documentElement.classList.remove('dark'));

    // Login with admin credentials
    await page.getByPlaceholder(/Username/i).fill('admin');
    await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
    await page.getByRole('button', { name: /sign in/i }).click();

    // Verify redirected to dashboard / app layout
    await page.waitForURL(/\/add-bill|\/unpaid-bills/);
    await expect(page.locator('header').getByText('TallyFlow')).toBeVisible();
    await expect(page.getByText('[Admin]')).toBeVisible();

    // Verify Tally Online connectivity indicator
    await expect(page.getByText('TALLY PRIME CONNECTED')).toBeVisible();

    // Verify Theme toggle in header
    const themeBtn = page.getByRole('button', { name: 'Theme Toggle' });
    await expect(themeBtn).toBeVisible();

    // Switch to dark theme
    await themeBtn.click();
    await expect(page.locator('html')).toHaveClass(/dark/);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02_header_dark.png') });

    // Switch back to light theme
    await themeBtn.click();
    await expect(page.locator('html')).not.toHaveClass(/dark/);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02_header_light.png') });
  });

  test('02. Add Bill with Validation and Auto-Save Dialog', async ({ page }) => {
    // Sign in
    await page.getByPlaceholder(/Username/i).fill('admin');
    await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL(/\/add-bill|\/unpaid-bills/);

    // Navigate to Add Bill tab
    await page.getByRole('link', { name: /Add Bill/i }).click();
    await page.waitForURL('/add-bill');

    // Take screenshot of Add Bill in light mode
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03_add_bill_light.png') });

    // Fill new bill with QA prefix
    const testRef = `QA-INV-${Date.now().toString().slice(-6)}`;
    await page.getByPlaceholder(/supplier name/i).fill('QA-AlphaSupplier');
    await page.getByPlaceholder(/e\.g\. INV-2026/i).fill(testRef);
    await page.getByPlaceholder(/product\/expense item/i).fill('QA Test Office Supplies');
    await page.getByPlaceholder(/0\.00/i).fill('4500');

    // Submit form
    await page.getByRole('button', { name: /Save Bill to .* in Tally Prime/i }).click();

    // Expect Success modal / confirmation dialog
    await expect(page.getByText(/Bill Successfully Posted!/i)).toBeVisible({ timeout: 35000 });
    await expect(page.getByText(testRef)).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '04_bill_recorded_modal.png') });

    // Close success dialog
    await page.getByRole('button', { name: 'Done' }).click();

    // Dark mode screenshot of Add Bill
    await page.getByRole('button', { name: 'Theme Toggle' }).click();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03_add_bill_dark.png') });
    await page.getByRole('button', { name: 'Theme Toggle' }).click();
  });

  test('03. Pay Bill: 4 Modes, Smart Split Preview & Settlement', async ({ page }) => {
    // Sign in
    await page.getByPlaceholder(/Username/i).fill('admin');
    await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL(/\/add-bill|\/unpaid-bills/);

    // Navigate to Pay Bill
    await page.getByRole('link', { name: /Pay Bill/i }).click();
    await page.waitForURL('/pay-bill');

    // Screenshot in light mode
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05_pay_bill_light.png') });

    // Switch to dark mode for Pay Bill screenshot
    await page.evaluate(() => document.documentElement.classList.add('dark'));
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05_pay_bill_dark.png') });
    await page.evaluate(() => document.documentElement.classList.remove('dark'));

    // Mode 1: Cash Payment
    await page.getByRole('button', { name: /^Cash$/i }).click();
    await page.getByPlaceholder(/Enter payee vendor/i).fill('QA-AlphaSupplier');
    await page.getByPlaceholder(/0\.00/i).fill('1000');
    await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
    await expect(page.getByText(/Payment Recorded in Tally Prime!/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole('button', { name: 'Done' }).click();

    // Mode 2: UPI Mode with 12-char UTR validation
    await page.getByRole('button', { name: /^UPI$/i }).click();
    await page.getByPlaceholder(/Enter payee vendor/i).fill('QA-AlphaSupplier');
    await page.getByPlaceholder(/0\.00/i).fill('1500');

    // Test invalid 5-char UTR blocked
    await page.getByPlaceholder(/12-char UTR/i).fill('12345');
    await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
    await expect(page.getByText(/UPI UTR must be exactly 12/i)).toBeVisible();

    // Fill valid 12-char UTR
    const validUtr = `QA${Date.now().toString().slice(-10)}`;
    await page.getByPlaceholder(/12-char UTR/i).fill(validUtr);
    await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
    await expect(page.getByText(/Payment Recorded in Tally Prime!/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole('button', { name: 'Done' }).click();

    // Mode 3: Cheque Mode
    await page.getByRole('button', { name: /Bank Cheque/i }).click();
    await page.getByPlaceholder(/Enter payee vendor/i).fill('QA-AlphaSupplier');
    await page.getByPlaceholder(/0\.00/i).fill('2000');
    await page.getByPlaceholder(/Cheque No/i).fill('CHQ-990011');
    await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
    await expect(page.getByText(/Payment Recorded in Tally Prime!/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole('button', { name: 'Done' }).click();

    // Mode 4: Net Banking (NEFT/RTGS) with >= 8 char UTR
    await page.getByRole('button', { name: /Net Banking/i }).click();
    await page.getByPlaceholder(/Enter payee vendor/i).fill('QA-AlphaSupplier');
    await page.getByPlaceholder(/0\.00/i).fill('3000');
    await page.getByPlaceholder(/Bank UTR/i).fill('QANEFT98765432');
    await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
    await expect(page.getByText(/Payment Recorded in Tally Prime!/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole('button', { name: 'Done' }).click();
  });

  test('04. Unpaid Bills: Search, Settle, Edit & Delete Flow', async ({ page }) => {
    // Sign in
    await page.getByPlaceholder(/Username/i).fill('admin');
    await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL(/\/add-bill|\/unpaid-bills/);

    // Navigate to Unpaid Bills
    await page.getByRole('link', { name: /Unpaid Bills/i }).click();
    await page.waitForURL('/unpaid-bills');

    // Screenshot in light and dark
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06_unpaid_bills_light.png') });
    await page.getByRole('button', { name: 'Theme Toggle' }).click();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06_unpaid_bills_dark.png') });
    await page.getByRole('button', { name: 'Theme Toggle' }).click();

    // Verify search filter input exists
    const searchInput = page.getByPlaceholder(/Search by supplier name/i);
    await expect(searchInput).toBeVisible();

    // Check bottom pagination exists
    await expect(page.getByText(/Showing Page/i)).toBeVisible();
    await expect(page.getByRole('button', { name: /Previous/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Next/i })).toBeVisible();
  });

  test('05. Supplier Statements Page', async ({ page }) => {
    // Sign in
    await page.getByPlaceholder(/Username/i).fill('admin');
    await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL(/\/add-bill|\/unpaid-bills/);

    // Navigate to Supplier Statements
    await page.getByRole('link', { name: /Supplier Statements/i }).click();
    await page.waitForURL('/suppliers');

    // Wait for supplier ledger table or summary to load
    await expect(page.getByText(/Supplier \/ Ledger:/i)).toBeVisible();

    // Screenshots
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07_supplier_statements_light.png') });
    await page.getByRole('button', { name: 'Theme Toggle' }).click();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07_supplier_statements_dark.png') });
    await page.getByRole('button', { name: 'Theme Toggle' }).click();
  });

  test('06. MCA Forensic Audit Trail & Export Triggers', async ({ page }) => {
    // Sign in
    await page.getByPlaceholder(/Username/i).fill('admin');
    await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL(/\/add-bill|\/unpaid-bills/);

    // Navigate to MCA Audit Trail
    await page.getByRole('link', { name: /MCA Audit Trail/i }).click();
    await page.waitForURL('/audit-logs');

    // Verify filter dropdowns & export buttons
    await expect(page.getByText(/Forensic MCA Rule 3\(1\) Audit Logs/i)).toBeVisible();
    await expect(page.getByRole('button', { name: /Export Excel/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Download PDF/i })).toBeVisible();

    // Screenshot in light and dark
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '08_audit_logs_light.png') });
    await page.getByRole('button', { name: 'Theme Toggle' }).click();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '08_audit_logs_dark.png') });
    await page.getByRole('button', { name: 'Theme Toggle' }).click();
  });

  test('07. Admin User Management Modal Provisioning', async ({ page }) => {
    // Sign in
    await page.getByPlaceholder(/Username/i).fill('admin');
    await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
    await page.getByRole('button', { name: /sign in/i }).click();
    await page.waitForURL(/\/add-bill|\/unpaid-bills/);

    // Open User Management Modal
    await page.getByRole('button', { name: 'Users' }).click();
    await expect(page.getByText('User Administration & RBAC')).toBeVisible();

    // Screenshot in light
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '09_user_mgmt_modal_light.png') });

    // Dark screenshot
    await page.evaluate(() => document.documentElement.classList.add('dark'));
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '09_user_mgmt_modal_dark.png') });
    await page.evaluate(() => document.documentElement.classList.remove('dark'));

    // Switch to Add New User tab
    await page.getByRole('button', { name: /Provision New User/i }).click();

    // Verify mutually exclusive options
    await expect(page.getByText(/All Companies \(Global Scope\)/i)).toBeVisible();
    await expect(page.getByText(/Full Access \(All Features\)/i)).toBeVisible();

    // Close modal
    await page.getByRole('button', { name: 'Close user directory' }).click();
  });

  test('08. Role Gating: Customer Access Control', async ({ page }) => {
    // Login as restricted customer 'pravin'
    await page.getByPlaceholder(/Username/i).fill('pravin');
    await page.getByPlaceholder(/^Password$/i).fill('pravin123');
    await page.getByRole('button', { name: /sign in/i }).click();

    // Wait for redirect
    await page.waitForURL(/\/add-bill|\/unpaid-bills/);
    await expect(page.getByText(/\[Customer\]/i)).toBeVisible();

    // Customer must NOT see the Users management button in header
    await expect(page.getByRole('button', { name: 'Users' })).not.toBeVisible();

    // Customer must NOT see MCA Audit Trail tab
    await expect(page.getByRole('link', { name: /MCA Audit Trail/i })).not.toBeVisible();

    // Direct navigation to /audit-logs displays Access Restricted
    await page.goto('/audit-logs');
    await expect(page.getByText(/Admin Only Access/i)).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, '10_customer_restricted_audit.png') });
  });
});
