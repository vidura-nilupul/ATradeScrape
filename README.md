# CSE Chart Capture

Automated TradingView chart capture for Colombo Stock Exchange (CSE) tickers via Softlogic Stockbrokers using Playwright.

The application provides a Tkinter desktop GUI and a CLI capture mode. It captures chart screenshots; it does not place or execute trades.

## Project structure

~~~text
src/
  app_gui.py                 Tkinter desktop GUI
  chart_capture.py           Playwright chart capture engine and CLI
scripts/
  build_windows.ps1          Reproducible Windows x64 portable build
  smoke_test.py              Chromium runtime smoke test
  run_gui.bat                Launch from a local Python installation
  run_capture.bat            CLI launch from a local Python installation
requirements.txt              Pinned application dependency
requirements-build.txt        Pinned Windows packaging tool
.github/workflows/
  windows-build.yml           GitHub Actions Windows build
data/
  symbols_backup.txt          Reference CSE symbol list
~~~

## Downloading the portable Windows application

A Windows x64 package is built by the GitHub Actions workflow:

1. Open the repository's Actions tab.
2. Select Build Windows portable package.
3. Run the workflow on the branch you want to package, or use the artifact from a completed push build.
4. Download the CSE_Chart_Capture-Windows-x64 artifact.
5. Extract the ZIP completely, then launch Launch_CSE_Chart_Capture.bat.

The portable package includes the application executable, Python dependencies, Playwright driver, and its Chromium browser. The target computer does not need a separate Python, Chrome, or Edge installation. It does still need internet access and a valid Softlogic Stockbrokers account.

## Building locally on Windows

Build machine requirements: Windows x64, Python 3.13 x64, PowerShell, and internet access.

From the repository root:

~~~powershell
powershell -NoProfile -File .\scripts\build_windows.ps1 -Clean
~~~

The build script creates a private build virtual environment, installs pinned dependencies, compiles and imports the app, installs Playwright Chromium into the package directory, runs a headless-browser smoke test, builds the GUI with PyInstaller in one-folder mode, then creates a ZIP and SHA-256 checksums.

Output:

~~~text
release/
  CSE_Chart_Capture-Windows-x64.zip
  SHA256SUMS.txt
  VERSION.txt
  Launch_CSE_Chart_Capture.bat
  CSE_Chart_Capture/
    CSE_Chart_Capture.exe
    browsers/
    _internal/
~~~

## Running from source

Prerequisites: Python 3.10 or later, Tkinter, and internet access.

~~~powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
~~~

GUI:

~~~powershell
python src\app_gui.py
~~~

CLI:

~~~powershell
python src\chart_capture.py
~~~

Or use scripts\run_gui.bat and scripts\run_capture.bat.

## First run

1. Launch the application.
2. Click Step 1: Launch Browser.
3. Sign in to Softlogic Stockbrokers manually.
4. Navigate to Charts > Advance Charts.
5. Confirm the chart and desired indicators are visible.
6. Click Step 2: Chart Ready — Start Capture in the desktop GUI.

The app reuses its local browser profile. Symbol discovery can scan up to 676 two-letter prefixes and is therefore a lengthy operation on the first run. The resulting symbol cache is reused on subsequent runs unless Re-scan all symbols (AA-ZZ) is selected.

## Windows data locations

Application state is stored outside the installation folder to avoid write-permission problems:

- Browser profile, session cookies, configuration, symbol cache and logs: %LOCALAPPDATA%\CSE_Chart_Capture
- Default screenshot output: %USERPROFILE%\Pictures\CSE_Chart_Capture

The screenshot destination can be changed in the GUI.

## Security and SmartScreen

The build is not code-signed. Windows SmartScreen may show an unknown-publisher warning for a newly built executable, and antivirus products can occasionally report false positives for packaged applications. No application can guarantee that Microsoft Defender or SmartScreen will never display a warning.

Do not disable Defender, hide the executable, obfuscate it, or add broad antivirus exclusions. Verify downloads using SHA256SUMS.txt. If Defender identifies a specific file as malicious, verify its hash and submit it to Microsoft for false-positive analysis. For wider distribution, sign the executable with a trusted Authenticode code-signing certificate and publish repeatable build provenance.

The app opens a visible browser and requires the user to sign in. Its browser profile contains authenticated session data; protect the Windows account and do not share the profile folder.

## Dependency versions

- Python build runtime: 3.13 x64
- Playwright: 1.66.0
- PyInstaller: 6.22.3

The package is built on Windows because PyInstaller creates platform-specific executables and native dependencies.
