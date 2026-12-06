@echo off
title CSE Chart Capture
cd /d "%~dp0.."

echo ===================================================
echo Starting CSE Chart Capture...
echo ===================================================
echo.

where python >nul 2>nul
if %ERRORLEVEL% equ 0 (
    python src\chart_capture.py
) else (
    "C:\Python314\python.exe" src\chart_capture.py
)

echo.
echo ===================================================
echo Process finished.
echo ===================================================
pause
