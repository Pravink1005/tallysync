import asyncio
from playwright.async_api import async_playwright

async def run():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1440, "height": 900})
        page = await context.new_page()

        # 1. Login
        await page.goto("http://127.0.0.1:8000/login")
        await page.wait_for_selector('input[type="text"]')
        await page.fill('input[type="text"]', "admin")
        await page.fill('input[type="password"]', "Admin@2026Secure")
        await page.click('button[type="submit"]')
        await page.wait_for_url("**/add-bill")
        await page.wait_for_timeout(1000)

        # 2. Pay Bill - Rupee symbols
        await page.click('a[href="/pay-bill"]')
        await page.wait_for_selector('button:has-text("Post Payment")')
        await page.screenshot(path="frontend/screenshots/05_pay_bill_rupee.png")

        # 3. Unpaid Bills - Company filter, Big metrics, formatted DD-MM-YYYY dates, 15 records, numbered pagination
        await page.click('a[href="/unpaid-bills"]')
        await page.wait_for_selector('table', timeout=15000)
        await page.wait_for_timeout(1000)
        await page.screenshot(path="frontend/screenshots/06_unpaid_bills_updated.png")

        # 4. Supplier Statements - Company Demo, LG Electronics India Pvt Ltd
        await page.click('a[href="/suppliers"]')
        await page.wait_for_selector('select', timeout=15000)
        
        # Select Company "Demo"
        comp_select = page.locator('select').first
        await comp_select.select_option(label="Demo")
        await page.wait_for_timeout(1500)

        # Select "LG Electronics India Pvt Ltd"
        vendor_select = page.locator('select').nth(1)
        await vendor_select.select_option(label="LG Electronics India Pvt Ltd")
        await page.wait_for_selector('table', timeout=15000)
        await page.wait_for_timeout(1000)
        await page.screenshot(path="frontend/screenshots/07_supplier_statements_updated.png")

        # 5. Capture Dark Mode of Unpaid Bills and Supplier Statements
        await page.evaluate("() => document.documentElement.classList.add('dark')")
        await page.wait_for_timeout(500)
        await page.screenshot(path="frontend/screenshots/07_supplier_statements_dark_updated.png")

        await page.click('a[href="/unpaid-bills"]')
        await page.wait_for_selector('table', timeout=15000)
        await page.wait_for_timeout(1000)
        await page.screenshot(path="frontend/screenshots/06_unpaid_bills_dark_updated.png")

        await browser.close()
        print("All screenshots captured successfully!")

if __name__ == "__main__":
    asyncio.run(run())
