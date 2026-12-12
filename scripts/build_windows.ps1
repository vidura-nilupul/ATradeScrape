[CmdletBinding()]
param([switch]$Clean)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SrcDir = Join-Path $RepoRoot "src"
$ReleaseRoot = Join-Path $RepoRoot "release"
$AppDir = Join-Path $ReleaseRoot "CSE_Chart_Capture"
$WorkDir = Join-Path $RepoRoot ".build\pyinstaller"
$VenvDir = Join-Path $RepoRoot ".build\venv"
$Python = Join-Path $VenvDir "Scripts\python.exe"

if ($Clean) {
    Remove-Item -LiteralPath $ReleaseRoot -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath (Join-Path $RepoRoot ".build") -Recurse -Force -ErrorAction SilentlyContinue
}
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.13 is needed only on the build computer."
}
$Version = (& python -c "import sys; print(str(sys.version_info.major)+'.'+str(sys.version_info.minor))").Trim()
if ($Version -ne "3.13") {
    throw "Use Python 3.13 x64 to build this package. Found $Version."
}

New-Item -ItemType Directory -Force -Path (Split-Path $VenvDir), $ReleaseRoot | Out-Null
if (-not (Test-Path $Python)) {
    & python -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "Could not create build virtual environment." }
}

Write-Host "[1/6] Installing pinned dependencies"
& $Python -m pip install --disable-pip-version-check --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
& $Python -m pip install --disable-pip-version-check -r (Join-Path $RepoRoot "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

Write-Host "[2/6] Compiling and importing source files"
& $Python -m compileall -q $SrcDir
if ($LASTEXITCODE -ne 0) { throw "Python compilation failed." }
$env:PYTHONPATH = $SrcDir
& $Python -c "import app_gui, chart_capture; print('Application modules imported.')"
if ($LASTEXITCODE -ne 0) { throw "Application import test failed." }

Write-Host "[3/6] Installing Playwright Chromium into package folder"
$BrowserBuildDir = Join-Path $RepoRoot ".build\playwright-browsers"
New-Item -ItemType Directory -Force -Path $BrowserBuildDir | Out-Null
$env:PLAYWRIGHT_BROWSERS_PATH = $BrowserBuildDir
& $Python -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw "Playwright browser installation failed." }

Write-Host "[4/6] Running Chromium browser smoke test"
& $Python (Join-Path $PSScriptRoot "smoke_test.py")
if ($LASTEXITCODE -ne 0) { throw "Chromium smoke test failed." }

Write-Host "[5/6] Building GUI executable with PyInstaller"
$PyInstallerArgs = @(
    "--noconfirm",
    "--clean",
    "--onedir",
    "--windowed",
    "--name", "CSE_Chart_Capture",
    "--distpath", $ReleaseRoot,
    "--workpath", $WorkDir,
    "--specpath", $WorkDir,
    "--paths", $SrcDir,
    "--collect-all", "playwright",
    "--collect-all", "greenlet",
    (Join-Path $SrcDir "app_gui.py")
)
& $Python -m PyInstaller @PyInstallerArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$ExePath = Join-Path $AppDir "CSE_Chart_Capture.exe"
if (-not (Test-Path $ExePath)) { throw "Executable not found after build." }

# PyInstaller owns and recreates its output directory, so copy Chromium only after it finishes.
Copy-Item -LiteralPath $BrowserBuildDir -Destination $AppDir -Recurse -Force
if (-not (Test-Path (Join-Path $AppDir "browsers"))) { throw "Chromium runtime missing from package." }

Write-Host "[6/6] Writing launcher, documentation, archive, and checksums"
$LauncherPath = Join-Path $ReleaseRoot "Launch_CSE_Chart_Capture.bat"
$LauncherLines = @(
    "@echo off",
    "setlocal",
    'cd /d "%~dp0"',
    'if not exist "%~dp0CSE_Chart_Capture\CSE_Chart_Capture.exe" (',
    "  echo CSE Chart Capture executable was not found.",
    "  echo Extract the complete ZIP file before launching.",
    "  pause",
    "  exit /b 1",
    ")",
    'start "" "%~dp0CSE_Chart_Capture\CSE_Chart_Capture.exe"'
)
Set-Content -LiteralPath $LauncherPath -Value $LauncherLines -Encoding ASCII

$ReadmePath = Join-Path $ReleaseRoot "README.txt"
$ReadmeLines = @(
    "CSE CHART CAPTURE - WINDOWS PORTABLE PACKAGE",
    "",
    "1. Extract the entire ZIP file to a normal folder.",
    "2. Double-click Launch_CSE_Chart_Capture.bat.",
    "3. Click Step 1: Launch Browser.",
    "4. Sign in to Softlogic Stockbrokers yourself.",
    "5. Open Charts > Advance Charts and ensure the indicators are visible.",
    "6. Return to the app and click Step 2: Chart Ready - Start Capture.",
    "",
    "The package includes its own Python libraries, Playwright driver and Chromium.",
    "A separate Python, Chrome or Edge installation is not required.",
    "Internet access and a valid Softlogic Stockbrokers account are still required.",
    "",
    "Browser profile, session cookies, settings, symbol cache and logs:",
    "%LOCALAPPDATA%\CSE_Chart_Capture",
    "Default screenshots folder:",
    "%USERPROFILE%\Pictures\CSE_Chart_Capture",
    "",
    "This app captures screenshots. It does not place or execute trades.",
    "The browser profile contains your logged-in website session. Protect your Windows account.",
    "",
    "This build is not code-signed. SmartScreen or antivirus warnings cannot be ruled out.",
    "Do not disable Defender or add broad exclusions. Verify SHA256SUMS.txt.",
    "Submit suspected false positives to Microsoft for review. Authenticode signing is",
    "recommended before distributing this application to other people."
)
Set-Content -LiteralPath $ReadmePath -Value $ReadmeLines -Encoding UTF8

$VersionPath = Join-Path $ReleaseRoot "VERSION.txt"
$Commit = "local-build"
try {
    $GitCommit = (& git -C $RepoRoot rev-parse --short HEAD 2>$null).Trim()
    if ($LASTEXITCODE -eq 0 -and $GitCommit) { $Commit = $GitCommit }
} catch {}
$VersionLines = @(
    "Product: CSE Chart Capture",
    "Platform: Windows x64",
    "Build Python: 3.13",
    "Playwright: 1.66.0",
    "PyInstaller: 6.22.3",
    "Source revision: $Commit"
)
Set-Content -LiteralPath $VersionPath -Value $VersionLines -Encoding UTF8

$ZipPath = Join-Path $ReleaseRoot "CSE_Chart_Capture-Windows-x64.zip"
Compress-Archive -Path $AppDir, $LauncherPath, $ReadmePath, $VersionPath -DestinationPath $ZipPath -CompressionLevel Optimal -Force
if (-not (Test-Path $ZipPath)) { throw "ZIP archive was not created." }

$ExeHash = (Get-FileHash -LiteralPath $ExePath -Algorithm SHA256).Hash
$ZipHash = (Get-FileHash -LiteralPath $ZipPath -Algorithm SHA256).Hash
$ChecksumLines = @(
    "$ZipHash  CSE_Chart_Capture-Windows-x64.zip",
    "$ExeHash  CSE_Chart_Capture/CSE_Chart_Capture.exe"
)
Set-Content -LiteralPath (Join-Path $ReleaseRoot "SHA256SUMS.txt") -Value $ChecksumLines -Encoding ASCII

Write-Host "BUILD COMPLETE"
Write-Host "Executable: $ExePath"
Write-Host "Package:    $ZipPath"
