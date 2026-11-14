# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: tallyflow.spec.ts >> TallyFlow Bookkeeper 2.0 Full Suite >> 03. Pay Bill: 4 Modes, Smart Split Preview & Settlement
- Location: e2e\tallyflow.spec.ts:87:3

# Error details

```
Test timeout of 45000ms exceeded.
```

```
Error: locator.click: Test timeout of 45000ms exceeded.
Call log:
  - waiting for getByRole('button', { name: /^Cash$/i })

```

# Test source

```ts
  7   |   test.beforeEach(async ({ page }) => {
  8   |     await page.goto('/login');
  9   |   });
  10  | 
  11  |   test('01. Login, Theme Toggle & Navigation Layout', async ({ page }) => {
  12  |     // Verify login page in light theme
  13  |     await expect(page.getByRole('button', { name: /sign in/i })).toBeVisible();
  14  |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01_login_light.png') });
  15  | 
  16  |     // Toggle dark theme on login page
  17  |     await page.evaluate(() => document.documentElement.classList.add('dark'));
  18  |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '01_login_dark.png') });
  19  |     await page.evaluate(() => document.documentElement.classList.remove('dark'));
  20  | 
  21  |     // Login with admin credentials
  22  |     await page.getByPlaceholder(/Username/i).fill('admin');
  23  |     await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
  24  |     await page.getByRole('button', { name: /sign in/i }).click();
  25  | 
  26  |     // Verify redirected to dashboard / app layout
  27  |     await page.waitForURL(/\/add-bill|\/unpaid-bills/);
  28  |     await expect(page.locator('header').getByText('TallyFlow')).toBeVisible();
  29  |     await expect(page.getByText('[Admin]')).toBeVisible();
  30  | 
  31  |     // Verify Tally Online connectivity indicator
  32  |     await expect(page.getByText('TALLY PRIME CONNECTED')).toBeVisible();
  33  | 
  34  |     // Verify Theme toggle in header
  35  |     const themeBtn = page.getByRole('button', { name: 'Theme Toggle' });
  36  |     await expect(themeBtn).toBeVisible();
  37  | 
  38  |     // Switch to dark theme
  39  |     await themeBtn.click();
  40  |     await expect(page.locator('html')).toHaveClass(/dark/);
  41  |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02_header_dark.png') });
  42  | 
  43  |     // Switch back to light theme
  44  |     await themeBtn.click();
  45  |     await expect(page.locator('html')).not.toHaveClass(/dark/);
  46  |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '02_header_light.png') });
  47  |   });
  48  | 
  49  |   test('02. Add Bill with Validation and Auto-Save Dialog', async ({ page }) => {
  50  |     // Sign in
  51  |     await page.getByPlaceholder(/Username/i).fill('admin');
  52  |     await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
  53  |     await page.getByRole('button', { name: /sign in/i }).click();
  54  |     await page.waitForURL(/\/add-bill|\/unpaid-bills/);
  55  | 
  56  |     // Navigate to Add Bill tab
  57  |     await page.getByRole('link', { name: /Add Bill/i }).click();
  58  |     await page.waitForURL('/add-bill');
  59  | 
  60  |     // Take screenshot of Add Bill in light mode
  61  |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03_add_bill_light.png') });
  62  | 
  63  |     // Fill new bill with QA prefix
  64  |     const testRef = `QA-INV-${Date.now().toString().slice(-6)}`;
  65  |     await page.getByPlaceholder(/supplier name/i).fill('QA-AlphaSupplier');
  66  |     await page.getByPlaceholder(/e\.g\. INV-2026/i).fill(testRef);
  67  |     await page.getByPlaceholder(/product\/expense item/i).fill('QA Test Office Supplies');
  68  |     await page.getByPlaceholder(/0\.00/i).fill('4500');
  69  | 
  70  |     // Submit form
  71  |     await page.getByRole('button', { name: /Save Bill to .* in Tally Prime/i }).click();
  72  | 
  73  |     // Expect Success modal / confirmation dialog
  74  |     await expect(page.getByText(/Bill Successfully Posted!/i)).toBeVisible({ timeout: 35000 });
  75  |     await expect(page.getByText(testRef)).toBeVisible();
  76  |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '04_bill_recorded_modal.png') });
  77  | 
  78  |     // Close success dialog
  79  |     await page.getByRole('button', { name: 'Done' }).click();
  80  | 
  81  |     // Dark mode screenshot of Add Bill
  82  |     await page.getByRole('button', { name: 'Theme Toggle' }).click();
  83  |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '03_add_bill_dark.png') });
  84  |     await page.getByRole('button', { name: 'Theme Toggle' }).click();
  85  |   });
  86  | 
  87  |   test('03. Pay Bill: 4 Modes, Smart Split Preview & Settlement', async ({ page }) => {
  88  |     // Sign in
  89  |     await page.getByPlaceholder(/Username/i).fill('admin');
  90  |     await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
  91  |     await page.getByRole('button', { name: /sign in/i }).click();
  92  |     await page.waitForURL(/\/add-bill|\/unpaid-bills/);
  93  | 
  94  |     // Navigate to Pay Bill
  95  |     await page.getByRole('link', { name: /Pay Bill/i }).click();
  96  |     await page.waitForURL('/pay-bill');
  97  | 
  98  |     // Screenshot in light mode
  99  |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05_pay_bill_light.png') });
  100 | 
  101 |     // Switch to dark mode for Pay Bill screenshot
  102 |     await page.evaluate(() => document.documentElement.classList.add('dark'));
  103 |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '05_pay_bill_dark.png') });
  104 |     await page.evaluate(() => document.documentElement.classList.remove('dark'));
  105 | 
  106 |     // Mode 1: Cash Payment
> 107 |     await page.getByRole('button', { name: /^Cash$/i }).click();
      |                                                         ^ Error: locator.click: Test timeout of 45000ms exceeded.
  108 |     await page.getByPlaceholder(/Enter payee vendor/i).fill('QA-AlphaSupplier');
  109 |     await page.getByPlaceholder(/0\.00/i).fill('1000');
  110 |     await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
  111 |     await expect(page.getByText(/Payment Recorded in Tally Prime!/i)).toBeVisible({ timeout: 15000 });
  112 |     await page.getByRole('button', { name: 'Done' }).click();
  113 | 
  114 |     // Mode 2: UPI Mode with 12-char UTR validation
  115 |     await page.getByRole('button', { name: /^UPI$/i }).click();
  116 |     await page.getByPlaceholder(/Enter payee vendor/i).fill('QA-AlphaSupplier');
  117 |     await page.getByPlaceholder(/0\.00/i).fill('1500');
  118 | 
  119 |     // Test invalid 5-char UTR blocked
  120 |     await page.getByPlaceholder(/12-char UTR/i).fill('12345');
  121 |     await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
  122 |     await expect(page.getByText(/UPI UTR must be exactly 12/i)).toBeVisible();
  123 | 
  124 |     // Fill valid 12-char UTR
  125 |     const validUtr = `QA${Date.now().toString().slice(-10)}`;
  126 |     await page.getByPlaceholder(/12-char UTR/i).fill(validUtr);
  127 |     await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
  128 |     await expect(page.getByText(/Payment Recorded in Tally Prime!/i)).toBeVisible({ timeout: 15000 });
  129 |     await page.getByRole('button', { name: 'Done' }).click();
  130 | 
  131 |     // Mode 3: Cheque Mode
  132 |     await page.getByRole('button', { name: /Bank Cheque/i }).click();
  133 |     await page.getByPlaceholder(/Enter payee vendor/i).fill('QA-AlphaSupplier');
  134 |     await page.getByPlaceholder(/0\.00/i).fill('2000');
  135 |     await page.getByPlaceholder(/Cheque No/i).fill('CHQ-990011');
  136 |     await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
  137 |     await expect(page.getByText(/Payment Recorded in Tally Prime!/i)).toBeVisible({ timeout: 15000 });
  138 |     await page.getByRole('button', { name: 'Done' }).click();
  139 | 
  140 |     // Mode 4: Net Banking (NEFT/RTGS) with >= 8 char UTR
  141 |     await page.getByRole('button', { name: /Net Banking/i }).click();
  142 |     await page.getByPlaceholder(/Enter payee vendor/i).fill('QA-AlphaSupplier');
  143 |     await page.getByPlaceholder(/0\.00/i).fill('3000');
  144 |     await page.getByPlaceholder(/Bank UTR/i).fill('QANEFT98765432');
  145 |     await page.getByRole('button', { name: /Post Payment to .* in Tally Prime/i }).click();
  146 |     await expect(page.getByText(/Payment Recorded in Tally Prime!/i)).toBeVisible({ timeout: 15000 });
  147 |     await page.getByRole('button', { name: 'Done' }).click();
  148 |   });
  149 | 
  150 |   test('04. Unpaid Bills: Search, Settle, Edit & Delete Flow', async ({ page }) => {
  151 |     // Sign in
  152 |     await page.getByPlaceholder(/Username/i).fill('admin');
  153 |     await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
  154 |     await page.getByRole('button', { name: /sign in/i }).click();
  155 |     await page.waitForURL(/\/add-bill|\/unpaid-bills/);
  156 | 
  157 |     // Navigate to Unpaid Bills
  158 |     await page.getByRole('link', { name: /Unpaid Bills/i }).click();
  159 |     await page.waitForURL('/unpaid-bills');
  160 | 
  161 |     // Screenshot in light and dark
  162 |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06_unpaid_bills_light.png') });
  163 |     await page.getByRole('button', { name: 'Theme Toggle' }).click();
  164 |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '06_unpaid_bills_dark.png') });
  165 |     await page.getByRole('button', { name: 'Theme Toggle' }).click();
  166 | 
  167 |     // Verify search filter input exists
  168 |     const searchInput = page.getByPlaceholder(/Search by supplier name/i);
  169 |     await expect(searchInput).toBeVisible();
  170 | 
  171 |     // Check bottom pagination exists
  172 |     await expect(page.getByText(/Showing Page/i)).toBeVisible();
  173 |     await expect(page.getByRole('button', { name: /Previous/i })).toBeVisible();
  174 |     await expect(page.getByRole('button', { name: /Next/i })).toBeVisible();
  175 |   });
  176 | 
  177 |   test('05. Supplier Statements Page', async ({ page }) => {
  178 |     // Sign in
  179 |     await page.getByPlaceholder(/Username/i).fill('admin');
  180 |     await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
  181 |     await page.getByRole('button', { name: /sign in/i }).click();
  182 |     await page.waitForURL(/\/add-bill|\/unpaid-bills/);
  183 | 
  184 |     // Navigate to Supplier Statements
  185 |     await page.getByRole('link', { name: /Supplier Statements/i }).click();
  186 |     await page.waitForURL('/suppliers');
  187 | 
  188 |     // Wait for supplier ledger table or summary to load
  189 |     await expect(page.getByText(/Supplier \/ Ledger:/i)).toBeVisible();
  190 | 
  191 |     // Screenshots
  192 |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07_supplier_statements_light.png') });
  193 |     await page.getByRole('button', { name: 'Theme Toggle' }).click();
  194 |     await page.screenshot({ path: path.join(SCREENSHOT_DIR, '07_supplier_statements_dark.png') });
  195 |     await page.getByRole('button', { name: 'Theme Toggle' }).click();
  196 |   });
  197 | 
  198 |   test('06. MCA Forensic Audit Trail & Export Triggers', async ({ page }) => {
  199 |     // Sign in
  200 |     await page.getByPlaceholder(/Username/i).fill('admin');
  201 |     await page.getByPlaceholder(/^Password$/i).fill('Admin@2026Secure');
  202 |     await page.getByRole('button', { name: /sign in/i }).click();
  203 |     await page.waitForURL(/\/add-bill|\/unpaid-bills/);
  204 | 
  205 |     // Navigate to MCA Audit Trail
  206 |     await page.getByRole('link', { name: /MCA Audit Trail/i }).click();
  207 |     await page.waitForURL('/audit-logs');
```