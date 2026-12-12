import asyncio
import tempfile
from pathlib import Path
from playwright.async_api import async_playwright

async def main() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content('<html><title>CSE runtime check</title><body>ready</body></html>')
            assert await page.title() == 'CSE runtime check'
            with tempfile.TemporaryDirectory(prefix='cse-smoke-') as temp_dir:
                output = Path(temp_dir) / 'smoke.png'
                await page.screenshot(path=str(output))
                assert output.is_file() and output.stat().st_size > 0
        finally:
            await browser.close()

if __name__ == '__main__':
    asyncio.run(main())
    print('Playwright Chromium smoke test passed.')
