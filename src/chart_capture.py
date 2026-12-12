import asyncio
import os
import re
import sys
import datetime
from playwright.async_api import async_playwright

SEARCH_INPUT_SELECTOR = 'input[data-role="search"]'
CHART_RENDER_DELAY = 8  # Wait time (seconds) after selecting a ticker to let chart candles & indicators fully render


def get_app_dir():
    """Returns the application root folder (works frozen, in app/ or src/ subfolder, or directly in workspace)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.basename(here) == "app" and os.path.isdir(os.path.join(os.path.dirname(here), "runtime")):
        return os.path.dirname(here)
    if os.path.basename(here) == "src":
        return os.path.dirname(here)
    return here


def get_data_dir():
    """Return a writable per-user data directory, separate from the installed app."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        data_dir = os.path.join(base, "CSE_Chart_Capture")
    else:
        data_dir = os.path.join(get_app_dir(), "user_data")
    os.makedirs(data_dir, exist_ok=True)
    return data_dir


def get_default_output_dir():
    """Return the user's Pictures folder as the default screenshot destination."""
    pictures_dir = os.path.join(os.path.expanduser("~"), "Pictures")
    return os.path.join(pictures_dir, "CSE_Chart_Capture")


OUTPUT_DIR = get_default_output_dir()


def configure_playwright_browsers_path():
    """
    Ensures Playwright finds browsers both when frozen (PyInstaller) and in normal Python.
    Checks <app_dir>/browsers first, then %LOCALAPPDATA%/ms-playwright.
    """
    configured_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if configured_path and os.path.isdir(configured_path):
        return
    if configured_path:
        os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)

    app_browsers = os.path.join(get_app_dir(), "browsers")
    if os.path.isdir(app_browsers):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = app_browsers
        return

    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        ms_pw = os.path.join(local_appdata, "ms-playwright")
        if os.path.isdir(ms_pw):
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = ms_pw


async def launch_browser_context(p, user_data_dir, log=print):
    """
    Launches a persistent Chromium-based browser context.
    Uses Playwright's Chromium if available, otherwise falls back to Microsoft Edge or Google Chrome.
    """
    launch_kwargs = {
        "headless": False,
        "viewport": {"width": 1920, "height": 1080},
        "args": ["--start-maximized"],
    }

    chromium_exe = p.chromium.executable_path
    if chromium_exe and os.path.exists(chromium_exe):
        log(f"Launching Playwright Chromium ({chromium_exe})...")
        return await p.chromium.launch_persistent_context(user_data_dir, **launch_kwargs)

    for channel, label in [("msedge", "Microsoft Edge"), ("chrome", "Google Chrome")]:
        try:
            log(f"Playwright Chromium not found; trying system {label}...")
            return await p.chromium.launch_persistent_context(
                user_data_dir, channel=channel, **launch_kwargs
            )
        except Exception as exc:
            log(f"  {label} unavailable: {exc}")

    raise RuntimeError(
        "No compatible browser found. Place Playwright's 'browsers' folder next to the app, "
        "run 'python -m playwright install chromium', or install Microsoft Edge / Google Chrome."
    )


# ─────────────────────────────────────────────────────────────
# Find TradingView iframe by scanning ALL open browser pages
# ─────────────────────────────────────────────────────────────
async def find_tv_frame(browser, retries=10, delay=2, log=print):
    """
    Scans every open page in the persistent browser context and returns
    (page, frame) for the TradingView iframe. Retries up to `retries` times.
    """
    for attempt in range(retries):
        for pg in browser.pages:
            for frame in pg.frames:
                # Primary: frame name starts with "tradingview_"
                if frame.name and frame.name.startswith("tradingview_"):
                    log(f"  Found TradingView frame '{frame.name}' on: {pg.url[:80]}")
                    return pg, frame
                # Fallback: blob URL (TradingView charting lib uses blob URLs)
                if frame.url.startswith("blob:"):
                    log(f"  Found TradingView frame (blob URL) on: {pg.url[:80]}")
                    return pg, frame

        if attempt < retries - 1:
            log(f"  TradingView frame not found yet, retrying ({attempt+1}/{retries})...")
            await asyncio.sleep(delay)

    # Print diagnostic info on total failure
    log("\nERROR: Could not find the TradingView iframe frame after all retries!")
    log("All frames found across all open pages:")
    for pg in browser.pages:
        log(f"  Page: {pg.url[:80]}")
        for frame in pg.frames:
            log(f"    Frame name='{frame.name}' url='{frame.url[:60]}'")
    return None, None


# ─────────────────────────────────────────
# Login & browser context setup
# ─────────────────────────────────────────
async def login_and_get_context(p, user_data_dir=None, log=print):
    if user_data_dir is None:
        user_data_dir = os.path.join(get_app_dir(), "browser_data")
    browser = await launch_browser_context(p, user_data_dir, log=log)

    page = browser.pages[0] if browser.pages else await browser.new_page()
    await page.goto("https://online.softlogicstockbrokers.lk/")

    log("\n" + "=" * 60)
    log("ACTION REQUIRED:")
    log("1. Log in to the Softlogic Stockbrokers platform.")
    log("2. Navigate to Charts > Advance Charts.")
    log("3. Make sure the price chart is fully loaded on screen.")
    log("4. Ensure your indicators (BB, RSI) are already enabled.")
    log("=" * 60 + "\n")
    input("Press Enter here when the chart is open and ready...")

    # Return only the browser; find_tv_frame will locate the correct page/frame
    return browser


