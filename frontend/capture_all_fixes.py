import asyncio
from playwright.async_api import async_playwright

async def run():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1440, "height": 900})
        page = await context.new_page()

        # Listen to any errors
        page.on("pageerror", lambda e: print("PAGE ERROR:", e))
        page.on("console", lambda m: print("CONSOLE:", m.text) if m.type == "error" else None)

        # 1. Login
        await page.goto("http://127.0.0.1:8000/login")
        await page.fill('input[type="text"]', "admin")
        await page.fill('input[type="password"]', "Admin@2026Secure")
        await page.click('button[type="submit"]')
        await page.wait_for_url("**/add-bill")
        await page.wait_for_timeout(1000)

        # 2. Test direct navigation and refresh on /unpaid-bills (Verify NO blank white screen)
        await page.goto("http://127.0.0.1:8000/unpaid-bills")
        await page.wait_for_timeout(1000)
        await page.reload()
        await page.wait_for_timeout(1200)
        await page.screenshot(path="frontend/screenshots/06_unpaid_bills_fixed.png")

        # 3. Test Supplier Statements (Check Unpaid Amount card, Single page no clutter)
        await page.goto("http://127.0.0.1:8000/suppliers")
        await page.wait_for_timeout(1500)
        await page.screenshot(path="frontend/screenshots/07_supplier_statements_fixed.png")

        # 4. Test MCA Audit Trail (Check Company selector, Compact Reset button, Date picker)
        await page.goto("http://127.0.0.1:8000/audit-logs")
        await page.wait_for_timeout(1500)
        await page.screenshot(path="frontend/screenshots/08_audit_logs_fixed.png")

        # 5. Capture Dark Mode of Audit Trail
        await page.evaluate("() => document.documentElement.classList.add('dark')")
        await page.wait_for_timeout(500)
        await page.screenshot(path="frontend/screenshots/08_audit_logs_dark_fixed.png")

        await browser.close()
        print("All test screenshots captured cleanly!")

if __name__ == "__main__":
    asyncio.run(run())
