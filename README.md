# CSE Chart Capture

Automated TradingView chart capture tool (GUI and CLI) for Colombo Stock Exchange (CSE) tickers via Softlogic Stockbrokers using Playwright.

## Project Structure

```text
.
├── src/                        # Canonical Python source code
│   ├── app_gui.py              # Tkinter desktop GUI application
│   └── chart_capture.py        # Playwright symbol scanner & chart capture engine (also CLI entry point)
├── scripts/                    # Launchers, build script, and test utilities
│   ├── build_standalone.ps1    # Builds/syncs the portable CSE_Chart_Capture bundle from src/
│   ├── run_gui.bat             # Launch the desktop GUI using local Python
│   ├── run_capture.bat         # Launch the CLI mode using local Python
│   └── test_public.py          # Quick Playwright screenshot check
├── data/
│   └── symbols_backup.txt      # Reference backup list of CSE symbols
├── CSE_Chart_Capture/          # Standalone portable app folder (runtime/ & app/ are gitignored)
│   └── CSE_Chart_Capture.bat   # Portable launcher
├── requirements.txt            # Python dependencies (playwright)
└── .gitignore
```

> **Note:** Runtime artifacts (`browser_data/`, `screenshots/`, `config.json`, `symbols.txt`, `execution_errors.log`, `test_screenshot.png`) and the 138 MB portable runtime (`CSE_Chart_Capture/runtime/`, `CSE_Chart_Capture/app/`) are excluded by `.gitignore`.

---

## Running from Source

### Prerequisites
- Python 3.10+ (tested on Python 3.14) with Tkinter
- Playwright (`pip install -r requirements.txt`)
- Playwright Chromium (`python -m playwright install chromium`) or system Microsoft Edge / Google Chrome

### Setup & Launch
```powershell
pip install -r requirements.txt
python -m playwright install chromium
```

- **GUI mode:** run `scripts\run_gui.bat` or `python src\app_gui.py`
- **CLI mode:** run `scripts\run_capture.bat` or `python src\chart_capture.py`

---

## Building the Standalone Portable App (`CSE_Chart_Capture/`)

To create or update the portable `CSE_Chart_Capture` folder (which bundles an embeddable Python runtime, Tkinter, and Playwright so it runs without a system Python install):

- **Sync code changes from `src/` into `CSE_Chart_Capture/app/`:**
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\build_standalone.ps1
  ```
- **Rebuild the full portable `runtime/` from scratch** (downloads the official Python embeddable zip, copies Tkinter from your local Python install, and installs `requirements.txt`):
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\build_standalone.ps1 -RebuildRuntime
  ```

Then launch the standalone app using `CSE_Chart_Capture\CSE_Chart_Capture.bat`. If Playwright's Chromium is not bundled under `CSE_Chart_Capture\browsers\`, it automatically uses `%LOCALAPPDATA%\ms-playwright` or falls back to system Microsoft Edge / Google Chrome.