# ─────────────────────────────────────────────────────────────
# Extract CSE stock symbols from the open Symbol Search popup
# ─────────────────────────────────────────────────────────────
async def extract_symbols_from_popup(tv_frame, log=print):
    """
    Extracts CSE stock symbols from the open Symbol Search popup dialog in tv_frame.
    Uses browser DOM evaluation to strip highlight tags (<em>, <span>, <mark>) and isolate the popup dialog.
    """
    try:
        found = await tv_frame.evaluate("""
        () => {
            const input = document.querySelector('input[data-role="search"]');
            if (!input) return [];

            // Walk up to find the dialog/popup container
            let el = input;
            let dialog = null;
            while (el && el !== document.body) {
                const cls = (typeof el.className === 'string') ? el.className : '';
                const role = el.getAttribute('data-role') || '';
                const name = el.getAttribute('data-name') || '';
                if (role === 'dialog' || name.includes('dialog') || cls.includes('dialog') || cls.includes('modal') || cls.includes('popup')) {
                    dialog = el;
                    break;
                }
                el = el.parentElement;
            }

            if (!dialog) {
                dialog = document.querySelector('[data-role="dialog"]') ||
                         document.querySelector('[data-name*="symbol-search"]') ||
                         document.querySelector('div[class*="dialog"]') ||
                         document.body;
            }

            const results = new Set();
            const regex = /\\b[A-Z0-9]{2,6}\\.[A-Z0-9]{5}\\b/g;

            // 1. Check all candidate row/item elements first
            const items = dialog.querySelectorAll('[class*="item-"], [class*="row-"], [class*="cell-"], [class*="symbolTitle"], tr');
            for (const it of items) {
                const itMatches = (it.innerText || '').match(regex);
                if (itMatches) {
                    itMatches.forEach(m => results.add(m));
                }
            }

            // 2. Also check overall dialog text
            const textMatches = (dialog.innerText || '').match(regex) || [];
            textMatches.forEach(m => results.add(m));

            // 3. Scroll any scrollable list to discover virtualized/overflow rows
            const scrollables = dialog.querySelectorAll('div');
            for (const s of scrollables) {
                if (s.scrollHeight > s.clientHeight && s.clientHeight > 80) {
                    s.scrollTop = s.scrollHeight;
                }
            }

            const scrolledMatches = (dialog.innerText || '').match(regex) || [];
            scrolledMatches.forEach(m => results.add(m));

            // Reset scroll position
            for (const s of scrollables) {
                if (s.scrollHeight > s.clientHeight && s.clientHeight > 80) {
                    s.scrollTop = 0;
                }
            }

            return Array.from(results);
        }
        """)
        if found:
            return found
    except Exception as e:
        log(f"    DOM evaluate error: {e}")

    # Fallback: get full iframe HTML, strip all HTML tags, and apply regex
    try:
        raw_html = await tv_frame.content()
        clean_text = re.sub(r"<[^>]+>", " ", raw_html)
        matches = re.findall(r"\b[A-Z0-9]{2,6}\.[A-Z0-9]{5}\b", clean_text)
        return list(set(matches))
    except Exception as e:
        log(f"    Fallback extract error: {e}")
        return []


