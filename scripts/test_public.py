import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        print("Navigating to URL...")
        await page.goto("https://online.softlogicstockbrokers.lk/atsweb/view/html/twchart/tv_charts_web.jsp?symbol=GREG.N0000&userid=89143")
        print("Waiting 5 seconds...")
        await asyncio.sleep(5)
        print("Taking screenshot...")
        await page.screenshot(path="test_screenshot.png")
        print("Done.")
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
