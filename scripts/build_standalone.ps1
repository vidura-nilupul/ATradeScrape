<#
.SYNOPSIS
    Builds or updates the standalone portable CSE_Chart_Capture bundle from src/.

.DESCRIPTION
    - Syncs canonical Python sources from src/ into CSE_Chart_Capture/app/.
    - Ensures CSE_Chart_Capture/CSE_Chart_Capture.bat exists.
    - When CSE_Chart_Capture/runtime/ is missing (or -RebuildRuntime is passed),
      downloads the official Python embeddable package, copies Tkinter from the
      local Python installation, configures python*.pth, and installs requirements.txt.
#>
[CmdletBinding()]
param(
    [switch]$RebuildRuntime,
    [string]$PythonVersion = "3.14.3"
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$SrcDir = Join-Path $RepoRoot "src"
$RequirementsFile = Join-Path $RepoRoot "requirements.txt"
$DistDir = Join-Path $RepoRoot "CSE_Chart_Capture"
$AppDir = Join-Path $DistDir "app"
$RuntimeDir = Join-Path $DistDir "runtime"

Write-Host "Repo root : $RepoRoot"
Write-Host "Target    : $DistDir"

New-Item -ItemType Directory -Force -Path $DistDir, $AppDir | Out-Null

# 1. Sync canonical source files from src/ -> CSE_Chart_Capture/app/
Copy-Item -Path (Join-Path $SrcDir "app_gui.py") -Destination (Join-Path $AppDir "app_gui.py") -Force
Copy-Item -Path (Join-Path $SrcDir "chart_capture.py") -Destination (Join-Path $AppDir "chart_capture.py") -Force
Write-Host "Synced src/ -> CSE_Chart_Capture/app/"

# 2. Ensure launcher batch file exists
$LauncherPath = Join-Path $DistDir "CSE_Chart_Capture.bat"
$LauncherContent = @"
@echo off
cd /d "%~dp0"
start "" "%~dp0runtime\pythonw.exe" "%~dp0app\app_gui.py"
"@
Set-Content -Path $LauncherPath -Value $LauncherContent -Encoding ASCII

# 3. Build portable Python + Tkinter + Playwright runtime if needed
if ($RebuildRuntime -or -not (Test-Path (Join-Path $RuntimeDir "pythonw.exe"))) {
    Write-Host "Building portable Python $PythonVersion runtime..."

    if ($RebuildRuntime -and (Test-Path $RuntimeDir)) {
        Remove-Item -Path $RuntimeDir -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null

    $Parts = $PythonVersion.Split(".")
    $MajorMinor = "$($Parts[0])$($Parts[1])"
    $EmbedZipName = "python-$PythonVersion-embed-amd64.zip"
    $EmbedUrl = "https://www.python.org/ftp/python/$PythonVersion/$EmbedZipName"
    $TempZip = Join-Path $env:TEMP $EmbedZipName

    Write-Host "Downloading $EmbedUrl ..."
    Invoke-WebRequest -Uri $EmbedUrl -OutFile $TempZip
    Expand-Archive -Path $TempZip -DestinationPath $RuntimeDir -Force
    Remove-Item -Path $TempZip -Force -ErrorAction SilentlyContinue

    # Locate local Python installation to copy Tkinter/Tcl assets
    $LocalPythonPrefix = (& python -c "import sys; print(sys.base_prefix)").Trim()
    if (-not (Test-Path $LocalPythonPrefix)) {
        throw "Could not locate local Python installation (sys.base_prefix) to copy Tkinter files."
    }

    $LibDir = Join-Path $RuntimeDir "Lib"
    $SitePackagesDir = Join-Path $LibDir "site-packages"
    $TclTargetDir = Join-Path $RuntimeDir "tcl"
    New-Item -ItemType Directory -Force -Path $LibDir, $SitePackagesDir, $TclTargetDir | Out-Null

    # Copy Tkinter modules and DLLs
    Copy-Item -Path (Join-Path $LocalPythonPrefix "Lib\tkinter") -Destination (Join-Path $LibDir "tkinter") -Recurse -Force
    Copy-Item -Path (Join-Path $LocalPythonPrefix "tcl\tcl8.6") -Destination (Join-Path $TclTargetDir "tcl8.6") -Recurse -Force
    Copy-Item -Path (Join-Path $LocalPythonPrefix "tcl\tk8.6") -Destination (Join-Path $TclTargetDir "tk8.6") -Recurse -Force

    foreach ($bin in @("DLLs\_tkinter.pyd", "DLLs\tcl86t.dll", "DLLs\tk86t.dll", "DLLs\zlib1.dll")) {
        $SrcBin = Join-Path $LocalPythonPrefix $bin
        if (Test-Path $SrcBin) {
            Copy-Item -Path $SrcBin -Destination $RuntimeDir -Force
        }
    }

    # Configure pythonXYZ._pth so runtime finds Lib, site-packages, and ..\app
    $PthFile = Join-Path $RuntimeDir "python$MajorMinor._pth"
    $PthContent = @(
        "python$MajorMinor.zip",
        ".",
        "Lib",
        "Lib\site-packages",
        "..\app"
    )
    Set-Content -Path $PthFile -Value $PthContent -Encoding ASCII

    # Install Python dependencies into runtime\Lib\site-packages
    Write-Host "Installing dependencies from requirements.txt into runtime..."
    & python -m pip install --upgrade --target $SitePackagesDir -r $RequirementsFile
    if ($LASTEXITCODE -ne 0) {
        throw "pip install failed with exit code $LASTEXITCODE"
    }

    Write-Host "Portable runtime created successfully."
} else {
    Write-Host "Existing runtime/ preserved. (Pass -RebuildRuntime to recreate it.)"
}

Write-Host "Done! Launch with: $LauncherPath"