# ─────────────────────────────────────────────────────────────
# Fetch all CSE stock symbols via the Symbol Search popup
# ─────────────────────────────────────────────────────────────
async def fetch_symbols(browser, symbols_file=None, log=print, should_stop=None, on_progress=None):
    if symbols_file is None:
        symbols_file = os.path.join(get_app_dir(), "symbols.txt")

    log("\nFetching symbols by searching AA-ZZ inside the TradingView chart...")

    page, tv_frame = await find_tv_frame(browser, log=log)
    if tv_frame is None:
        return []

    await page.bring_to_front()
    symbols = set()

    # Click the chart body to give it focus
    try:
        await tv_frame.locator("body").click()
        await asyncio.sleep(0.5)
    except Exception as e:
        log(f"  Warning: could not click frame body ({e})")

    # Typing any letter opens the Symbol Search popup in TradingView
    await page.keyboard.type("A")
    await asyncio.sleep(2)

    # Wait for the search input inside the iframe
    search_input = tv_frame.locator(SEARCH_INPUT_SELECTOR)
    try:
        await search_input.wait_for(state="visible", timeout=10_000)
        log("  Symbol Search popup is open.")
    except Exception:
        log("  ERROR: Symbol Search popup did not open.")
        return []

    # Iterate two-letter combinations AA to ZZ, collect all CSE equity tickers from the popup
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    prefixes = [a + b for a in alphabet for b in alphabet]
    total = len(prefixes)
    log(f"  Scanning all {total} two-letter prefixes (AA to ZZ)...")

    for idx, prefix in enumerate(prefixes, 1):
        if should_stop and should_stop():
            log("  Symbol scan stopped by user.")
            break

        if on_progress:
            on_progress(idx, total, f"Scanning '{prefix}' ({len(symbols)} found)")

        try:
            await search_input.click()
            await page.keyboard.press("Control+A")
            await page.keyboard.press("Backspace")
            await search_input.press_sequentially(prefix, delay=60)
            await asyncio.sleep(2.0)

            prefix_matches = await extract_symbols_from_popup(tv_frame, log=log)
            before = len(symbols)
            for sym in prefix_matches:
                symbols.add(sym)
            new_count = len(symbols) - before
            if prefix_matches:
                log(f"  [{idx}/{total}] '{prefix}' -> found {len(prefix_matches)}: {prefix_matches} (+{new_count} new, total: {len(symbols)})")
                if new_count > 0:
                    with open(symbols_file, "w") as f:
                        f.writelines(s + "\n" for s in sorted(symbols))
            elif idx % 26 == 0:
                log(f"  Progress: {idx}/{total} prefixes scanned... ({len(symbols)} total symbols found so far)")

        except Exception as e:
            log(f"  '{prefix}' -> error: {e}")

    try:
        await page.keyboard.press("Escape")
        await asyncio.sleep(0.5)
    except Exception:
        pass

    log(f"\nDone. Found {len(symbols)} unique symbols.")
    return sorted(symbols)


# ─────────────────────────────────────────────────────────────
# Capture screenshot for a single symbol
# ─────────────────────────────────────────────────────────────
async def capture_chart(
    browser,
    symbol,
    output_dir=None,
    chart_render_delay=CHART_RENDER_DELAY,
    error_log_file=None,
    log=print,
):
    if output_dir is None:
        output_dir = OUTPUT_DIR
    if error_log_file is None:
        error_log_file = os.path.join(get_app_dir(), "execution_errors.log")

    log(f"  Capturing {symbol}...")

    page, tv_frame = await find_tv_frame(browser, retries=3, delay=1, log=log)
    if tv_frame is None:
        log(f"    SKIP: TradingView frame not found for {symbol}")
        return

    await page.bring_to_front()

    try:
        # Focus the chart frame
        await tv_frame.locator("body").click()
        await asyncio.sleep(0.4)

        # Type first character to open the Symbol Search popup
        await page.keyboard.type(symbol[0])
        await asyncio.sleep(1.5)

        # Wait for search input
        search_input = tv_frame.locator(SEARCH_INPUT_SELECTOR)
        await search_input.wait_for(state="visible", timeout=8_000)

        # Clear and type the full symbol
        await search_input.click()
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        await search_input.press_sequentially(symbol, delay=60)
        await asyncio.sleep(2)

        # Select the first result
        await page.keyboard.press("Enter")

        # Wait for chart data and indicators to fully render
        await asyncio.sleep(chart_render_delay)

        # Screenshot the full outer page (shows the complete chart + indicators)
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        dir_path = os.path.join(output_dir, today)
        os.makedirs(dir_path, exist_ok=True)

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(dir_path, f"CSE_{symbol}_{timestamp}.png")

        await page.screenshot(path=filepath)
        log(f"    Saved: {filepath}")

    except Exception as e:
        log(f"    Failed: {e}")
        with open(error_log_file, "a") as f:
            f.write(f"{datetime.datetime.now()}: Error on {symbol} - {e}\n")


# ─────────────────────────────────────────
# Main orchestrator (CLI mode)
# ─────────────────────────────────────────
async def main():
    configure_playwright_browsers_path()
    data_dir = get_data_dir()
    symbols_file = os.path.join(data_dir, "symbols.txt")
    user_data_dir = os.path.join(data_dir, "browser_data")

    async with async_playwright() as p:
        browser = await login_and_get_context(p, user_data_dir=user_data_dir)

        symbols = []
        if os.path.exists(symbols_file):
            with open(symbols_file, "r") as f:
                symbols = [line.strip() for line in f if line.strip()]
            if len(symbols) <= 1:
                print(f"{symbols_file} contains only {len(symbols)} symbol(s) from a previous incomplete run.")
                print("Re-fetching all CSE symbols dynamically...")
                symbols = []
            else:
                print(f"Loading {len(symbols)} symbols from {symbols_file}")

        if not symbols:
            symbols = await fetch_symbols(browser, symbols_file=symbols_file)
            if symbols:
                with open(symbols_file, "w") as f:
                    f.writelines(sym + "\n" for sym in symbols)
                print(f"Saved {len(symbols)} symbols to {symbols_file}")

        if not symbols:
            print("No symbols to process. Exiting.")
            await browser.close()
            return

        print(f"\nProcessing {len(symbols)} symbols...")
        for symbol in symbols:
            await capture_chart(browser, symbol, output_dir=OUTPUT_DIR)

        print("\nAll done!")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
